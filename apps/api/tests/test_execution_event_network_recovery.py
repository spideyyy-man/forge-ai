"""Loopback HTTP/WebSocket recovery against the real FastAPI app and SQLite file DB."""

import asyncio
import json
import socket
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest
import uvicorn
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from websockets.sync.client import connect

import app.agents.run_store as run_store
import app.core.database as db_mod
import app.main as main_mod
import app.models  # noqa: F401 - register all metadata
from app.core.database import Base
from app.core.security import create_access_token, hash_password
from app.models.conversation import Conversation
from app.models.user import User
from app.websocket.manager import connection_manager


def _wait_until(predicate, *, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.025)
    raise AssertionError("Timed out waiting for loopback API/WebSocket state transition")


def test_real_websocket_disconnect_reconnect_replays_committed_execution_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Drop a real TCP WebSocket, append while offline, reconnect, and replay."""
    database_path = tmp_path / "execution-reconnect.sqlite3"
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{database_path.as_posix()}",
        poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def initialize_database() -> tuple[str, str, str]:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        user = User(
            id=uuid.uuid4(),
            email="loopback-replay@example.test",
            username="loopback_replay",
            hashed_password=hash_password("LoopbackTestPassword123!"),
            is_active=True,
            is_verified=True,
        )
        async with session_factory() as db:
            db.add(user)
            await db.flush()
            conversation = Conversation(user_id=user.id, title="Loopback replay test")
            db.add(conversation)
            await db.commit()
            return str(user.id), str(conversation.id), create_access_token(subject=str(user.id))

    monkeypatch.setattr(db_mod, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(run_store, "AsyncSessionLocal", session_factory)
    connection_manager.user_connections.clear()
    connection_manager.pending_approvals.clear()

    user_id, conversation_id, token = asyncio.run(initialize_database())
    execution_id = asyncio.run(run_store.start_run(conversation_id, user_id, "Recover after socket loss"))
    assert execution_id

    first_sequence = asyncio.run(run_store.append_event(
        conversation_id,
        {
            "event_type": "tool_call",
            "tool": "read_file",
            "tool_call_id": "loopback-call-1",
            "arguments": {"path": "src/first.py"},
        },
        message_id="loopback-event-1",
        execution_id=execution_id,
        strict=True,
    ))
    assert first_sequence == 1

    # Run the production ASGI routes on a real loopback TCP listener. The test
    # uses actual HTTP/WebSocket handshakes and a file-backed SQLAlchemy database.
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        host, port = reservation.getsockname()

    server = uvicorn.Server(uvicorn.Config(
        main_mod.app,
        host=host,
        port=port,
        log_level="error",
        lifespan="off",
        access_log=False,
    ))
    server_thread = threading.Thread(
        target=lambda: asyncio.run(server.serve()),
        name="forge-loopback-api",
        daemon=True,
    )
    server_thread.start()
    interrupted_socket = None

    try:
        _wait_until(lambda: server.started and server_thread.is_alive())
        http_base = f"http://{host}:{port}"
        ws_url = f"ws://{host}:{port}/ws/user/{user_id}"
        headers = {"Authorization": f"Bearer {token}"}

        with httpx.Client(base_url=http_base, timeout=5.0) as http:
            initial = http.get(
                f"/api/conversations/{conversation_id}/run/events",
                params={"after_sequence": 0, "limit": 10},
                headers=headers,
            )
            assert initial.status_code == 200, initial.text
            initial_page = initial.json()
            assert initial_page["execution_id"] == execution_id
            assert [event["sequence"] for event in initial_page["events"]] == [1]

            # Establish and authenticate a real RFC 6455 TCP WebSocket.
            interrupted_socket = connect(ws_url, open_timeout=5)
            interrupted_socket.send(json.dumps({"type": "auth", "token": token}))
            assert json.loads(interrupted_socket.recv(timeout=5))["type"] == "auth_success"
            assert user_id in connection_manager.user_connections

            # Abruptly close the underlying TCP socket without a WS close frame.
            interrupted_socket.close_socket()
            _wait_until(lambda: user_id not in connection_manager.user_connections)

            # The workflow continues committing to the durable database while
            # the browser is offline. Repeating the same message ID is idempotent.
            second_event = {
                "event_type": "tool_result",
                "tool": "read_file",
                "tool_call_id": "loopback-call-1",
                "ok": True,
            }
            second_sequence = asyncio.run(run_store.append_event(
                conversation_id,
                second_event,
                message_id="loopback-event-2",
                execution_id=execution_id,
                strict=True,
            ))
            duplicate_sequence = asyncio.run(run_store.append_event(
                conversation_id,
                second_event,
                message_id="loopback-event-2",
                execution_id=execution_id,
                strict=True,
            ))
            third_sequence = asyncio.run(run_store.append_event(
                conversation_id,
                {
                    "event_type": "tool_call",
                    "tool": "read_file",
                    "tool_call_id": "loopback-call-2",
                    "arguments": {"path": "src/second.py"},
                },
                message_id="loopback-event-3",
                execution_id=execution_id,
                strict=True,
            ))
            assert (second_sequence, duplicate_sequence, third_sequence) == (2, 2, 3)

            # Reconnect over a new TCP socket and recover from the last durable
            # cursor through the actual authenticated HTTP event-page endpoint.
            with connect(ws_url, open_timeout=5) as recovered_socket:
                recovered_socket.send(json.dumps({"type": "auth", "token": token}))
                assert json.loads(recovered_socket.recv(timeout=5))["type"] == "auth_success"
                assert user_id in connection_manager.user_connections

                replay = http.get(
                    f"/api/conversations/{conversation_id}/run/events",
                    params={
                        "after_sequence": 1,
                        "limit": 10,
                        "execution_id": execution_id,
                    },
                    headers=headers,
                )
                assert replay.status_code == 200, replay.text
                replay_page = replay.json()
                assert replay_page["execution_id"] == execution_id
                assert replay_page["last_sequence"] == 3
                assert [event["sequence"] for event in replay_page["events"]] == [2, 3]
                assert [event["message_id"] for event in replay_page["events"]] == [
                    "loopback-event-2",
                    "loopback-event-3",
                ]
                assert replay_page["events"][0]["ok"] is True
                assert replay_page["events"][1]["target"] == "src/second.py"
                assert replay_page["next_after_sequence"] == 3
                assert replay_page["has_more"] is False

        assert database_path.exists()
        assert database_path.stat().st_size > 0
    finally:
        if interrupted_socket is not None:
            interrupted_socket.close_socket()
        server.should_exit = True
        server_thread.join(timeout=5)
        connection_manager.user_connections.clear()
        asyncio.run(engine.dispose())
        assert not server_thread.is_alive(), "Loopback API server did not shut down cleanly"
