"""Focused regression tests for issues uncovered during real-life E2E dogfooding:

1. No unintended cloud fallback when a user only configured a local/CUSTOM provider.
2. Repeated read on an edit task guides the model into a write-only turn instead of
   aborting with zero edits.
3. Deferred-action narration ("I will now generate ...") on an edit task triggers a
   single bounded nudge to call apply_edit/replace_in_file.
4. Shared project memory surfaces an explicit contract reminder next to the user task.
"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import app.providers.router as router_mod
from app.agents.engineering_loop import WRITE_TOOLS, run_engineering_loop
from app.providers.router import ModelRouter, RouterPolicy


def _tool_call(call_id: str, name: str, **kwargs):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(kwargs)),
    )


def _fake_msg(content: str = "", tool_calls=None):
    return SimpleNamespace(content=content, tool_calls=tool_calls or [])


async def _noop_emit(_event):
    pass


@pytest.mark.asyncio
async def test_configured_custom_provider_never_falls_back_to_unconfigured_cloud_models(monkeypatch):
    """If a user only configured CUSTOM (e.g. local Ollama) and discovery returned empty,
    the router must NOT silently dump MODEL_REGISTRY cloud providers (like GEMINI)."""
    called = AsyncMock()
    monkeypatch.setattr(router_mod.litellm, "acompletion", called)

    router = ModelRouter()
    res = await router.execute_completion(
        messages=[{"role": "user", "content": "Edit app.js"}],
        policy=RouterPolicy.QUALITY,
        configured_keys={"CUSTOM": ["ollama"]},
        candidates=[],
        local_only=False,
    )

    assert res["success"] is False
    assert "CUSTOM" in res["error"]
    called.assert_not_awaited()


@pytest.mark.asyncio
async def test_duplicate_read_on_edit_task_recovers_with_write_only_tools():
    """On an edit request, one accidental duplicate read should not abort the task;
    the next turn restricts tools to WRITE_TOOLS so the model can propose the edit."""
    seen_tool_names = []
    step_num = 0

    async def complete(messages, tools):
        nonlocal step_num
        step_num += 1
        seen_tool_names.append([t["function"]["name"] for t in tools] if tools else None)
        if step_num <= 2:
            return {"success": True, "message": _fake_msg(tool_calls=[_tool_call(f"r{step_num}", "read_file", path="app.js")])}
        if step_num == 3:
            return {
                "success": True,
                "message": _fake_msg(
                    tool_calls=[
                        _tool_call("w1", "replace_in_file", path="app.js", old_text="8000", new_text="8787")
                    ]
                ),
            }
        return {"success": True, "message": _fake_msg(content="Updated API_BASE in app.js.")}

    async def exec_tool(name, args):
        if name == "read_file":
            return {"success": True, "content": "const API_BASE = 'http://localhost:8000/api';"}
        if name == "replace_in_file":
            return {"success": True, "diff": "-8000\n+8787", "additions": 1, "deletions": 1}
        return {"success": False, "error": "unexpected"}

    async def approve(_proposal):
        return True

    result = await run_engineering_loop(
        description="Fix API_BASE in app.js to use port 8787.",
        repo_context="",
        workspace_path="/ws",
        complete=complete,
        exec_tool=exec_tool,
        request_approval=approve,
        emit=_noop_emit,
        device_connected=True,
    )

    # Turn 3 must have been write-only (no read_file) and succeeded in modifying app.js
    assert seen_tool_names[2] is not None
    assert set(seen_tool_names[2]).issubset(WRITE_TOOLS)
    assert "app.js" in result["modified_files"]


@pytest.mark.asyncio
@pytest.mark.parametrize("description, reply, fixing, nudged", [
    ("Build a quiz", "Here it is:\n```html\n" + "<p>x</p>\n" * 12 + "```", False, True),  # pasted, not written
    ("Build a quiz", "1. Create index.html\n2. Add ten questions", False, True),  # only a plan
    ("How do I add a quiz?", "Run it with:\n```\npython quiz.py\n```", False, False),
    ("The quiz is broken", "The click handler is missing.", True, True),  # a fix pass that only explains
    ("The quiz is broken", "The click handler is missing.", False, False),
])
async def test_code_shown_instead_of_written_gets_one_write_nudge(description, reply, fixing, nudged):
    offered = []

    async def complete(messages, tools):
        offered.append({t["function"]["name"] for t in tools})
        return {"success": True, "message": _fake_msg(content=reply)}

    result = await run_engineering_loop(
        description=description, repo_context="", workspace_path="/ws", complete=complete,
        exec_tool=AsyncMock(), request_approval=AsyncMock(), emit=_noop_emit, device_connected=True, fixing=fixing)
    assert len(offered) == (2 if nudged else 1)
    assert not nudged or offered[1] <= WRITE_TOOLS
    assert result["text"] == reply


@pytest.mark.asyncio
@pytest.mark.parametrize("exists, approved", [(False, True), (False, False), (True, True)])
async def test_a_file_pasted_twice_is_proposed_only_when_it_is_new(exists, approved):
    page = "<p>x</p>\n" * 12
    replies = [f"Let's create `index.html`:\n```html\n{page}```"] * 2 + ["Done."] * 2
    asked, written = [], []

    async def complete(messages, tools):
        return {"success": True, "message": _fake_msg(replies.pop(0))}

    async def exec_tool(name, args):
        if not args.get("dry_run"):
            written.append(args)
        return {"success": True, "created": not exists, "diff": "+x"}

    async def decide(proposal):
        asked.append(proposal["path"])
        return approved

    result = await run_engineering_loop(
        description="Build a page", repo_context="", workspace_path="/ws", complete=complete, exec_tool=exec_tool,
        request_approval=decide, emit=_noop_emit, device_connected=True)
    assert asked == ([] if exists else ["index.html"])
    assert result["modified_files"] == (["index.html"] if approved and not exists else [])
    assert [w["content"] for w in written] == ([page] if approved and not exists else [])


@pytest.mark.asyncio
async def test_a_rejected_change_is_not_asked_for_again():
    replies = [_fake_msg(tool_calls=[_tool_call("e1", "apply_edit", path="a.py", content="1")]), _fake_msg("Left as it was.")]
    asked = []

    async def complete(messages, tools):
        return {"success": True, "message": replies.pop(0)}

    async def reject(proposal):
        asked.append(proposal)
        return False

    result = await run_engineering_loop(
        description="Create a.py", repo_context="", workspace_path="/ws", complete=complete,
        exec_tool=AsyncMock(return_value={"success": True, "diff": "+1"}), request_approval=reject,
        emit=_noop_emit, device_connected=True)
    assert len(asked) == 1 and result["text"] == "Left as it was." and replies == []


@pytest.mark.asyncio
async def test_deferred_narration_on_edit_task_gets_one_write_nudge():
    """If the model narrates 'I will now generate server.py' without calling apply_edit,
    the loop nudges it once with write-only tools so it creates the file."""
    calls = 0

    async def complete(messages, tools):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"success": True, "message": _fake_msg(content="I will now generate server.py with full implementation.")}
        if calls == 2:
            assert tools is not None
            assert set(t["function"]["name"] for t in tools).issubset(WRITE_TOOLS)
            return {
                "success": True,
                "message": _fake_msg(
                    tool_calls=[_tool_call("e1", "apply_edit", path="server.py", content="print('ok')\n")]
                ),
            }
        return {"success": True, "message": _fake_msg(content="Created server.py.")}

    async def exec_tool(name, args):
        if name == "apply_edit":
            return {"success": True, "created": True, "diff": "+print('ok')", "additions": 1, "deletions": 0}
        return {"success": False}

    async def approve(_proposal):
        return True

    result = await run_engineering_loop(
        description="Create server.py on port 8787.",
        repo_context="",
        workspace_path="/ws",
        complete=complete,
        exec_tool=exec_tool,
        request_approval=approve,
        emit=_noop_emit,
        device_connected=True,
    )

    assert calls == 3
    assert "server.py" in result["modified_files"]


@pytest.mark.asyncio
async def test_shared_project_memory_adds_explicit_contract_reminder_in_user_message():
    captured_messages = []

    async def complete(messages, tools):
        captured_messages.extend(messages)
        return {"success": True, "message": _fake_msg(content="Done.")}

    await run_engineering_loop(
        description="Inspect backend API.",
        repo_context="",
        workspace_path="/ws",
        complete=complete,
        exec_tool=AsyncMock(return_value={"success": True}),
        request_approval=AsyncMock(return_value=True),
        emit=_noop_emit,
        device_connected=True,
        project_memory="API contracts: GET /api/state on port 8787",
    )

    user_msg = next(m for m in captured_messages if m["role"] == "user")
    assert "Shared Project Memory" in user_msg["content"]
