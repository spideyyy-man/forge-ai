"""Regression tests for authenticated device message routing."""
import pytest
from app.websocket import handlers


class FakeFuture:
    def __init__(self):
        self.done_called = False
        self.value = None
    def done(self):
        return self.done_called
    def set_result(self, value):
        self.value = value
        self.done_called = True


class FakeWS:
    def __init__(self):
        self.sent = []
    async def send_json(self, message):
        self.sent.append(message)


async def test_tool_response_from_wrong_device_is_ignored(monkeypatch):
    from app.websocket.manager import connection_manager
    ws = FakeWS()
    connection_manager.user_connections["owner"] = ws
    future = FakeFuture()
    connection_manager.pending_requests["corr"] = {
        "future": future, "device_id": "device-A", "user_id": "owner",
    }
    try:
        await handlers.handle_device_message({
            "type": "tool_response", "correlation_id": "corr",
            "success": True, "result": {"secret": "not-for-device-B"},
        }, "device-B")
        assert future.done_called is False
        assert ws.sent == []
    finally:
        connection_manager.pending_requests.pop("corr", None)
        connection_manager.user_connections.pop("owner", None)


async def test_execution_stream_uses_device_owner_not_payload_user(monkeypatch):
    from app.websocket.manager import connection_manager
    ws_owner, ws_attacker = FakeWS(), FakeWS()
    connection_manager.user_connections["owner"] = ws_owner
    connection_manager.user_connections["attacker"] = ws_attacker
    async def owner(device_id):
        assert device_id == "device-A"
        return "owner"
    monkeypatch.setattr(handlers, "_authenticated_device_owner", owner)
    try:
        await handlers.handle_device_message({
            "type": "execution_stream", "user_id": "attacker", "content": "hello",
        }, "device-A")
        assert len(ws_owner.sent) == 1
        assert ws_attacker.sent == []
    finally:
        connection_manager.user_connections.pop("owner", None)
        connection_manager.user_connections.pop("attacker", None)
