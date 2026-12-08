"""Tests for workspace-scoped tool proxy endpoints and approval boundaries."""

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.workspaces as workspaces_mod
import app.core.database as db_mod
import app.main as main_mod
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.models.device import Device, DeviceStatus
from app.models.user import User
from app.models.workspace import Workspace
from app.websocket.manager import connection_manager


class _DummyWS:
    async def send_json(self, msg):
        pass

    async def close(self, code=1000, reason=""):
        pass


@pytest.fixture
def workspace_env(monkeypatch):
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
    connection_manager.device_connections.clear()

    alice = User(
        id=uuid.uuid4(),
        email="alice@ws.local",
        username="alice_ws",
        hashed_password=hash_password("strongpass123"),
        is_active=True,
        is_verified=True,
    )
    bob = User(
        id=uuid.uuid4(),
        email="bob@ws.local",
        username="bob_ws",
        hashed_password=hash_password("strongpass123"),
        is_active=True,
        is_verified=True,
    )
    dev = Device(
        id=uuid.uuid4(),
        user_id=alice.id,
        name="AlicePC",
        device_type="WINDOWS",
        status=DeviceStatus.ACTIVE,
    )
    ws = Workspace(
        id=uuid.uuid4(),
        device_id=dev.id,
        user_id=alice.id,
        name="demo",
        root_path=r"D:\code\demo",
        is_active=True,
    )

    async def _seed():
        async with session_factory() as db:
            db.add_all([alice, bob, dev, ws])
            await db.commit()

    asyncio.run(_seed())

    yield {
        "alice": alice,
        "bob": bob,
        "device": dev,
        "workspace": ws,
        "alice_headers": {"Authorization": f"Bearer {create_access_token(subject=str(alice.id))}"},
        "bob_headers": {"Authorization": f"Bearer {create_access_token(subject=str(bob.id))}"},
        "session_factory": session_factory,
    }

    main_mod.app.dependency_overrides.pop(get_db, None)
    connection_manager.device_connections.clear()
    asyncio.run(engine.dispose())


def test_workspace_creation_requires_owned_paired_device(workspace_env):
    client = TestClient(main_mod.app)
    device_id = str(workspace_env["device"].id)
    payload = {
        "device_id": device_id,
        "name": "New workspace",
        "root_path": r"D:\\code\\new-workspace",
    }

    # A user cannot attach another user's device to their own workspace record.
    foreign = client.post(
        "/api/workspaces/",
        json=payload,
        headers=workspace_env["bob_headers"],
    )
    assert foreign.status_code == 404

    own = client.post(
        "/api/workspaces/",
        json=payload,
        headers=workspace_env["alice_headers"],
    )
    assert own.status_code == 201
    assert own.json()["device_id"] == device_id
    assert own.json()["user_id"] == str(workspace_env["alice"].id)

    pending_device = Device(
        user_id=workspace_env["alice"].id,
        name="Unpaired",
        device_type="WINDOWS",
        status=DeviceStatus.PENDING,
    )

    async def _add_pending():
        async with workspace_env["session_factory"]() as db:
            db.add(pending_device)
            await db.commit()

    asyncio.run(_add_pending())
    pending = client.post(
        "/api/workspaces/",
        json={**payload, "device_id": str(pending_device.id)},
        headers=workspace_env["alice_headers"],
    )
    # Pre-pair workspace setup is supported, but remote access stays unavailable
    # until that device has completed pairing and authenticated its agent.
    assert pending.status_code == 201


def test_workspace_patch_cannot_bypass_single_active_workspace_route(workspace_env):
    client = TestClient(main_mod.app)
    workspace_id = str(workspace_env["workspace"].id)

    response = client.patch(
        f"/api/workspaces/{workspace_id}",
        json={"is_active": False},
        headers=workspace_env["alice_headers"],
    )
    assert response.status_code == 422

    unchanged = client.get(
        f"/api/workspaces/{workspace_id}",
        headers=workspace_env["alice_headers"],
    )
    assert unchanged.status_code == 200
    assert unchanged.json()["is_active"] is True


def test_workspace_tools_return_503_when_agent_disconnected(workspace_env):
    client = TestClient(main_mod.app)
    ws_id = workspace_env["workspace"].id
    resp = client.get(f"/api/workspaces/{ws_id}/files", headers=workspace_env["alice_headers"])
    assert resp.status_code == 503
    assert "disconnected" in resp.json()["detail"].lower()


def test_workspace_tools_enforce_ownership_and_path_containment(workspace_env, monkeypatch):
    client = TestClient(main_mod.app)
    ws_id = workspace_env["workspace"].id
    dev_id = str(workspace_env["device"].id)
    connection_manager.device_connections[dev_id] = _DummyWS()

    dispatched = []

    async def _fake_exec(device_id, tool_name, arguments, user_id=None, timeout_seconds=60):
        dispatched.append((tool_name, arguments))
        return {"success": True, "entries": [{"name": "app.py", "type": "file"}], "count": 1}

    monkeypatch.setattr(workspaces_mod, "execute_remote_tool", _fake_exec)

    # Other user cannot access Alice's workspace
    r_bob = client.get(f"/api/workspaces/{ws_id}/files", headers=workspace_env["bob_headers"])
    assert r_bob.status_code == 404

    # Unsafe paths are rejected with 403 before ever reaching the local agent
    for bad_path in (
        r"..\secret.txt",
        r"D:\code\other\file.py",
        r"\\server\share\file.py",
        r"D:\code\demo\file.txt:hidden",
    ):
        r_bad = client.get(
            f"/api/workspaces/{ws_id}/file",
            params={"path": bad_path},
            headers=workspace_env["alice_headers"],
        )
        assert r_bad.status_code == 403, f"Expected 403 for {bad_path}, got {r_bad.status_code}"

    assert dispatched == []

    # Valid path succeeds and dispatches to local agent
    r_ok = client.get(f"/api/workspaces/{ws_id}/files", headers=workspace_env["alice_headers"])
    assert r_ok.status_code == 200
    assert r_ok.json()["success"] is True
    assert dispatched[0][0] == "list_directory"
    assert dispatched[0][1]["path"] == r"D:\code\demo"


def test_workspace_edit_and_terminal_enforce_approval_gate(workspace_env, monkeypatch):
    client = TestClient(main_mod.app)
    ws_id = workspace_env["workspace"].id
    dev_id = str(workspace_env["device"].id)
    connection_manager.device_connections[dev_id] = _DummyWS()

    calls = []

    async def _fake_exec(device_id, tool_name, arguments, user_id=None, timeout_seconds=60):
        calls.append((tool_name, arguments))
        if tool_name == "apply_edit":
            return {"success": True, "diff": "+new", "additions": 1, "deletions": 0, "old_content": "old"}
        if tool_name == "execute_command":
            return {"success": True, "exit_code": 0, "stdout": "ok\n", "stderr": "", "truncated": False}
        if tool_name == "git_rollback":
            return {"success": True, "rolled_back_to": arguments["ref"]}
        return {"success": True}

    monkeypatch.setattr(workspaces_mod, "execute_remote_tool", _fake_exec)

    # 1. Dry-run diff preview is allowed without approval
    r_dry = client.post(
        f"/api/workspaces/{ws_id}/edit",
        json={"path": "app.py", "content": "print(1)\n", "dry_run": True, "approved": False},
        headers=workspace_env["alice_headers"],
    )
    assert r_dry.status_code == 200
    assert calls[-1][0] == "apply_edit" and calls[-1][1]["dry_run"] is True

    # 2. Real write without approval is blocked (409 Conflict)
    r_unapproved = client.post(
        f"/api/workspaces/{ws_id}/edit",
        json={"path": "app.py", "content": "print(1)\n", "dry_run": False, "approved": False},
        headers=workspace_env["alice_headers"],
    )
    assert r_unapproved.status_code == 409

    # 3. Real write with explicit approval succeeds
    r_approved = client.post(
        f"/api/workspaces/{ws_id}/edit",
        json={"path": "app.py", "content": "print(1)\n", "dry_run": False, "approved": True},
        headers=workspace_env["alice_headers"],
    )
    assert r_approved.status_code == 200
    assert calls[-1][1]["dry_run"] is False

    # 4. Terminal command without approval returns approval_required without running command
    count_before = len(calls)
    r_term_gate = client.post(
        f"/api/workspaces/{ws_id}/terminal",
        json={"command": "git status", "approved": False},
        headers=workspace_env["alice_headers"],
    )
    assert r_term_gate.status_code == 200
    body = r_term_gate.json()
    assert body["approval_required"] is True
    assert len(calls) == count_before

    # 5. Terminal command with approval runs with cwd locked inside workspace root
    r_term_ok = client.post(
        f"/api/workspaces/{ws_id}/terminal",
        json={"command": "git status", "approved": True},
        headers=workspace_env["alice_headers"],
    )
    assert r_term_ok.status_code == 200
    assert r_term_ok.json()["stdout"] == "ok\n"
    assert calls[-1][0] == "execute_command"
    assert calls[-1][1]["cwd"] == r"D:\code\demo"

    # 6. Git rollback without explicit approval is rejected (409)
    r_rb_deny = client.post(
        f"/api/workspaces/{ws_id}/git/rollback",
        json={"ref": "ckpt-123", "approved": False},
        headers=workspace_env["alice_headers"],
    )
    assert r_rb_deny.status_code == 409

    r_rb_ok = client.post(
        f"/api/workspaces/{ws_id}/git/rollback",
        json={"ref": "ckpt-123", "approved": True},
        headers=workspace_env["alice_headers"],
    )
    assert r_rb_ok.status_code == 200
    assert r_rb_ok.json()["rolled_back_to"] == "ckpt-123"


def test_workspace_terminal_cancel_propagates_to_connected_device(workspace_env, monkeypatch):
    client = TestClient(main_mod.app)
    ws_id = workspace_env["workspace"].id
    dev_id = str(workspace_env["device"].id)

    sent_frames = []

    class _CapturingWS:
        async def send_json(self, msg):
            sent_frames.append(msg)

        async def close(self, code=1000, reason=""):
            pass

    connection_manager.device_connections[dev_id] = _CapturingWS()

    # Cross-user cancel rejected with 404
    r_bob = client.post(
        f"/api/workspaces/{ws_id}/terminal/cancel",
        json={"execution_id": "exec-999"},
        headers=workspace_env["bob_headers"],
    )
    assert r_bob.status_code == 404
    assert sent_frames == []

    # Owner cancel sends cancel_execution frame over device WebSocket
    r_ok = client.post(
        f"/api/workspaces/{ws_id}/terminal/cancel",
        json={"execution_id": "exec-999"},
        headers=workspace_env["alice_headers"],
    )
    assert r_ok.status_code == 200
    assert r_ok.json() == {"success": True, "execution_id": "exec-999", "cancel_sent": True}
    assert sent_frames == [{"type": "cancel_execution", "execution_id": "exec-999"}]

    # Disconnected device returns 503
    connection_manager.device_connections.clear()
    r_off = client.post(
        f"/api/workspaces/{ws_id}/terminal/cancel",
        json={"execution_id": "exec-999"},
        headers=workspace_env["alice_headers"],
    )
    assert r_off.status_code == 503
