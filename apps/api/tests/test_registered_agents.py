"""Security and lifecycle tests for the agent runtime registry."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.main as main_mod
from app.core.database import Base, get_db


@pytest_asyncio.fixture
async def client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=main_mod.app), base_url="http://test") as ac:
            yield ac
    finally:
        main_mod.app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


async def auth_headers(client: AsyncClient, email: str, username: str) -> dict:
    reg = await client.post("/api/auth/register", json={
        "email": email, "username": username, "password": "TestPassword123!"
    })
    assert reg.status_code in (201, 400)
    login = await client.post("/api/auth/login", json={
        "email": email, "password": "TestPassword123!"
    })
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.asyncio
async def test_agent_registry_lifecycle_and_capability_contract(client: AsyncClient):
    headers = await auth_headers(client, "registry@example.com", "registry_user")
    payload = {
        "agent_key": "codex.desktop",
        "display_name": "Codex Desktop",
        "adapter_type": "codex",
        "adapter_version": "1.0.0",
        "capabilities": {
            "tools": ["read_file", "apply_patch"],
            "supports_streaming": True,
            "supports_cancellation": True,
            "supports_resume": False,
            "workspace_access": "read_write",
            "execution_modes": ["local_process"],
        },
        "runtime_info": {"platform": "windows", "runtime_version": "1.2.3"},
    }
    created = await client.post("/api/agents/", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    agent = created.json()
    assert agent["status"] == "REGISTERED"
    assert agent["capabilities"]["supports_cancellation"] is True

    duplicate = await client.post("/api/agents/", headers=headers, json=payload)
    assert duplicate.status_code == 409

    heartbeat = await client.post(
        f"/api/agents/{agent['id']}/heartbeat",
        headers=headers,
        json={"status": "BUSY"},
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json()["status"] == "BUSY"
    assert heartbeat.json()["last_seen_at"]

    disabled = await client.delete(f"/api/agents/{agent['id']}", headers=headers)
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "DISABLED"

    rejected_heartbeat = await client.post(
        f"/api/agents/{agent['id']}/heartbeat",
        headers=headers,
        json={"status": "AVAILABLE"},
    )
    assert rejected_heartbeat.status_code == 409

    enabled = await client.post(f"/api/agents/{agent['id']}/enable", headers=headers)
    assert enabled.status_code == 200
    assert enabled.json()["status"] == "REGISTERED"
    assert enabled.json()["disabled_at"] is None


@pytest.mark.asyncio
async def test_agent_registry_is_user_scoped_and_validates_capabilities(client: AsyncClient):
    owner = await auth_headers(client, "owner@example.com", "owner_user")
    other = await auth_headers(client, "other@example.com", "other_user")
    created = await client.post("/api/agents/", headers=owner, json={
        "agent_key": "custom.agent",
        "display_name": "Custom",
        "adapter_type": "custom",
        "adapter_version": "0.1",
        "capabilities": {"tools": ["", "read_file"]},
    })
    assert created.status_code == 422

    blank_name = await client.post("/api/agents/", headers=owner, json={
        "agent_key": "blank.name", "display_name": "   ",
        "adapter_type": "custom", "adapter_version": "0.1",
    })
    assert blank_name.status_code == 422

    blank_version = await client.post("/api/agents/", headers=owner, json={
        "agent_key": "blank.version", "display_name": "Custom",
        "adapter_type": "custom", "adapter_version": "   ",
    })
    assert blank_version.status_code == 422

    valid = await client.post("/api/agents/", headers=owner, json={
        "agent_key": "custom.agent",
        "display_name": "Custom",
        "adapter_type": "custom",
        "adapter_version": "0.1",
    })
    assert valid.status_code == 201
    agent_id = valid.json()["id"]

    hidden = await client.get(f"/api/agents/{agent_id}", headers=other)
    assert hidden.status_code == 404
    assert (await client.get("/api/agents/", headers=other)).json() == []
