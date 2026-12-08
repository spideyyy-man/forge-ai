"""Regression tests for the workflow's pre-write checkpoint contract."""

import pytest

from app.agents import engineering_loop, workflow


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
    assert kwargs["timeout_seconds"] == 20
    assert captured["before_first_write"] is not None
    assert result["forge_checkpoint_id"] == "checkpoint-123"
