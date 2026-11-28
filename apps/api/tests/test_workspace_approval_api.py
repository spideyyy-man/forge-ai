"""Authenticated device approval-control endpoint tests."""
import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.core.database as db_mod
import app.main as main_mod
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.models.device import Device, DeviceStatus
from app.models.user import User
from app.websocket.handlers import handle_device_message
from app.websocket.manager import connection_manager


@pytest.fixture
def approval_env(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def init_db():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init_db())
    monkeypatch.setattr(db_mod, "AsyncSessionLocal", session_factory)

    async def override_db():
        async with session_factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = override_db
    connection_manager.device_connections.clear()

    owner = User(
        id=uuid.uuid4(),
        email="owner@approval.test",
        username="owner_approval",
        hashed_password=hash_password("strongpass123"),
        is_active=True,
        is_verified=True,
    )
    other = User(
        id=uuid.uuid4(),
        email="other@approval.test",
        username="other_approval",
        hashed_password=hash_password("strongpass123"),
        is_active=True,
        is_verified=True,
    )
    device = Device(
        id=uuid.uuid4(),
        user_id=owner.id,
        name="OwnerPC",
        device_type="WINDOWS",
        status=DeviceStatus.ACTIVE,
    )

    async def seed():
        async with session_factory() as db:
            db.add_all([owner, other, device])
            await db.commit()

    asyncio.run(seed())
    yield {
        "owner": owner,
        "other": other,
        "device": device,
        "owner_headers": {"Authorization": f"Bearer {create_access_token(subject=str(owner.id))}"},
        "other_headers": {"Authorization": f"Bearer {create_access_token(subject=str(other.id))}"},
    }
    main_mod.app.dependency_overrides.pop(get_db, None)
    connection_manager.device_connections.clear()
    asyncio.run(engine.dispose())


def test_approval_endpoint_enforces_owner_confirmation_and_live_agent(approval_env):
    client = TestClient(main_mod.app)
    device_id = str(approval_env["device"].id)

    disconnected = client.get(
        f"/api/devices/{device_id}/workspace-approvals",
        headers=approval_env["owner_headers"],
    )
    assert disconnected.status_code == 503

    wrong_owner = client.post(
        f"/api/devices/{device_id}/workspace-approvals",
        json={"action": "approve", "path": r"C:\Users\owner\todo", "confirmed": True},
        headers=approval_env["other_headers"],
    )
    assert wrong_owner.status_code == 404

    unconfirmed = client.post(
        f"/api/devices/{device_id}/workspace-approvals",
        json={"action": "approve", "path": r"C:\Users\owner\todo", "confirmed": False},
        headers=approval_env["owner_headers"],
    )
    assert unconfirmed.status_code == 409


def test_approval_endpoint_correlates_list_inspect_approve_and_revoke(approval_env):
    client = TestClient(main_mod.app)
    device_id = str(approval_env["device"].id)
    project = r"C:\Users\owner\todo"
    frames = []

    class ApprovalSocket:
        async def send_json(self, frame):
            frames.append(frame)
            if frame.get("type") != "workspace_approval_request":
                return
            action = frame["action"]
            response = {
                "type": "workspace_approval_response",
                "correlation_id": frame["correlation_id"],
                "action": action,
                "success": True,
                "path": frame.get("path") or project,
                "already_approved": action == "inspect" and False,
                "changed": action in {"approve", "revoke"},
                "approved_workspaces": [project] if action in {"list", "approve"} else [],
            }
            await handle_device_message(response, device_id)

        async def close(self, code=1000, reason=""):
            pass

    connection_manager.device_connections[device_id] = ApprovalSocket()
    headers = approval_env["owner_headers"]

    listed = client.get(f"/api/devices/{device_id}/workspace-approvals", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["approved_workspaces"] == [project]

    inspected = client.post(
        f"/api/devices/{device_id}/workspace-approvals",
        json={"action": "inspect", "path": project},
        headers=headers,
    )
    assert inspected.status_code == 200
    assert inspected.json()["already_approved"] is False

    approved = client.post(
        f"/api/devices/{device_id}/workspace-approvals",
        json={"action": "approve", "path": project, "confirmed": True},
        headers=headers,
    )
    assert approved.status_code == 200
    assert approved.json()["approved_workspaces"] == [project]

    revoked = client.post(
        f"/api/devices/{device_id}/workspace-approvals",
        json={"action": "revoke", "path": project, "confirmed": True},
        headers=headers,
    )
    assert revoked.status_code == 200
    assert revoked.json()["approved_workspaces"] == []

    assert [item["action"] for item in frames if item.get("type") == "workspace_approval_request"] == [
        "list", "inspect", "approve", "revoke"
    ]
    assert not connection_manager.pending_requests
