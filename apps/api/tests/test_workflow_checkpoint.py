"""Regression tests for the workflow's pre-write checkpoint contract."""

import asyncio

import pytest

from app.agents import engineering_loop, workflow
from app.websocket.manager import connection_manager


@pytest.mark.asyncio
async def test_coding_node_uses_registered_git_checkpoint_tool(monkeypatch):
    calls = []
    captured = {}

    async def fake_execute_remote_tool(device_id, name, arguments, **kwargs):
        calls.append((device_id, name, arguments, kwargs))
        return {"success": True, "checkpoint_id": "checkpoint-123"}

    async def fake_run_engineering_loop(**kwargs):
        captured.update(kwargs)
        checkpoint_id = await kwargs["before_first_write"]()
        assert checkpoint_id == "checkpoint-123"
        return {"text": "completed", "checkpoint_id": checkpoint_id}

    monkeypatch.setattr(workflow, "execute_remote_tool", fake_execute_remote_tool)
    monkeypatch.setattr(engineering_loop, "run_engineering_loop", fake_run_engineering_loop)

    result = await workflow.coding_node(
        {
            "task_id": "conversation-abcdef",
            "user_id": "user-1",
            "device_id": "device-1",
            "workspace_path": "D:/workspace",
            "project_root": "D:/workspace/project",
            "description": "Update a file safely",
            "agent_mode": "agent",
            "execution_id": "execution-1",
        }
    )

    assert len(calls) == 1
    device_id, tool_name, arguments, kwargs = calls[0]
    assert device_id == "device-1"
    assert tool_name == "git_create_checkpoint"
    assert arguments == {
        "repo_path": "D:/workspace/project",
        "message": "Forge auto-checkpoint before task conversa",
    }
    assert kwargs["user_id"] == "user-1"
    assert kwargs["timeout_seconds"] == 60
    assert captured["before_first_write"] is not None
    assert result["forge_checkpoint_id"] == "checkpoint-123"


@pytest.mark.asyncio
@pytest.mark.parametrize("agrees", [True, False])
async def test_a_folder_without_git_offers_git_init(monkeypatch, agrees):
    tools, asked = [], []

    async def tool(device_id, name, arguments, **kwargs):
        tools.append(name)
        if name == "git_init":
            return {"success": True}
        return ({"success": True, "checkpoint_id": "cp"} if "git_init" in tools
                else {"success": False, "error": "Not a git repository: D:/new - D:/new"})

    async def ask(user_id, conversation_id, proposal, **kwargs):
        asked.append(proposal["command"])
        return agrees

    async def loop(**kwargs):
        return {"text": "done", "checkpoint_id": await kwargs["before_first_write"]()}

    monkeypatch.setattr(workflow, "execute_remote_tool", tool)
    monkeypatch.setattr(connection_manager, "request_user_approval", ask)
    monkeypatch.setattr(engineering_loop, "run_engineering_loop", loop)
    result = await workflow.coding_node({
        "task_id": "conversation-git", "user_id": "u", "device_id": "d", "workspace_path": "D:/new",
        "description": "Create a page", "execution_id": "e",
    })
    assert asked == ["git init"]
    assert result["forge_checkpoint_id"] == ("cp" if agrees else None)
    assert ("git_init" in tools) is agrees


@pytest.mark.asyncio
async def test_stop_interrupts_a_model_that_is_still_answering(monkeypatch):
    abandoned = []

    async def endless(**kwargs):
        connection_manager.request_cancel("conv-endless", user_id="user-1")
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            abandoned.append(True)
            raise

    monkeypatch.setattr(workflow.model_router, "execute_completion", endless)
    try:
        result = await asyncio.wait_for(workflow.coding_node({
            "task_id": "conv-endless", "user_id": "user-1", "device_id": None, "workspace_path": "D:/w",
            "description": "Build a page", "execution_id": "e"}), timeout=10)
        await asyncio.sleep(0)
    finally:
        connection_manager.clear_cancel("conv-endless")
    assert result["status"] == "CANCELLED" and abandoned == [True]
