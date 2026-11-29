"""Tests for the real verify -> self-repair wiring in the workflow."""
import pytest

import app.agents.workflow as wf


@pytest.fixture
def base_state():
    return {
        "task_id": "t", "user_id": "u", "device_id": "dev", "workspace_path": "/ws",
        "description": "do it", "modified_files": ["/ws/a.py"], "retry_count": 0, "max_retries": 2,
    }


async def test_verification_skipped_when_no_files_changed(monkeypatch, base_state):
    base_state["modified_files"] = []
    called = {"n": 0}

    async def fake_exec(*a, **k):
        called["n"] += 1
        return {"success": True}

    monkeypatch.setattr(wf, "execute_remote_tool", fake_exec)
    out = await wf.verification_node(base_state)
    assert out["verification_passed"] is True
    assert called["n"] == 0  # no tests run when nothing changed


async def test_verification_skipped_when_no_framework(monkeypatch, base_state):
    async def fake_exec(device_id, tool, args):
        return {"success": False, "error": "No test framework detected", "status": "no_tests"}

    monkeypatch.setattr(wf, "execute_remote_tool", fake_exec)
    out = await wf.verification_node(base_state)
    # A valid change is not failed just because the project has no tests.
    assert out["verification_passed"] is True


async def test_verification_fails_and_captures_output(monkeypatch, base_state):
    async def fake_exec(device_id, tool, args):
        assert tool == "run_tests"
        return {"success": False, "exit_code": 1, "test_command": "pytest",
                "stdout": "collected 2 items\n", "stderr": "E   assert 1 == 2\n"}

    monkeypatch.setattr(wf, "execute_remote_tool", fake_exec)
    out = await wf.verification_node(base_state)
    assert out["verification_passed"] is False
    assert out["status"] == "FAILED"
    assert "assert 1 == 2" in out["error"]
    assert "pytest" in out["error"]


async def test_verification_transport_failure_is_unverified_and_not_repaired(monkeypatch, base_state):
    async def fake_exec(*args, **kwargs):
        raise TimeoutError("agent disconnected while running tests")

    monkeypatch.setattr(wf, "execute_remote_tool", fake_exec)
    out = await wf.verification_node(base_state)
    assert out["verification_passed"] is False
    assert out["status"] == "UNVERIFIED"
    assert out["verification_status"] == "unverified"
    assert "agent disconnected" in out["error"]
    assert wf.should_repair({**base_state, **out, "retry_count": 0}) == "completed"


async def test_verification_passes_on_green_tests(monkeypatch, base_state):
    async def fake_exec(device_id, tool, args):
        return {"success": True, "exit_code": 0, "test_command": "pytest", "stdout": "2 passed\n"}

    monkeypatch.setattr(wf, "execute_remote_tool", fake_exec)
    out = await wf.verification_node(base_state)
    assert out["verification_passed"] is True
    assert out["verification_status"] == "passed"
    assert out["error"] is None


def test_should_repair_routing():
    assert wf.should_repair({"verification_passed": True}) == "completed"
    assert wf.should_repair({"verification_passed": False, "retry_count": 0, "max_retries": 2}) == "repair"
    assert wf.should_repair({"verification_passed": False, "retry_count": 2, "max_retries": 2}) == "completed"


async def test_repair_node_sets_repair_context():
    out = await wf.repair_node({"retry_count": 0, "max_retries": 2, "error": "boom: tests failed"})
    assert out["retry_count"] == 1
    assert out["repair_context"] == "boom: tests failed"


async def test_planner_uses_source_context_for_a_structured_model_plan(monkeypatch, base_state):
    from types import SimpleNamespace

    base_state["repo_context"] = "Files: src/app.py, tests/test_app.py"
    async def fake_completion(**kwargs):
        assert "src/app.py" in kwargs["messages"][1]["content"]
        assert "workspace-relative" not in kwargs["messages"][1]["content"]
        return {
            "success": True,
            "response": SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
                content='{"steps":["Inspect src/app.py", "Update the behavior", "Run tests/test_app.py"]}'
            ))]),
        }

    monkeypatch.setattr(wf.model_router, "execute_completion", fake_completion)
    out = await wf.planner_node(base_state)
    assert out["plan_source"] == "model"
    assert out["plan"] == ["Inspect src/app.py", "Update the behavior", "Run tests/test_app.py"]
    assert "repository-informed model draft" in out["messages"][0]["content"]


async def test_planner_uses_explicit_fallback_when_model_is_unavailable(monkeypatch, base_state):
    async def fake_completion(**kwargs):
        return {"success": False, "error": "no installed model"}

    monkeypatch.setattr(wf.model_router, "execute_completion", fake_completion)
    out = await wf.planner_node(base_state)
    assert out["plan_source"] == "fallback"
    assert len(out["plan"]) == 5
    assert "fallback checklist" in out["messages"][0]["content"]
