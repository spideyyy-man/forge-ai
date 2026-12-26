"""The audit step's safety rules: Local-Only stays local, and Stop beats "please fix"."""
from types import SimpleNamespace

import pytest

from app.agents import auditor, workflow
from app.websocket.manager import connection_manager

REJECT = '{"verdict":"changes_needed","summary":"s","findings":[{"file":"a.py","issue":"bug"}]}'


def _state(**extra):
    return {
        "task_id": "conv-audit", "user_id": "user-audit", "device_id": "device", "workspace_path": "C:\\w",
        "description": "change a.py", "status": "VERIFYING", "audit_enabled": True, "audit_rounds": 0,
        "undo_buffer": [{"path": "a.py", "old_content": "1\n", "was_created": False}],
        "executed_commands": [], "privacy_mode": "CLOUD_ASSISTED",
        "configured_keys": {"GROQ": ["k"]},
        "model_candidates": [
            {"provider": p, "model_id": p, "litellm_id": p, "name": p} for p in ("GROQ", "OLLAMA")
        ],
        **extra,
    }


@pytest.fixture
def calls(monkeypatch):
    seen = []

    async def read(*args, **kwargs):
        return {"success": True, "content": "2\n"}

    async def complete(**kwargs):
        seen.append(kwargs)
        message = SimpleNamespace(content=REJECT)
        return {"success": True, "model_used": "OLLAMA",
                "response": SimpleNamespace(choices=[SimpleNamespace(message=message)])}

    async def publish(state, event):
        pass

    monkeypatch.setattr(workflow, "execute_remote_tool", read)
    monkeypatch.setattr(workflow.model_router, "execute_completion", complete)
    monkeypatch.setattr(auditor, "publish", publish)
    yield seen
    connection_manager.clear_cancel("conv-audit")


@pytest.mark.asyncio
async def test_local_only_audits_with_ollama_alone(calls):
    result = await workflow.audit_node(_state(privacy_mode="LOCAL_ONLY"))
    assert result["audit_requests_fix"]
    assert calls[0]["local_only"] is True
    assert calls[0]["allowed_providers"] == ["OLLAMA"]
    assert [c.provider for c in calls[0]["candidates"]] == ["OLLAMA"]


@pytest.mark.asyncio
async def test_a_file_that_cannot_be_read_is_never_a_pass(calls, monkeypatch):
    async def gone(*args, **kwargs):
        raise ConnectionError("agent offline")

    async def approve(**kwargs):
        message = SimpleNamespace(content='{"verdict":"pass","summary":"ok","findings":[]}')
        return {"success": True, "model_used": "GROQ",
                "response": SimpleNamespace(choices=[SimpleNamespace(message=message)])}

    monkeypatch.setattr(workflow, "execute_remote_tool", gone)
    monkeypatch.setattr(workflow.model_router, "execute_completion", approve)
    result = await workflow.audit_node(_state())
    assert result["audit"]["verdict"] == "unavailable"
    assert "a.py" in result["audit"]["summary"]


@pytest.mark.asyncio
async def test_stop_during_the_audit_cancels_instead_of_fixing(calls, monkeypatch):
    complete = workflow.model_router.execute_completion

    async def stopped_meanwhile(**kwargs):
        connection_manager.get_cancel_event("conv-audit", user_id="user-audit").set()
        return await complete(**kwargs)

    monkeypatch.setattr(workflow.model_router, "execute_completion", stopped_meanwhile)
    result = await workflow.audit_node(_state())
    assert result["status"] == "CANCELLED"
    assert not result["audit_requests_fix"]


@pytest.mark.asyncio
async def test_findings_stand_when_the_fix_changed_nothing(calls):
    found = {"verdict": "changes_needed", "summary": "s", "findings": [{"file": "a.py", "issue": "bug"}]}
    result = await workflow.audit_node(_state(audit=found, audit_rounds=1, pass_changed_files=False))
    assert calls == [] and "audit" not in result and not result["audit_requests_fix"]
    await workflow.audit_node(_state(audit=found, audit_rounds=1, pass_changed_files=True))
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_a_page_function_nothing_calls_is_a_finding_even_if_the_model_passes_it(calls, monkeypatch):
    page = "<button onclick='start()'>Go</button><script>function start() {}\nfunction checkAnswer() {}</script>"
    assert [f["issue"].split("(")[0] for f in auditor.never_called({"index.html": page})] == ["checkAnswer"]
    assert auditor.never_called({"index.html": '<script src="a.js"></script>' + page, "a.js": page, "b.html": None}) == []

    async def read(*args, **kwargs):
        return {"success": True, "content": page}

    async def approve(**kwargs):
        message = SimpleNamespace(content='{"verdict":"pass","summary":"ok","findings":[]}')
        return {"success": True, "model_used": "GROQ",
                "response": SimpleNamespace(choices=[SimpleNamespace(message=message)])}

    monkeypatch.setattr(workflow, "execute_remote_tool", read)
    monkeypatch.setattr(workflow.model_router, "execute_completion", approve)
    result = await workflow.audit_node(_state(undo_buffer=[{"path": "index.html", "was_created": True}]))
    assert result["audit"]["verdict"] == "changes_needed" and result["audit_requests_fix"]
    assert "checkAnswer" in result["repair_context"]
