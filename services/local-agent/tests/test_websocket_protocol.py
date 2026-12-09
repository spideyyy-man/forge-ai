"""Tests for negotiated local-agent WebSocket protocol envelopes."""

import json
import sqlite3

import pytest

from app.connection.websocket_client import WebSocketClient


class FakeSocket:
    def __init__(self):
        self.sent = []

    async def send(self, payload):
        self.sent.append(json.loads(payload))


@pytest.mark.asyncio
async def test_v1_send_adds_authenticated_device_envelope(tmp_path):
    socket = FakeSocket()
    client = WebSocketClient(
        server_url="ws://localhost/ws/agent",
        device_id="device-123",
        auth_token="not-used-in-this-test",
        on_message=lambda _message: None,
        inbox_path=tmp_path / "inbox.sqlite3",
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
async def test_legacy_send_does_not_inject_v1_fields(tmp_path):
    socket = FakeSocket()
    client = WebSocketClient(
        server_url="ws://localhost/ws/agent",
        device_id="device-123",
        auth_token="not-used-in-this-test",
        on_message=lambda _message: None,
        inbox_path=tmp_path / "inbox.sqlite3",
    )
    client._ws = socket
    client._connected = True
    client._protocol_version = 0

    await client.send({"type": "heartbeat"})
    assert socket.sent == [{"type": "heartbeat"}]


@pytest.mark.asyncio
async def test_v1_inbound_is_persisted_and_duplicate_dispatch_is_suppressed(tmp_path):
    handled = []
    socket = FakeSocket()

    async def on_message(message):
        handled.append(message["message_id"])

    client = WebSocketClient(
        server_url="ws://localhost/ws/agent",
        device_id="device-123",
        auth_token="not-used",
        on_message=on_message,
        inbox_path=tmp_path / "inbox.sqlite3",
    )
    client._ws = socket
    client._connected = True
    client._protocol_version = 1
    message = {
        "type": "execution_release",
        "protocol_version": 1,
        "message_id": "server-message-1",
        "device_id": "device-123",
        "occurred_at": "2026-12-09T10:00:00+00:00",
    }

    await client._dispatch_inbound(message)
    await client._dispatch_inbound(message)

    assert handled == ["server-message-1"]
    assert [item["status"] for item in socket.sent] == ["processed", "duplicate"]
    assert all(item["type"] == "message_ack" for item in socket.sent)


@pytest.mark.asyncio
async def test_v1_inbound_processing_crash_is_not_automatically_replayed(tmp_path):
    from app.connection.transport_store import DeviceInboxStore

    inbox_path = tmp_path / "inbox.sqlite3"
    message = {
        "type": "tool_request",
        "protocol_version": 1,
        "message_id": "side-effect-uncertain",
        "device_id": "device-123",
        "occurred_at": "2026-12-09T10:00:00+00:00",
    }
    # Simulate a process crash after claiming the message but before completion.
    assert DeviceInboxStore(inbox_path).claim(message) == "new"

    handled = []
    socket = FakeSocket()

    async def on_message(_message):
        handled.append(True)

    client = WebSocketClient(
        server_url="ws://localhost/ws/agent",
        device_id="device-123",
        auth_token="not-used",
        on_message=on_message,
        inbox_path=inbox_path,
    )
    client._ws = socket
    client._connected = True
    client._protocol_version = 1

    await client._dispatch_inbound(message)

    assert handled == []
    assert socket.sent[0]["type"] == "message_ack"
    assert socket.sent[0]["status"] == "uncertain"


@pytest.mark.asyncio
async def test_v1_outbox_encrypts_payload_and_replays_only_after_safe_policy(tmp_path):
    import sqlite3

    socket = FakeSocket()

    async def on_message(_message):
        return None

    client = WebSocketClient(
        server_url="ws://localhost/ws/agent",
        device_id="device-123",
        auth_token="local-test-secret",
        on_message=on_message,
        inbox_path=tmp_path / "transport.sqlite3",
    )
    client._ws = socket
    client._connected = True
    client._protocol_version = 1

    assert await client.send({"type": "tool_response", "correlation_id": "tool-1", "result": "now"}) is True

    # Re-open the same transport database to simulate a process restart.
    restarted = WebSocketClient(
        server_url="ws://localhost/ws/agent",
        device_id="device-123",
        auth_token="local-test-secret",
        on_message=on_message,
        inbox_path=tmp_path / "transport.sqlite3",
    )
    restarted._ws = socket
    restarted._connected = True
    restarted._protocol_version = 1
    queued = restarted._inbox.replayable()
    assert len(queued) == 1
    assert queued[0]["type"] == "tool_response"
    assert await restarted._replay_outbound() == 1
    assert socket.sent[-1]["message_id"] == queued[0]["message_id"]

    with sqlite3.connect(restarted._inbox.path) as db:
        encrypted = db.execute(
            "SELECT encrypted_payload FROM outbound_messages"
        ).fetchone()[0]
    assert b"local-test-secret" not in encrypted

    ack = {
        "type": "message_ack",
        "protocol_version": 1,
        "message_id": "server-ack-1",
        "device_id": "device-123",
        "occurred_at": "2026-12-09T10:00:00+00:00",
        "acknowledged_message_id": queued[0]["message_id"],
        "status": "processed",
    }
    await restarted._dispatch_inbound(ack)
    assert restarted._inbox.replayable() == []


@pytest.mark.asyncio
async def test_v1_non_replay_safe_outbound_becomes_uncertain_after_attempt(tmp_path):
    client = WebSocketClient(
        server_url="ws://localhost/ws/agent",
        device_id="device-123",
        auth_token="local-test-secret",
        on_message=lambda _message: None,
        inbox_path=tmp_path / "transport.sqlite3",
    )
    client._ws = FakeSocket()
    client._connected = True
    client._protocol_version = 1

    assert await client.send({
        "type": "execution_lease_heartbeat",
        "execution_id": "execution-1",
    }) is True
    assert client._inbox.replayable() == []

    client._inbox.mark_ambiguous()
    with sqlite3.connect(client._inbox.path) as db:
        status = db.execute(
            "SELECT status FROM outbound_messages"
        ).fetchone()[0]
    assert status == "UNCERTAIN"


@pytest.mark.asyncio
async def test_deferred_tool_handler_is_acknowledged_only_after_completion(tmp_path):
    import asyncio

    completion = asyncio.get_running_loop().create_future()
    socket = FakeSocket()

    async def on_message(_message):
        return completion

    client = WebSocketClient(
        server_url="ws://localhost/ws/agent",
        device_id="device-123",
        auth_token="deferred-test-secret",
        on_message=on_message,
        inbox_path=tmp_path / "deferred.sqlite3",
    )
    client._ws = socket
    client._connected = True
    client._protocol_version = 1

    message = {
        "type": "tool_request",
        "protocol_version": 1,
        "message_id": "deferred-tool-1",
        "device_id": "device-123",
        "occurred_at": "2026-12-09T10:00:00+00:00",
    }
    await client._dispatch_inbound(message)
    await asyncio.sleep(0)
    assert socket.sent == []

    completion.set_result(True)
    await asyncio.gather(*list(client._deferred_tasks))
    assert socket.sent[0]["type"] == "message_ack"
    assert socket.sent[0]["status"] == "processed"
