"""Tests for authenticated user WebSockets and device trust lifecycle."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.core.database as db_mod
import app.main as main_mod
from app.core.database import Base, get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    generate_device_token,
    hash_device_token,
    hash_password,
)
from app.models.conversation import Conversation, Message
from app.models.device import Device, DeviceStatus, DeviceType
from app.models.user import User
from app.websocket.manager import connection_manager


@pytest.fixture
def isolated_db(monkeypatch):
    """Create a fresh in-memory SQLite DB wired into FastAPI and WebSocket handlers."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())

    monkeypatch.setattr(db_mod, "AsyncSessionLocal", session_factory)

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = _override_get_db
    connection_manager.user_connections.clear()
    connection_manager.device_connections.clear()
    connection_manager.device_protocol_versions.clear()
    connection_manager.pending_approvals.clear()

    yield session_factory

    main_mod.app.dependency_overrides.pop(get_db, None)
    connection_manager.user_connections.clear()
    connection_manager.device_connections.clear()
    connection_manager.device_protocol_versions.clear()
    connection_manager.pending_approvals.clear()
    asyncio.run(engine.dispose())


def _create_user(session_factory, email: str, username: str, is_active: bool = True) -> User:
    user = User(
        id=uuid.uuid4(),
        email=email,
        username=username,
        hashed_password=hash_password("strongpassword123"),
        is_active=is_active,
        is_verified=True,
    )

    async def _insert():
        async with session_factory() as db:
            db.add(user)
            await db.commit()

    asyncio.run(_insert())
    return user


# --- User WebSocket Authentication & Identity Binding ---

def test_public_database_health_endpoint_does_not_disclose_driver_errors(isolated_db):
    class _BrokenDatabase:
        async def execute(self, _query):
            raise RuntimeError("postgresql://internal-user:private-password@db.internal/private-schema")

    async def _broken_get_db():
        yield _BrokenDatabase()

    main_mod.app.dependency_overrides[get_db] = _broken_get_db
    response = TestClient(main_mod.app).get("/api/health/db")
    main_mod.app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 503
    assert response.json() == {"status": "unhealthy", "database": "disconnected"}
    assert "private-password" not in response.text
    assert "db.internal" not in response.text


def test_user_ws_rejects_query_string_token(isolated_db):
    user = _create_user(isolated_db, "alice@test.local", "alice")
    token = create_access_token(subject=str(user.id))
    client = TestClient(main_mod.app)

    with client.websocket_connect(f"/ws/user/{user.id}?token={token}") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "auth_error"
        assert "query" in msg["message"].lower()


def test_user_ws_rejects_missing_or_invalid_first_frame(isolated_db):
    user = _create_user(isolated_db, "alice@test.local", "alice")
    client = TestClient(main_mod.app)

    with client.websocket_connect(f"/ws/user/{user.id}") as ws:
        ws.send_json({"type": "ping"})
        msg = ws.receive_json()
        assert msg["type"] == "auth_error"


def test_user_ws_rejects_invalid_and_expired_and_refresh_tokens(isolated_db):
    user = _create_user(isolated_db, "alice@test.local", "alice")
    client = TestClient(main_mod.app)

    expired_token = create_access_token(
        subject=str(user.id),
        expires_delta=timedelta(seconds=-10),
    )
    refresh_token = create_refresh_token(subject=str(user.id))

    for bad_token in ("not-a-jwt", expired_token, refresh_token):
        with client.websocket_connect(f"/ws/user/{user.id}") as ws:
            ws.send_json({"type": "auth", "token": bad_token})
            msg = ws.receive_json()
            assert msg["type"] == "auth_error"


def test_user_ws_rejects_inactive_user(isolated_db):
    user = _create_user(isolated_db, "disabled@test.local", "disabled", is_active=False)
    token = create_access_token(subject=str(user.id))
    client = TestClient(main_mod.app)

    with client.websocket_connect(f"/ws/user/{user.id}") as ws:
        ws.send_json({"type": "auth", "token": token})
        msg = ws.receive_json()
        assert msg["type"] == "auth_error"
        assert "inactive" in msg["message"].lower()


def test_user_ws_blocks_impersonation_of_another_user(isolated_db):
    alice = _create_user(isolated_db, "alice@test.local", "alice")
    bob = _create_user(isolated_db, "bob@test.local", "bob")
    alice_token = create_access_token(subject=str(alice.id))
    client = TestClient(main_mod.app)

    with client.websocket_connect(f"/ws/user/{bob.id}") as ws:
        ws.send_json({"type": "auth", "token": alice_token})
        msg = ws.receive_json()
        assert msg["type"] == "auth_error"
        assert "mismatch" in msg["message"].lower()

    assert str(bob.id) not in connection_manager.user_connections
    assert str(alice.id) not in connection_manager.user_connections


def test_user_ws_accepts_valid_first_frame_and_routes_by_jwt_identity(isolated_db):
    alice = _create_user(isolated_db, "alice@test.local", "alice")
    token = create_access_token(subject=str(alice.id))
    client = TestClient(main_mod.app)

    # Works via /ws/user/{id} matching JWT
    with client.websocket_connect(f"/ws/user/{alice.id}") as ws:
        ws.send_json({"type": "auth", "token": token})
        auth_resp = ws.receive_json()
        assert auth_resp == {"type": "auth_success", "user_id": str(alice.id)}
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}

    # Works via /ws/user without path param (identity strictly from JWT)
    with client.websocket_connect("/ws/user", headers={"Authorization": f"Bearer {token}"}) as ws:
        auth_resp = ws.receive_json()
        assert auth_resp == {"type": "auth_success", "user_id": str(alice.id)}
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


@pytest.mark.parametrize("forged_role", ["SYSTEM", "ASSISTANT", "TOOL", "system", "assistant", "tool"])
def test_message_api_rejects_forged_trusted_roles(isolated_db, forged_role):
    alice = _create_user(isolated_db, "message-role@test.local", "message-role")
    conversation = Conversation(user_id=alice.id, title="Role boundary test")

    async def _seed_conversation():
        async with isolated_db() as db:
            db.add(conversation)
            await db.commit()
            return conversation.id

    conversation_id = asyncio.run(_seed_conversation())
    client = TestClient(main_mod.app)
    token = create_access_token(subject=str(alice.id))
    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"role": forged_role, "content": "Injected privileged message"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 422

    async def _assert_no_message_was_persisted():
        from sqlalchemy import select, func
        async with isolated_db() as db:
            count = (await db.execute(
                select(func.count()).select_from(Message).where(
                    Message.conversation_id == conversation_id
                )
            )).scalar_one()
            assert count == 0

    asyncio.run(_assert_no_message_was_persisted())


def test_cross_user_approval_decision_is_rejected():
    loop = asyncio.new_event_loop()
    try:
        fut = loop.create_future()
        connection_manager.pending_approvals["appr-1"] = {"future": fut, "user_id": "alice-id"}
        assert connection_manager.resolve_approval("appr-1", True, user_id="bob-id") is False
        assert not fut.done()
        assert connection_manager.resolve_approval("appr-1", True, user_id="alice-id") is True
        assert fut.result() is True
        # The decision is consumed immediately; duplicate/replayed frames cannot match.
        assert connection_manager.resolve_approval("appr-1", True, user_id="alice-id") is False
        assert "appr-1" not in connection_manager.pending_approvals
    finally:
        connection_manager.pending_approvals.pop("appr-1", None)
        loop.close()


# --- Device Trust Lifecycle: Pairing, Auth, Heartbeat, Revocation ---

def test_device_pairing_and_revocation_lifecycle(isolated_db):
    alice = _create_user(isolated_db, "alice@test.local", "alice")
    token = create_access_token(subject=str(alice.id))
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(main_mod.app)

    # 1. Register device
    reg = client.post(
        "/api/devices/register",
        json={"name": "Workstation", "device_type": "WINDOWS"},
        headers=headers,
    )
    assert reg.status_code == 201
    device_data = reg.json()
    device_id = device_data["id"]
    pairing_code = device_data["pairing_code"]
    assert pairing_code and "-" in pairing_code

    # 2. Pair device with valid code
    pair = client.post(
        "/api/devices/pair",
        json={"device_id": device_id, "pairing_code": pairing_code},
    )
    assert pair.status_code == 200
    auth_token = pair.json()["auth_token"]
    assert auth_token.startswith("forge_dev_")

    # Re-pairing an already paired device returns 409
    pair_again = client.post(
        "/api/devices/pair",
        json={"device_id": device_id, "pairing_code": pairing_code},
    )
    assert pair_again.status_code == 409

    # 3. Connect agent over /ws/agent with invalid token -> rejected
    with client.websocket_connect("/ws/agent") as ws:
        ws.send_json({"type": "auth", "device_id": device_id, "auth_token": "wrong-token"})
        msg = ws.receive_json()
        assert msg["type"] == "auth_error"

    # 4. Connect agent with valid token, send heartbeat, then revoke device via REST
    with client.websocket_connect("/ws/agent") as ws:
        ws.send_json({"type": "auth", "device_id": device_id, "auth_token": auth_token})
        auth_success = ws.receive_json()
        assert auth_success["type"] == "auth_success"
        assert auth_success["protocol_version"] == 0  # Existing clients remain on legacy v0.
        assert connection_manager.device_protocol_versions[device_id] == 0
        assert connection_manager.is_device_connected(device_id) is True

        ws.send_json({"type": "heartbeat", "device_id": device_id})

        # Revoke while connected: must immediately close the active socket
        rev = client.delete(f"/api/devices/{device_id}", headers=headers)
        assert rev.status_code == 204
        assert connection_manager.is_device_connected(device_id) is False

        # Agent receives auth_error / disconnect notice
        revoked_notice = ws.receive_json()
        assert revoked_notice["type"] == "auth_error"
        assert "revoked" in revoked_notice["message"].lower()

    # 5. Reconnecting with the revoked device's token is rejected
    with client.websocket_connect("/ws/agent") as ws:
        ws.send_json({"type": "auth", "device_id": device_id, "auth_token": auth_token})
        msg = ws.receive_json()
        assert msg["type"] == "auth_error"
        assert "revoked" in msg["message"].lower()


def test_device_lifecycle_status_cannot_be_mutated_through_metadata_patch(isolated_db):
    alice = _create_user(isolated_db, "device-status@test.local", "device-status")
    device = Device(
        user_id=alice.id,
        name="Lifecycle Device",
        device_type="WINDOWS",
        status=DeviceStatus.ACTIVE,
        auth_token_hash=hash_device_token(generate_device_token()),
    )

    async def _seed_device():
        async with isolated_db() as db:
            db.add(device)
            await db.commit()

    asyncio.run(_seed_device())
    device_id = str(device.id)
    connection_manager.device_connections[device_id] = object()
    client = TestClient(main_mod.app)
    token = create_access_token(subject=str(alice.id))
    headers = {"Authorization": f"Bearer {token}"}

    forged_status = client.patch(
        f"/api/devices/{device_id}",
        json={"status": "REVOKED"},
        headers=headers,
    )
    assert forged_status.status_code == 422

    current = client.get(f"/api/devices/{device_id}", headers=headers)
    assert current.status_code == 200
    assert current.json()["status"] == "ACTIVE"
    assert connection_manager.is_device_connected(device_id)


def test_expired_pairing_code_is_rejected(isolated_db):
    alice = _create_user(isolated_db, "alice@test.local", "alice")
    dev_id = uuid.uuid4()

    async def _seed_expired():
        async with isolated_db() as db:
            db.add(
                Device(
                    id=dev_id,
                    user_id=alice.id,
                    name="ExpiredDev",
                    device_type="WINDOWS",
                    status=DeviceStatus.PENDING,
                    pairing_code="ABCD-EFGH",
                    pairing_code_expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
                )
            )
            await db.commit()

    asyncio.run(_seed_expired())
    client = TestClient(main_mod.app)
    resp = client.post(
        "/api/devices/pair",
        json={"device_id": str(dev_id), "pairing_code": "ABCD-EFGH"},
    )
    assert resp.status_code == 400
    assert "expired" in resp.json()["detail"].lower()


def test_pairing_attempts_persist_and_lock_then_allow_after_expiry(isolated_db):
    alice = _create_user(isolated_db, "pair-lock@test.local", "pair-lock")
    token = create_access_token(subject=str(alice.id))
    client = TestClient(main_mod.app)

    registered = client.post(
        "/api/devices/register",
        json={"name": "Pair Lock Test", "device_type": "WINDOWS"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert registered.status_code == 201
    device_id = registered.json()["id"]
    pairing_code = registered.json()["pairing_code"]
    wrong_code = pairing_code[:-1] + ("A" if pairing_code[-1] != "A" else "B")

    for attempt in range(4):
        response = client.post(
            "/api/devices/pair",
            json={"device_id": device_id, "pairing_code": wrong_code},
        )
        assert response.status_code == 404, f"attempt {attempt + 1}: {response.text}"

    fifth = client.post(
        "/api/devices/pair",
        json={"device_id": device_id, "pairing_code": wrong_code},
    )
    assert fifth.status_code == 429
    assert int(fifth.headers["retry-after"]) > 0

    locked_valid_attempt = client.post(
        "/api/devices/pair",
        json={"device_id": device_id, "pairing_code": pairing_code},
    )
    assert locked_valid_attempt.status_code == 429

    async def _inspect_and_expire_lockout():
        from sqlalchemy import select, update
        async with isolated_db() as db:
            device = (await db.execute(select(Device).where(Device.id == uuid.UUID(device_id)))).scalar_one()
            assert device.pairing_failed_attempts == 5
            assert device.pairing_locked_until is not None
            await db.execute(
                update(Device)
                .where(Device.id == device.id)
                .values(pairing_locked_until=datetime.now(timezone.utc) - timedelta(seconds=1))
            )
            await db.commit()

    asyncio.run(_inspect_and_expire_lockout())

    paired = client.post(
        "/api/devices/pair",
        json={"device_id": device_id, "pairing_code": pairing_code},
    )
    assert paired.status_code == 200
    assert paired.json()["auth_token"].startswith("forge_dev_")

    async def _assert_counters_reset():
        from sqlalchemy import select
        async with isolated_db() as db:
            device = (await db.execute(select(Device).where(Device.id == uuid.UUID(device_id)))).scalar_one()
            assert device.pairing_failed_attempts == 0
            assert device.pairing_locked_until is None

    asyncio.run(_assert_counters_reset())



def test_device_websocket_negotiates_version_one_and_rejects_unsupported_version(isolated_db):
    alice = _create_user(isolated_db, "protocol@test.local", "protocol")
    token = create_access_token(subject=str(alice.id))
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(main_mod.app)

    registered = client.post(
        "/api/devices/register",
        json={"name": "Protocol Test", "device_type": "WINDOWS"},
        headers=headers,
    )
    assert registered.status_code == 201
    device_id = registered.json()["id"]
    pairing_code = registered.json()["pairing_code"]
    paired = client.post(
        "/api/devices/pair",
        json={"device_id": device_id, "pairing_code": pairing_code},
    )
    assert paired.status_code == 200
    auth_token = paired.json()["auth_token"]

    with client.websocket_connect("/ws/agent") as ws:
        ws.send_json({
            "type": "auth",
            "device_id": device_id,
            "auth_token": auth_token,
            "protocol_versions": [1],
        })
        response = ws.receive_json()
        assert response["type"] == "auth_success"
        assert response["protocol_version"] == 1
        assert connection_manager.device_protocol_versions[device_id] == 1

    with client.websocket_connect("/ws/agent") as ws:
        ws.send_json({
            "type": "auth",
            "device_id": device_id,
            "auth_token": auth_token,
            "protocol_versions": [999],
        })
        response = ws.receive_json()
        assert response["type"] == "auth_error"
        assert "supported protocol" in response["message"].lower()
        assert device_id not in connection_manager.device_connections


def test_v1_device_messages_require_matching_protocol_envelope(monkeypatch):
    from app.websocket.handlers import handle_device_message

    device_id = str(uuid.uuid4())
    touched = []

    async def _touch(actual_device_id):
        touched.append(actual_device_id)

    from app.websocket import transport_store
    async def _claim(_device_id, _data):
        return "new"
    async def _complete(_device_id, _message_id):
        return None
    ack_calls = []
    async def _ack_outbound(actual_device_id, message_id, status):
        ack_calls.append((actual_device_id, message_id, status))
        return True
    monkeypatch.setattr(transport_store, "acknowledge_outbound", _ack_outbound)
    sent_acks = []
    async def _send(_device_id, message):
        sent_acks.append(message)
    monkeypatch.setattr(transport_store, "claim_inbound", _claim)
    monkeypatch.setattr(transport_store, "complete_inbound", _complete)
    monkeypatch.setattr(connection_manager, "send_to_device", _send)
    monkeypatch.setattr(connection_manager, "touch_device", _touch)
    connection_manager.device_protocol_versions[device_id] = 1
    try:
        asyncio.run(handle_device_message({"type": "heartbeat"}, device_id))
        assert touched == []

        asyncio.run(handle_device_message({
            "type": "heartbeat",
            "protocol_version": 1,
            "message_id": "heartbeat-invalid-time",
            "device_id": device_id,
            "occurred_at": "not-a-timestamp",
        }, device_id))
        assert touched == []

        asyncio.run(handle_device_message({
            "type": "heartbeat",
            "protocol_version": 1,
            "message_id": "heartbeat-1",
            "device_id": device_id,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
        }, device_id))
        assert touched == [device_id]
        assert sent_acks[-1]["status"] == "processed"
        assert sent_acks[-1]["acknowledged_message_id"] == "heartbeat-1"

        asyncio.run(handle_device_message({
            "type": "message_ack",
            "protocol_version": 1,
            "message_id": "ack-frame-1",
            "device_id": device_id,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "acknowledged_message_id": "server-outbound-1",
            "status": "processed",
        }, device_id))
        assert ack_calls == [(device_id, "server-outbound-1", "processed")]
    finally:
        connection_manager.device_protocol_versions.pop(device_id, None)


def test_v1_server_to_device_messages_receive_protocol_envelope(monkeypatch):
    device_id = str(uuid.uuid4())

    class _FakeSocket:
        def __init__(self):
            self.messages = []

        async def send_json(self, message):
            self.messages.append(message)

    from app.websocket import transport_store
    async def _persist(_device_id, _payload, *, replay_safe):
        assert replay_safe is False
    async def _attempt(_device_id, _message_id):
        return None
    monkeypatch.setattr(transport_store, "persist_outbound", _persist)
    monkeypatch.setattr(transport_store, "record_outbound_attempt", _attempt)
    socket = _FakeSocket()
    connection_manager.device_connections[device_id] = socket
    connection_manager.device_protocol_versions[device_id] = 1
    try:
        asyncio.run(connection_manager.send_to_device(device_id, {"type": "probe"}))
        sent = socket.messages[0]
        assert sent["type"] == "probe"
        assert sent["protocol_version"] == 1
        assert sent["device_id"] == device_id
        assert sent["message_id"]
        assert sent["occurred_at"]
    finally:
        connection_manager.device_connections.pop(device_id, None)
        connection_manager.device_protocol_versions.pop(device_id, None)


def test_durable_transport_outbox_encrypts_replays_and_acknowledges(isolated_db):
    from sqlalchemy import select
    from app.models.device_transport import DeviceTransportMessage, TransportDirection, TransportStatus
    from app.websocket.transport_store import (
        acknowledge_outbound, persist_outbound, record_outbound_attempt, replayable_outbound,
    )

    user = _create_user(isolated_db, "transport-outbox@test.local", "transport-outbox")
    device = Device(
        id=uuid.uuid4(), user_id=user.id, name="Transport device",
        device_type=DeviceType.WINDOWS, status=DeviceStatus.ACTIVE,
    )

    async def _run():
        async with isolated_db() as db:
            db.add(device)
            await db.commit()

        payload = {
            "type": "execution_assignment",
            "protocol_version": 1,
            "message_id": "outbox-1",
            "device_id": str(device.id),
            "lease_token": "sensitive-lease-token",
        }
        await persist_outbound(str(device.id), payload, replay_safe=True)
        await record_outbound_attempt(str(device.id), "outbox-1")
        unsafe_payload = {
            "type": "tool_request", "protocol_version": 1,
            "message_id": "outbox-unsafe", "device_id": str(device.id),
            "tool_name": "execute_command",
        }
        await persist_outbound(str(device.id), unsafe_payload, replay_safe=False)
        await record_outbound_attempt(str(device.id), "outbox-unsafe")
        replayed = await replayable_outbound(str(device.id))
        assert replayed == [payload]

        async with isolated_db() as db:
            row = (await db.execute(select(DeviceTransportMessage).where(
                DeviceTransportMessage.message_id == "outbox-1",
                DeviceTransportMessage.direction == TransportDirection.OUTBOUND,
            ))).scalar_one()
            assert row.status == TransportStatus.PENDING
            assert "sensitive-lease-token" not in row.encrypted_payload

        assert await acknowledge_outbound(str(device.id), "outbox-1", "processed")
        assert await acknowledge_outbound(str(device.id), "outbox-unsafe", "uncertain")
        assert await replayable_outbound(str(device.id)) == []
        assert not await acknowledge_outbound(str(device.id), "outbox-1", "processed")

    asyncio.run(_run())


def test_durable_transport_inbox_deduplicates_and_detects_message_id_reuse(isolated_db):
    from sqlalchemy import select
    from app.models.device_transport import DeviceTransportMessage, TransportDirection, TransportStatus
    from app.websocket.transport_store import claim_inbound, complete_inbound

    user = _create_user(isolated_db, "transport-inbox@test.local", "transport-inbox")
    device = Device(
        id=uuid.uuid4(), user_id=user.id, name="Inbox device",
        device_type=DeviceType.WINDOWS, status=DeviceStatus.ACTIVE,
    )

    async def _run():
        async with isolated_db() as db:
            db.add(device)
            await db.commit()

        message = {
            "type": "heartbeat", "protocol_version": 1, "message_id": "inbox-1",
            "device_id": str(device.id), "occurred_at": datetime.now(timezone.utc).isoformat(),
        }
        assert await claim_inbound(str(device.id), message) == "new"
        assert await claim_inbound(str(device.id), message) == "uncertain"
        await complete_inbound(str(device.id), "inbox-1")
        assert await claim_inbound(str(device.id), message) == "processed"

        changed = dict(message, timestamp="different-payload")
        assert await claim_inbound(str(device.id), changed) == "conflict"

        async with isolated_db() as db:
            row = (await db.execute(select(DeviceTransportMessage).where(
                DeviceTransportMessage.message_id == "inbox-1",
                DeviceTransportMessage.direction == TransportDirection.INBOUND,
            ))).scalar_one()
            assert row.status == TransportStatus.ACKED
            assert row.encrypted_payload is None

    asyncio.run(_run())


def test_server_replays_only_store_selected_device_messages(monkeypatch):
    from app.websocket import transport_store

    device_id = str(uuid.uuid4())
    payload = {
        "type": "execution_assignment",
        "protocol_version": 1,
        "message_id": "replay-server-1",
        "device_id": device_id,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    }
    events = []

    class _FakeSocket:
        async def send_json(self, message):
            events.append(("send", message))

    async def _replay(_device_id):
        return [payload]

    async def _attempt(_device_id, message_id):
        events.append(("attempt", message_id))

    monkeypatch.setattr(transport_store, "replayable_outbound", _replay)
    monkeypatch.setattr(transport_store, "record_outbound_attempt", _attempt)
    socket = _FakeSocket()
    connection_manager.device_connections[device_id] = socket
    connection_manager.device_protocol_versions[device_id] = 1
    try:
        assert asyncio.run(connection_manager.replay_pending_device_messages(device_id)) == 1
        assert events == [
            ("attempt", "replay-server-1"),
            ("send", payload),
        ]
    finally:
        connection_manager.device_connections.pop(device_id, None)
        connection_manager.device_protocol_versions.pop(device_id, None)


def test_transport_reconciliation_lists_only_owned_unresolved_and_resolves_without_resend(isolated_db):
    from app.models.device_transport import DeviceTransportMessage, TransportDirection, TransportStatus

    owner = _create_user(isolated_db, "transport-review@test.local", "transport-review")
    other = _create_user(isolated_db, "transport-review-other@test.local", "transport-review-other")
    owned_device = Device(
        id=uuid.uuid4(), user_id=owner.id, name="Owner workstation",
        device_type=DeviceType.WINDOWS, status=DeviceStatus.ACTIVE,
    )
    other_device = Device(
        id=uuid.uuid4(), user_id=other.id, name="Other workstation",
        device_type=DeviceType.WINDOWS, status=DeviceStatus.ACTIVE,
    )

    async def _seed():
        async with isolated_db() as db:
            db.add_all([owned_device, other_device])
            await db.flush()
            db.add_all([
                DeviceTransportMessage(
                    device_id=owned_device.id, direction=TransportDirection.OUTBOUND,
                    message_id="uncertain-owned", message_type="tool_request",
                    payload_hash="a" * 64, encrypted_payload="encrypted-secret",
                    status=TransportStatus.UNCERTAIN, replay_safe=False, attempts=1,
                ),
                DeviceTransportMessage(
                    device_id=other_device.id, direction=TransportDirection.OUTBOUND,
                    message_id="uncertain-other", message_type="tool_request",
                    payload_hash="b" * 64, encrypted_payload="encrypted-secret",
                    status=TransportStatus.UNCERTAIN, replay_safe=False, attempts=1,
                ),
            ])
            await db.commit()

    asyncio.run(_seed())
    token = create_access_token(subject=str(owner.id))
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(main_mod.app)

    listed = client.get("/api/devices/transport/reconciliation", headers=headers)
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 1
    assert body["items"][0]["message_id"] == "uncertain-owned"
    assert body["items"][0]["device_name"] == "Owner workstation"
    assert "encrypted_payload" not in body["items"][0]
    assert "encrypted-secret" not in listed.text

    resolved = client.post(
        f"/api/devices/{owned_device.id}/transport/uncertain-owned/resolve",
        headers=headers,
        json={"action": "confirm_processed"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["resolution"] == "confirmed_processed"
    assert resolved.json()["resent"] is False
    duplicate_resolution = client.post(
        f"/api/devices/{owned_device.id}/transport/uncertain-owned/resolve",
        headers=headers,
        json={"action": "abandon"},
    )
    assert duplicate_resolution.status_code == 409

    empty = client.get("/api/devices/transport/reconciliation", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["total"] == 0

    async def _assert_persisted():
        async with isolated_db() as db:
            from sqlalchemy import select
            row = (await db.execute(select(DeviceTransportMessage).where(
                DeviceTransportMessage.message_id == "uncertain-owned"
            ))).scalar_one()
            assert row.status == TransportStatus.ACKED
            assert row.resolution == "confirmed_processed"
            assert row.resolved_at is not None

    asyncio.run(_assert_persisted())


def test_transport_reconciliation_abandon_is_audit_only_and_owner_scoped(isolated_db):
    from app.models.device_transport import DeviceTransportMessage, TransportDirection, TransportStatus

    owner = _create_user(isolated_db, "transport-abandon@test.local", "transport-abandon")
    stranger = _create_user(isolated_db, "transport-stranger@test.local", "transport-stranger")
    device = Device(
        id=uuid.uuid4(), user_id=owner.id, name="Abandon workstation",
        device_type=DeviceType.WINDOWS, status=DeviceStatus.ACTIVE,
    )

    async def _seed():
        async with isolated_db() as db:
            db.add(device)
            await db.flush()
            db.add(DeviceTransportMessage(
                device_id=device.id, direction=TransportDirection.OUTBOUND,
                message_id="uncertain-abandon", message_type="tool_request",
                payload_hash="c" * 64, encrypted_payload="encrypted-secret",
                status=TransportStatus.UNCERTAIN, replay_safe=False, attempts=1,
            ))
            await db.commit()

    asyncio.run(_seed())
    stranger_token = create_access_token(subject=str(stranger.id))
    client = TestClient(main_mod.app)
    path = f"/api/devices/{device.id}/transport/uncertain-abandon/resolve"
    denied = client.post(path, headers={"Authorization": f"Bearer {stranger_token}"}, json={"action": "abandon"})
    assert denied.status_code == 404

    owner_token = create_access_token(subject=str(owner.id))
    abandoned = client.post(path, headers={"Authorization": f"Bearer {owner_token}"}, json={"action": "abandon"})
    assert abandoned.status_code == 200
    assert abandoned.json()["resolution"] == "abandoned"
    assert abandoned.json()["resent"] is False
    duplicate_resolution = client.post(path, headers={"Authorization": f"Bearer {owner_token}"}, json={"action": "confirm_processed"})
    assert duplicate_resolution.status_code == 409

    async def _assert_persisted():
        async with isolated_db() as db:
            from sqlalchemy import select
            row = (await db.execute(select(DeviceTransportMessage).where(
                DeviceTransportMessage.message_id == "uncertain-abandon"
            ))).scalar_one()
            assert row.status == TransportStatus.UNCERTAIN
            assert row.resolution == "abandoned"
            assert row.resolved_at is not None

    asyncio.run(_assert_persisted())


def test_a_server_error_closes_the_socket_so_the_other_side_reconnects(isolated_db, monkeypatch):
    alice = _create_user(isolated_db, "broken@test.local", "broken")
    token = create_access_token(subject=str(alice.id))
    client = TestClient(main_mod.app)
    device = client.post("/api/devices/register", json={"name": "Broken", "device_type": "WINDOWS"},
                         headers={"Authorization": f"Bearer {token}"}).json()
    paired = client.post("/api/devices/pair",
                         json={"device_id": device["id"], "pairing_code": device["pairing_code"]}).json()

    async def database_is_locked(*args, **kwargs):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(main_mod, "handle_websocket_message", database_is_locked)
    for path, auth in (("/ws/user", {"token": token}),
                       ("/ws/agent", {"device_id": device["id"], "auth_token": paired["auth_token"]})):
        with client.websocket_connect(path) as ws:
            ws.send_json({"type": "auth", **auth})
            assert ws.receive_json()["type"] == "auth_success"
            ws.send_json({"type": "heartbeat"})
            assert ws.receive()["code"] == 1011
    assert not connection_manager.is_device_connected(device["id"])
