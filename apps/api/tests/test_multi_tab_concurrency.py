"""Integration tests for Multi-Tab Agent Studio backend concurrency and isolation.

Proves that one signed-in user can run independent conversations concurrently with
isolated run state, WebSocket event routing, approval binding, cancellation scoping,
cross-user authorization enforcement, device reconnect safety, and Full Stack
work-mode isolation.
"""

import asyncio
import os
import uuid
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.agents.run_store as run_store_mod
import app.api.conversations as conv_mod
import app.main as main_mod
from app.core.database import Base, get_db
from app.models.execution import AgentExecution
from app.websocket.handlers import handle_user_message
from app.websocket.manager import ConnectionManager, connection_manager


class _DummyWebSocket:
    def __init__(self):
        self.sent = []
        self.closed = False

    async def accept(self):
        pass

    async def send_json(self, payload):
        self.sent.append(payload)

    async def close(self, code=1000, reason=""):
        self.closed = True


@pytest_asyncio.fixture
async def multi_tab_env(monkeypatch, tmp_path):
    # A file, not :memory:, which puts every session on one connection: one run closing
    # its session would roll back the other run's uncommitted rows.
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'multi_tab.db'}")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    monkeypatch.setattr(conv_mod, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(run_store_mod, "AsyncSessionLocal", session_factory)
    main_mod.app.dependency_overrides[get_db] = _override_get_db

    # Ensure clean in-memory connection_manager state before & after each test.
    connection_manager.active_runs.clear()
    connection_manager.cancel_events.clear()
    connection_manager.cancel_owners.clear()
    connection_manager.pending_approvals.clear()
    connection_manager.pending_requests.clear()
    connection_manager.user_connections.clear()
    connection_manager.device_connections.clear()

    try:
        transport = ASGITransport(app=main_mod.app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, session_factory
    finally:
        connection_manager.active_runs.clear()
        connection_manager.cancel_events.clear()
        connection_manager.cancel_owners.clear()
        connection_manager.pending_approvals.clear()
        connection_manager.pending_requests.clear()
        connection_manager.user_connections.clear()
        connection_manager.device_connections.clear()
        main_mod.app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


async def _register_and_login(client: AsyncClient, email: str, username: str) -> tuple[dict, str]:
    await client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "password": "TestPassword123!"},
    )
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "TestPassword123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = (await client.get("/api/auth/me", headers=headers)).json()
    return headers, me["id"]


@pytest.mark.asyncio
async def test_two_conversations_hold_independent_run_state_and_duplicate_same_conv_rejected(multi_tab_env):
    client, _ = multi_tab_env
    headers, user_id = await _register_and_login(client, "mt-runs@example.com", "mt_runs")

    c1 = (await client.post("/api/conversations/", headers=headers, json={"title": "Tab A"})).json()
    c2 = (await client.post("/api/conversations/", headers=headers, json={"title": "Tab B"})).json()

    await run_store_mod.start_run(c1["id"], user_id, "Task A")
    await run_store_mod.start_run(c2["id"], user_id, "Task B")
    await run_store_mod.append_event(c1["id"], {"event_type": "tool_call", "tool": "read_file", "arguments": {"path": "a.ts"}})
    await run_store_mod.finish_run(c2["id"], status="COMPLETED", final_text="Done B", modified_files=["b.py"])

    r1 = (await client.get(f"/api/conversations/{c1['id']}/run", headers=headers)).json()
    r2 = (await client.get(f"/api/conversations/{c2['id']}/run", headers=headers)).json()

    assert r1["status"] == "RUNNING"
    assert len(r1["events"]) == 1
    assert r1["events"][0]["target"] == "a.ts"
    assert r2["status"] == "COMPLETED"
    assert r2["modified_files"] == ["b.py"]

    # Mark c1 active: sending another user message to c1 returns 409, while c2 can still start!
    connection_manager.register_active_run(c1["id"], user_id)
    dup = await client.post(
        f"/api/conversations/{c1['id']}/messages",
        headers=headers,
        json={"content": "Overlapping prompt"},
    )
    assert dup.status_code == 409

    with patch.object(conv_mod, "run_agent_workflow", new=AsyncMock()) as mock_wf:
        ok = await client.post(
            f"/api/conversations/{c2['id']}/messages",
            headers=headers,
            json={"content": "Concurrent prompt on tab B"},
        )
        assert ok.status_code == 201
        mock_wf.assert_awaited_once()


@pytest.mark.asyncio
async def test_ws_events_and_approvals_stay_distinct_and_bound_by_conversation_and_user(multi_tab_env):
    client, _ = multi_tab_env
    headers_a, user_a = await _register_and_login(client, "mt-ws-a@example.com", "mt_ws_a")
    headers_b, user_b = await _register_and_login(client, "mt-ws-b@example.com", "mt_ws_b")

    c1 = (await client.post("/api/conversations/", headers=headers_a, json={"title": "Conv 1"})).json()
    c2 = (await client.post("/api/conversations/", headers=headers_a, json={"title": "Conv 2"})).json()

    ws_a = _DummyWebSocket()
    await connection_manager.connect_user(ws_a, user_a, already_accepted=True)

    # Start two concurrent approval requests on Conv 1 and Conv 2
    task1 = asyncio.create_task(
        connection_manager.request_user_approval(user_a, c1["id"], {"kind": "edit", "path": "fe.tsx"})
    )
    task2 = asyncio.create_task(
        connection_manager.request_user_approval(user_a, c2["id"], {"kind": "edit", "path": "be.py"})
    )
    await asyncio.sleep(0.05)

    assert len(ws_a.sent) == 2
    req1 = next(m for m in ws_a.sent if m["conversation_id"] == c1["id"])
    req2 = next(m for m in ws_a.sent if m["conversation_id"] == c2["id"])
    assert req1["approval_id"] != req2["approval_id"]

    # GET /run exposes each conversation's own pending_approval (never the other's)
    run1 = (await client.get(f"/api/conversations/{c1['id']}/run", headers=headers_a)).json()
    run2 = (await client.get(f"/api/conversations/{c2['id']}/run", headers=headers_a)).json()
    assert run1["pending_approval"]["approval_id"] == req1["approval_id"]
    assert run1["pending_approval"]["proposal"]["path"] == "fe.tsx"
    assert run2["pending_approval"]["approval_id"] == req2["approval_id"]
    assert run2["pending_approval"]["proposal"]["path"] == "be.py"

    # Cross-user approval decision is rejected
    await handle_user_message(
        {"type": "approval_decision", "approval_id": req1["approval_id"], "conversation_id": c1["id"], "approved": True},
        user_id=user_b,
    )
    assert not task1.done()

    # Cross-conversation approval decision (wrong conversation_id) is rejected
    await handle_user_message(
        {"type": "approval_decision", "approval_id": req1["approval_id"], "conversation_id": c2["id"], "approved": True},
        user_id=user_a,
    )
    assert not task1.done()
    assert not task2.done()

    # Approving Conv 1 resolves ONLY Conv 1; Conv 2 remains pending
    await handle_user_message(
        {"type": "approval_decision", "approval_id": req1["approval_id"], "conversation_id": c1["id"], "approved": True},
        user_id=user_a,
    )
    assert await task1 is True
    assert not task2.done()

    # Rejecting Conv 2 resolves Conv 2 with False
    await handle_user_message(
        {"type": "approval_decision", "approval_id": req2["approval_id"], "conversation_id": c2["id"], "approved": False},
        user_id=user_a,
    )
    assert await task2 is False

    # Cross-user HTTP access to Conv 1 and its run is rejected (404)
    assert (await client.get(f"/api/conversations/{c1['id']}", headers=headers_b)).status_code == 404
    assert (await client.get(f"/api/conversations/{c1['id']}/run", headers=headers_b)).status_code == 404
    assert (await client.post(f"/api/conversations/{c1['id']}/resume", headers=headers_b)).status_code == 404


@pytest.mark.asyncio
async def test_cancel_is_scoped_to_conversation_and_owner_and_unblocks_only_its_approval(multi_tab_env):
    _, _ = multi_tab_env
    user_a = "user-a"
    user_b = "user-b"
    conv_1 = "conv-cancel-1"
    conv_2 = "conv-cancel-2"

    ws_a = _DummyWebSocket()
    await connection_manager.connect_user(ws_a, user_a, already_accepted=True)

    connection_manager.get_cancel_event(conv_1, user_id=user_a)
    connection_manager.get_cancel_event(conv_2, user_id=user_a)

    apr1 = asyncio.create_task(connection_manager.request_user_approval(user_a, conv_1, {"kind": "edit", "path": "a.py"}))
    apr2 = asyncio.create_task(connection_manager.request_user_approval(user_a, conv_2, {"kind": "edit", "path": "b.py"}))
    await asyncio.sleep(0.05)

    # User B cannot cancel User A's conversation
    await handle_user_message({"type": "cancel", "conversation_id": conv_1}, user_id=user_b)
    assert connection_manager.is_cancelled(conv_1) is False
    assert not apr1.done()

    # User A cancels conv_1 -> cancels ONLY conv_1 and unblocks ONLY apr1 (False), leaving conv_2 & apr2 untouched
    await handle_user_message({"type": "cancel", "conversation_id": conv_1}, user_id=user_a)
    assert connection_manager.is_cancelled(conv_1) is True
    assert connection_manager.is_cancelled(conv_2) is False
    assert await apr1 is False
    assert not apr2.done()

    # Clean up apr2
    req2 = next(m for m in ws_a.sent if m["conversation_id"] == conv_2)
    connection_manager.resolve_approval(req2["approval_id"], True, user_id=user_a, conversation_id=conv_2)
    assert await apr2 is True


@pytest.mark.asyncio
async def test_device_disconnect_and_reconnect_does_not_misroute_or_duplicate():
    mgr = ConnectionManager()
    ws_old = _DummyWebSocket()
    ws_new = _DummyWebSocket()
    device_id = "dev-reconnect-1"

    with patch.object(mgr, "_persist_device_presence", new=AsyncMock()):
        await mgr.connect_device(ws_old, device_id)
        loop = asyncio.get_running_loop()
        fut_a = loop.create_future()
        fut_other_dev = loop.create_future()
        mgr.pending_requests["corr-a"] = {"future": fut_a, "device_id": device_id}
        mgr.pending_requests["corr-b"] = {"future": fut_other_dev, "device_id": "dev-other"}

        # Reconnect supersedes old socket cleanly; old socket disconnect must NOT drop new socket
        await mgr.connect_device(ws_new, device_id)
        assert ws_old.closed is True
        assert mgr.device_connections[device_id] is ws_new

        mgr.disconnect_device(device_id, websocket=ws_old)
        assert mgr.is_device_connected(device_id) is True
        assert not fut_other_dev.done()

        # Real disconnect of active socket fails ONLY this device's pending futures
        mgr.disconnect_device(device_id, websocket=ws_new)
        assert mgr.is_device_connected(device_id) is False
        assert fut_a.done()
        with pytest.raises(ConnectionError):
            fut_a.result()
        assert not fut_other_dev.done()


@pytest.mark.asyncio
async def test_concurrent_fullstack_tabs_preserve_separate_workstream_contexts(multi_tab_env, tmp_path):
    client, session_factory = multi_tab_env
    fe_dir = tmp_path / "frontend"
    be_dir = tmp_path / "backend"
    fe_dir.mkdir()
    be_dir.mkdir()

    headers, user_id = await _register_and_login(client, "mt-fs@example.com", "mt_fs")
    dev = (await client.post("/api/devices/register", headers=headers, json={"name": "FSDev"})).json()
    ws = (
        await client.post(
            "/api/workspaces/",
            headers=headers,
            json={"device_id": dev["id"], "name": "fs-ws", "root_path": str(tmp_path)},
        )
    ).json()
    proj = (
        await client.post(
            "/api/projects/",
            headers=headers,
            json={
                "workspace_id": ws["id"],
                "name": "DualTabFS",
                "root_path": str(tmp_path),
                "settings": {
                    "is_fullstack": True,
                    "instructions": "Keep changes minimal.",
                    "memory": {"api_contracts": "GET /api/ping -> pong"},
                    "fullstack": {
                        "frontend": {"relative_path": "frontend", "role_instructions": "FE_ONLY_RULE"},
                        "backend": {"relative_path": "backend", "role_instructions": "BE_ONLY_RULE"},
                    },
                },
            },
        )
    ).json()

    c_fe = (
        await client.post(
            "/api/conversations/",
            headers=headers,
            json={"project_id": proj["id"], "title": "FE Tab", "agent_type": "engineer", "work_mode": "frontend"},
        )
    ).json()
    c_be = (
        await client.post(
            "/api/conversations/",
            headers=headers,
            json={"project_id": proj["id"], "title": "BE Tab", "agent_type": "engineer", "work_mode": "backend"},
        )
    ).json()

    captured = {}

    async def fake_ainvoke(state):
        captured[state["task_id"]] = {
            "workspace_path": state["workspace_path"],
            "project_instructions": state["project_instructions"],
            "project_memory": state["project_memory"],
        }
        await asyncio.sleep(0.02)
        return {"status": "COMPLETED", "messages": [{"role": "assistant", "content": "ok"}]}

    # Resume pre-creates the execution before HTTP 202. The worker must reuse it.
    prestarted_execution_id = await run_store_mod.start_run(c_fe["id"], user_id, "Edit UI")
    assert prestarted_execution_id is not None
    with patch.object(conv_mod.engineering_graph, "ainvoke", side_effect=fake_ainvoke):
        await asyncio.gather(
            conv_mod.run_agent_workflow(
                c_fe["id"], user_id, "Edit UI", project_id=proj["id"],
                work_mode="frontend", prestarted_execution_id=prestarted_execution_id,
            ),
            conv_mod.run_agent_workflow(c_be["id"], user_id, "Edit API", project_id=proj["id"], work_mode="backend"),
        )

    async with session_factory() as db:
        fe_executions = (await db.execute(
            select(AgentExecution).where(AgentExecution.conversation_id == uuid.UUID(c_fe["id"]))
        )).scalars().all()
        be_executions = (await db.execute(
            select(AgentExecution).where(AgentExecution.conversation_id == uuid.UUID(c_be["id"]))
        )).scalars().all()
    assert len(fe_executions) == 1  # no duplicate generation for a prestarted resume
    assert len(be_executions) == 1

    assert os.path.normpath(captured[c_fe["id"]]["workspace_path"]) == os.path.normpath(str(fe_dir))
    assert "FE_ONLY_RULE" in captured[c_fe["id"]]["project_instructions"]
    assert "BE_ONLY_RULE" not in captured[c_fe["id"]]["project_instructions"]
    assert "GET /api/ping -> pong" in captured[c_fe["id"]]["project_memory"]

    assert os.path.normpath(captured[c_be["id"]]["workspace_path"]) == os.path.normpath(str(be_dir))
    assert "BE_ONLY_RULE" in captured[c_be["id"]]["project_instructions"]
    assert "FE_ONLY_RULE" not in captured[c_be["id"]]["project_instructions"]
    assert "GET /api/ping -> pong" in captured[c_be["id"]]["project_memory"]


@pytest.mark.asyncio
async def test_send_to_missing_device_fails_immediately():
    manager = ConnectionManager()
    with pytest.raises(ConnectionError, match="not connected"):
        await manager.send_to_device("missing-device", {"type": "ping"})


@pytest.mark.asyncio
async def test_send_to_device_reports_transport_failure_and_disconnects():
    class BrokenSocket:
        async def send_json(self, payload):
            raise RuntimeError("socket closed")

    manager = ConnectionManager()
    manager.device_connections["device-1"] = BrokenSocket()

    with pytest.raises(ConnectionError, match="Failed to send"):
        await manager.send_to_device("device-1", {"type": "ping"})

    assert not manager.is_device_connected("device-1")
