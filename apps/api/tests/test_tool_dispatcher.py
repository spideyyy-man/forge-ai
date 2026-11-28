import pytest

from app.agents.tool_dispatcher import execute_remote_tool
from app.websocket.manager import connection_manager


@pytest.mark.asyncio
async def test_send_failure_removes_pending_tool_request(monkeypatch):
    before = set(connection_manager.pending_requests)

    monkeypatch.setattr(connection_manager, "is_device_connected", lambda device_id: True)

    async def fail_send(device_id, payload):
        raise ConnectionError("socket closed during send")

    monkeypatch.setattr(connection_manager, "send_to_device", fail_send)

    with pytest.raises(ConnectionError, match="socket closed"):
        await execute_remote_tool(
            "device-id",
            "read_file",
            {"path": "README.md"},
            timeout_seconds=1,
        )

    assert set(connection_manager.pending_requests) == before
