"""Tests for explicit, device-scoped workspace approval."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import AgentConfig
from app.main import ForgeAgent


class _FakeSocket:
    def __init__(self):
        self.messages = []

    async def send(self, message):
        self.messages.append(message)


def test_workspace_approval_canonicalizes_narrow_roots_and_blocks_broadening(tmp_path: Path):
    project = tmp_path / "todo"
    nested = project / "src"
    nested.mkdir(parents=True)

    config = AgentConfig()
    resolved, covered = config.resolve_workspace_approval(project)
    assert resolved == project.resolve()
    assert covered is False

    stored, changed = config.add_approved_workspace(project)
    assert stored == str(project.resolve())
    assert changed is True

    resolved_nested, nested_covered = config.resolve_workspace_approval(nested)
    assert resolved_nested == nested.resolve()
    assert nested_covered is True

    with pytest.raises(ValueError, match="narrower"):
        config.resolve_workspace_approval(tmp_path)


def test_workspace_approval_rejects_roots_and_missing_paths(tmp_path: Path):
    config = AgentConfig()
    with pytest.raises(ValueError, match="absolute"):
        config.resolve_workspace_approval("relative/project")
    with pytest.raises(ValueError, match="drive or filesystem root"):
        config.resolve_workspace_approval(Path(tmp_path.anchor))
    with pytest.raises(ValueError, match="does not exist"):
        config.resolve_workspace_approval(tmp_path / "missing")


@pytest.mark.asyncio
async def test_workspace_approval_control_persists_and_updates_live_validator(tmp_path: Path):
    project = tmp_path / "todo"
    project.mkdir()
    config_path = tmp_path / "forge-agent.toml"
    config = AgentConfig()
    socket = _FakeSocket()
    agent = ForgeAgent.__new__(ForgeAgent)
    agent.config = config
    agent.config_path = config_path
    agent.path_validator = SimpleNamespace(approved_workspaces=config.approved_workspaces)
    agent.ws_client = socket

    async def request(action: str, path: str | None = None):
        await agent._handle_workspace_approval_request({
            "correlation_id": "request-1",
            "action": action,
            "path": str(path) if path else None,
        })
        return socket.messages[-1]

    preview = await request("inspect", project)
    assert preview["success"] is True
    assert preview["already_approved"] is False
    assert config.approved_workspaces == []

    approved = await request("approve", project)
    assert approved["success"] is True
    assert approved["changed"] is True
    assert agent.path_validator.approved_workspaces == [str(project.resolve())]
    assert config_path.exists()

    reloaded = AgentConfig.load(config_path)
    assert reloaded.approved_workspaces == [str(project.resolve())]

    revoked = await request("revoke", project)
    assert revoked["success"] is True
    assert revoked["approved_workspaces"] == []
    assert agent.path_validator.approved_workspaces == []
