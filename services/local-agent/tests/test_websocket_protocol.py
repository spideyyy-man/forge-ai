"""Tests for negotiated local-agent WebSocket protocol envelopes."""

import json

import pytest

from app.connection.websocket_client import WebSocketClient


class FakeSocket:
    def __init__(self):
        self.sent = []

    async def send(self, payload):
        self.sent.append(json.loads(payload))


@pytest.mark.asyncio
async def test_v1_send_adds_authenticated_device_envelope():
    socket = FakeSocket()
    client = WebSocketClient(
        server_url="ws://localhost/ws/agent",
        device_id="device-123",
        auth_token="not-used-in-this-test",
        on_message=lambda _message: None,
    )
    client._ws = socket
    client._connected = True
    client._protocol_version = 1

    original = {"type": "heartbeat"}
    await client.send(original)

    sent = socket.sent[0]
    assert sent["type"] == "heartbeat"
    assert sent["protocol_version"] == 1
    assert sent["device_id"] == "device-123"
    assert sent["message_id"]
    assert sent["occurred_at"]
    assert "protocol_version" not in original


@pytest.mark.asyncio
async def test_legacy_send_does_not_inject_v1_fields():
    socket = FakeSocket()
    client = WebSocketClient(
        server_url="ws://localhost/ws/agent",
        device_id="device-123",
        auth_token="not-used-in-this-test",
        on_message=lambda _message: None,
    )
    client._ws = socket
    client._connected = True
    client._protocol_version = 0

    await client.send({"type": "heartbeat"})
    assert socket.sent == [{"type": "heartbeat"}]
