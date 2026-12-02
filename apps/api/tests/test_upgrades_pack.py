"""Tests for the 5-feature Forge AI upgrade pack:

1. Live token streaming + tool-call reassembly in ModelRouter.execute_completion().
2. Backend-enforced Plan-only (read-only) mode + batch multi-file diff approval.
3. Automatic pre-write Git checkpoint creation and event emission.
4. Full Stack configured workstream verification commands (approval-gated).
"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

import app.agents.workflow as workflow_mod
import app.providers.router as router_mod
from app.agents.engineering_loop import WRITE_TOOLS, run_engineering_loop
from app.core.project_settings import build_project_task_context
from app.providers.registry import ModelCapability
from app.providers.router import ModelRouter, RouterPolicy


def _tool_call(call_id: str, name: str, **kwargs):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(kwargs)),
    )


def _fake_msg(content: str = "", tool_calls=None):
    return SimpleNamespace(content=content, tool_calls=tool_calls or [])


@pytest.mark.asyncio
async def test_execute_completion_streams_deltas_and_reassembles_tool_calls(monkeypatch):
    chunks = [
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Hello ", tool_calls=None))]),
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="world!", tool_calls=None))]),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content=None,
                        tool_calls=[
                            SimpleNamespace(
                                index=0,
                                id="call_abc",
                                function=SimpleNamespace(name="read_file", arguments='{"path":'),
                            )
                        ],
                    )
                )
            ]
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content=None,
                        tool_calls=[
                            SimpleNamespace(
                                index=0,
                                id=None,
                                function=SimpleNamespace(name="", arguments='"app.js"}'),
                            )
                        ],
                    )
                )
            ]
        ),
    ]

    async def _fake_acompletion(**kwargs):
        assert kwargs["stream"] is True

        async def _gen():
            for ch in chunks:
                yield ch

        return _gen()

    monkeypatch.setattr(router_mod.litellm, "acompletion", _fake_acompletion)
    deltas = []

    async def _on_delta(piece: str):
        deltas.append(piece)

    router = ModelRouter()
    cap = ModelCapability(model_id="demo", provider="CUSTOM", litellm_id="openai/demo", api_base="http://127.0.0.1:11434/v1")
    res = await router.execute_completion(
        messages=[{"role": "user", "content": "hi"}],
        tools=[{"type": "function", "function": {"name": "read_file"}}],
        policy=RouterPolicy.QUALITY,
        configured_keys={"CUSTOM": ["ollama"]},
        candidates=[cap],
        on_delta=_on_delta,
    )

    assert res["success"] is True
    assert deltas == ["Hello ", "world!"]
    msg = res["response"].choices[0].message
    assert msg.content == "Hello world!"
    assert len(msg.tool_calls) == 1
    assert msg.tool_calls[0].id == "call_abc"
    assert msg.tool_calls[0].function.name == "read_file"
    assert json.loads(msg.tool_calls[0].function.arguments) == {"path": "app.js"}


@pytest.mark.asyncio
async def test_plan_only_mode_strips_write_tools_and_blocks_writes_in_trusted_code():
    seen_tools = []
    exec_calls = []
    step = 0

    async def complete(messages, tools):
        nonlocal step
        step += 1
        seen_tools.append([t["function"]["name"] for t in tools] if tools else [])
        if step == 1:
            # Even if a model hallucinates a write tool call in Plan-only mode, trusted code blocks it.
            return {
                "success": True,
                "message": _fake_msg(tool_calls=[_tool_call("w1", "apply_edit", path="a.py", content="x=1")]),
            }
        return {"success": True, "message": _fake_msg(content="Plan: 1. Inspect 2. Edit later.")}

    async def exec_tool(name, args):
        exec_calls.append((name, args))
        return {"success": True}

    result = await run_engineering_loop(
        description="Edit a.py to set x=1",
        repo_context="",
        workspace_path="/ws",
        complete=complete,
        exec_tool=exec_tool,
        request_approval=AsyncMock(return_value=True),
        emit=AsyncMock(),
        device_connected=True,
        read_only_mode=True,
    )

    assert seen_tools[0]
    assert set(seen_tools[0]).isdisjoint(WRITE_TOOLS)
    assert exec_calls == []
    assert result["modified_files"] == []


@pytest.mark.asyncio
async def test_batch_multi_file_edit_approval_and_auto_pre_write_checkpoint():
    proposals = []
    events = []
    checkpoint_calls = 0
    step = 0

    async def complete(messages, tools):
        nonlocal step
        step += 1
        if step == 1:
            return {
                "success": True,
                "message": _fake_msg(
                    tool_calls=[
                        _tool_call("e1", "apply_edit", path="frontend/app.js", content="// fe\n"),
                        _tool_call("e2", "apply_edit", path="backend/server.py", content="# be\n"),
                    ]
                ),
            }
        return {"success": True, "message": _fake_msg(content="Applied both files.")}

    async def exec_tool(name, args):
        if args.get("dry_run"):
            return {"success": True, "diff": f"+{args['content']}", "additions": 1, "deletions": 0, "created": True}
        return {"success": True, "created": True, "old_content": ""}

    async def request_approval(proposal):
        proposals.append(proposal)
        return True

    async def emit(event):
        events.append(event)

    async def before_first_write():
        nonlocal checkpoint_calls
        checkpoint_calls += 1
        return "cp-auto-999"

    result = await run_engineering_loop(
        description="Update frontend and backend files together.",
        repo_context="",
        workspace_path="/ws",
        complete=complete,
        exec_tool=exec_tool,
        request_approval=request_approval,
        emit=emit,
        device_connected=True,
        before_first_write=before_first_write,
    )

    # Single combined batch_edit approval covering both files
    assert len(proposals) == 1
    assert proposals[0]["kind"] == "batch_edit"
    assert [e["path"] for e in proposals[0]["edits"]] == ["frontend/app.js", "backend/server.py"]

    # Auto-checkpoint created once before the first write and emitted
    assert checkpoint_calls == 1
    assert result["checkpoint_id"] == "cp-auto-999"
    assert any(ev.get("event_type") == "checkpoint_created" and ev.get("checkpoint_id") == "cp-auto-999" for ev in events)
    assert result["modified_files"] == ["frontend/app.js", "backend/server.py"]


@pytest.mark.asyncio
async def test_configured_fullstack_verification_command_requires_approval_and_runs_tests(tmp_path):
    fe = tmp_path / "frontend"
    be = tmp_path / "backend"
    fe.mkdir()
    be.mkdir()

    ctx = build_project_task_context(
        project_name="DemoFS",
        project_root=str(tmp_path),
        raw_settings={
            "is_fullstack": True,
            "fullstack": {
                "frontend": {"relative_path": "frontend", "test_command": "npm test"},
                "backend": {"relative_path": "backend", "test_command": "pytest -q"},
            },
        },
        requested_work_mode="backend",
    )
    assert len(ctx["verification_commands"]) == 1
    assert ctx["verification_commands"][0]["test_command"] == "pytest -q"

    state = {
        "task_id": "conv-ver-1",
        "user_id": "user-1",
        "device_id": "dev-1",
        "workspace_path": ctx["workspace_path"],
        "agent_mode": "autonomous",
        "approval_policy": {"command": "approve"},
        "verification_commands": ctx["verification_commands"],
        "modified_files": ["server.py"],
        "status": "VERIFYING",
    }

    # Case 1: User approves configured command -> executes run_tests with test_command="pytest -q"
    with patch("app.websocket.manager.connection_manager.request_user_approval", new=AsyncMock(return_value=True)) as mock_apr, \
         patch.object(workflow_mod, "execute_remote_tool", new=AsyncMock(return_value={"success": True, "exit_code": 0})) as mock_exec:
        out = await workflow_mod.verification_node(state)
        mock_apr.assert_awaited_once()
        mock_exec.assert_awaited_once()
        assert mock_exec.call_args.args[1] == "run_tests"
        assert mock_exec.call_args.args[2]["test_command"] == "pytest -q"
        assert out["verification_status"] == "passed"

    # Case 2: User declines configured command -> skipped safely without running command
    with patch("app.websocket.manager.connection_manager.request_user_approval", new=AsyncMock(return_value=False)), \
         patch.object(workflow_mod, "execute_remote_tool", new=AsyncMock()) as mock_exec_declined:
        out_declined = await workflow_mod.verification_node(state)
        mock_exec_declined.assert_not_awaited()
        assert out_declined["verification_status"] == "skipped"
