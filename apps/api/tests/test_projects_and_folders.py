"""Tests for scoped device folder creation and project settings/map/history persistence."""

from unittest.mock import AsyncMock, patch
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.main as main_mod
from app.core.database import Base, get_db
from app.websocket.manager import connection_manager


@pytest_asyncio.fixture
async def client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = _override_get_db
    try:
        transport = ASGITransport(app=main_mod.app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    finally:
        main_mod.app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


async def _auth_headers(client: AsyncClient, email: str, username: str) -> dict:
    reg = await client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "password": "TestPassword123!"},
    )
    assert reg.status_code in (201, 400)
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "TestPassword123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.asyncio
async def test_create_device_folder_requires_confirmation_and_rejects_traversal(client: AsyncClient):
    headers = await _auth_headers(client, "folders@example.com", "folders_user")
    dev = (await client.post("/api/devices/register", headers=headers, json={"name": "DevBox"})).json()
    dev_id = dev["id"]

    # Missing explicit confirmation -> 409
    res = await client.post(
        f"/api/devices/{dev_id}/folders",
        headers=headers,
        json={"parent_path": "D:\\code", "folder_name": "new-app", "confirmed": False},
    )
    assert res.status_code == 409

    # Traversal in folder name -> 422
    res2 = await client.post(
        f"/api/devices/{dev_id}/folders",
        headers=headers,
        json={"parent_path": "D:\\code", "folder_name": "../escape", "confirmed": True},
    )
    assert res2.status_code == 422


@pytest.mark.asyncio
async def test_project_settings_merge_preserves_fullstack_and_memory(client: AsyncClient, tmp_path):
    headers = await _auth_headers(client, "projmerge@example.com", "projmerge_user")
    dev = (await client.post("/api/devices/register", headers=headers, json={"name": "DevBox2"})).json()
    ws = (
        await client.post(
            "/api/workspaces/",
            headers=headers,
            json={"device_id": dev["id"], "name": "root", "root_path": str(tmp_path)},
        )
    ).json()

    proj = (
        await client.post(
            "/api/projects/",
            headers=headers,
            json={
                "workspace_id": ws["id"],
                "name": "FullStackApp",
                "root_path": str(tmp_path),
                "settings": {
                    "is_fullstack": True,
                    "fullstack": {
                        "frontend": {"relative_path": "frontend", "dev_command": "npm run dev"},
                        "backend": {"relative_path": "backend", "dev_command": "uvicorn app:app"},
                    },
                },
            },
        )
    ).json()
    proj_id = proj["id"]

    # Update instructions & memory — must preserve fullstack config
    updated = (
        await client.patch(
            f"/api/projects/{proj_id}",
            headers=headers,
            json={
                "settings": {
                    "instructions": "Keep API typed.",
                    "memory": {"api_contracts": "POST /api/items returns 201"},
                }
            },
        )
    ).json()
    assert updated["settings"]["is_fullstack"] is True
    assert updated["settings"]["fullstack"]["frontend"]["relative_path"] == "frontend"
    assert updated["settings"]["instructions"] == "Keep API typed."
    assert updated["settings"]["memory"]["api_contracts"] == "POST /api/items returns 201"

    # Reload from GET /api/projects/{id} to verify persistence
    reloaded = (await client.get(f"/api/projects/{proj_id}", headers=headers)).json()
    assert reloaded["settings"]["fullstack"]["backend"]["dev_command"] == "uvicorn app:app"
    assert reloaded["settings"]["memory"]["api_contracts"] == "POST /api/items returns 201"


@pytest.mark.asyncio
async def test_project_map_and_distinct_version_history(client: AsyncClient, tmp_path):
    headers = await _auth_headers(client, "projmap@example.com", "projmap_user")
    dev = (await client.post("/api/devices/register", headers=headers, json={"name": "MapBox"})).json()
    ws = (
        await client.post(
            "/api/workspaces/",
            headers=headers,
            json={"device_id": dev["id"], "name": "root", "root_path": str(tmp_path)},
        )
    ).json()
    proj = (
        await client.post(
            "/api/projects/",
            headers=headers,
            json={"workspace_id": ws["id"], "name": "MappedProj", "root_path": str(tmp_path)},
        )
    ).json()
    proj_id = proj["id"]

    # Offline agent marks indexing_state = offline
    offline_res = (await client.post(f"/api/projects/{proj_id}/map", headers=headers)).json()
    assert offline_res["settings"]["indexing_state"] == "offline"

    # Connected agent populates real repository map and distinct history
    async def fake_tool(device_id, tool_name, arguments, **kwargs):
        if tool_name == "inspect_project_architecture":
            return {
                "success": True,
                "root_path": str(tmp_path),
                "total_source_files": 5,
                "folders": ["frontend", "backend"],
                "entry_points": ["frontend/package.json", "backend/main.py"],
                "test_locations": ["backend/tests"],
                "languages": [{"language": "Python", "file_count": 3}, {"language": "TypeScript", "file_count": 2}],
                "frameworks": ["FastAPI", "Next.js"],
            }
        if tool_name == "index_workspace":
            return {"files": 5, "symbols": 12, "total_lines": 200, "languages": [], "symbol_kinds": []}
        if tool_name == "git_log":
            return {"success": True, "commits": [{"hash": "abc1234", "message": "Initial commit"}]}
        if tool_name == "git_list_checkpoints":
            return {"success": True, "checkpoints": [{"checkpoint_id": "ckpt-1", "hash": "def5678", "message": "Pre-edit"}]}
        return {"success": True}

    with patch.object(connection_manager, "is_device_connected", return_value=True), patch(
        "app.api.projects.execute_remote_tool", new=AsyncMock(side_effect=fake_tool)
    ):
        mapped = (await client.post(f"/api/projects/{proj_id}/map", headers=headers)).json()
        assert mapped["settings"]["indexing_state"] == "ready"
        assert mapped["settings"]["repository_map"]["folders"] == ["frontend", "backend"]
        assert "FastAPI" in mapped["detected_frameworks"]

        hist = (await client.get(f"/api/projects/{proj_id}/history", headers=headers)).json()
        assert hist["connected"] is True
        assert hist["is_git_repo"] is True
        assert len(hist["git_commits"]) == 1
        assert len(hist["forge_checkpoints"]) == 1
        assert hist["forge_checkpoints"][0]["checkpoint_id"] == "ckpt-1"
