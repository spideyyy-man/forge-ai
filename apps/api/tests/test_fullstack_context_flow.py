"""End-to-end tests proving Full Stack work_mode, path scoping, instructions,
shared memory, build-command guidance, traversal defense, and legacy settings
compatibility are actually consumed in the final agent task context."""

import os
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.conversations as conv_mod
import app.agents.run_store as run_store_mod
import app.main as main_mod
from app.core.database import Base, get_db
from app.models.project import Project


@pytest_asyncio.fixture
async def fullstack_env(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    monkeypatch.setattr(conv_mod, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(run_store_mod, "AsyncSessionLocal", session_factory)
    main_mod.app.dependency_overrides[get_db] = _override_get_db
    try:
        transport = ASGITransport(app=main_mod.app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, session_factory
    finally:
        main_mod.app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


async def _register_and_login(client: AsyncClient, email: str, username: str) -> dict:
    await client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "password": "TestPassword123!"},
    )
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "TestPassword123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.asyncio
async def test_fullstack_modes_scope_workspace_and_inject_canonical_context(fullstack_env, tmp_path):
    client, _ = fullstack_env
    fe_dir = tmp_path / "frontend"
    be_dir = tmp_path / "backend"
    fe_dir.mkdir()
    be_dir.mkdir()

    headers = await _register_and_login(client, "fsmodes@example.com", "fsmodes_user")
    dev = (await client.post("/api/devices/register", headers=headers, json={"name": "FSBox"})).json()
    ws = (
        await client.post(
            "/api/workspaces/",
            headers=headers,
            json={"device_id": dev["id"], "name": "fs-root", "root_path": str(tmp_path)},
        )
    ).json()

    proj = (
        await client.post(
            "/api/projects/",
            headers=headers,
            json={
                "workspace_id": ws["id"],
                "name": "CanonicalFS",
                "root_path": str(tmp_path),
                "settings": {
                    "is_fullstack": True,
                    "fullstack": {
                        "frontend": {
                            "relative_path": "frontend",
                            "install_command": "npm ci",
                            "dev_command": "npm run dev",
                            "build_command": "npm run build",
                            "test_command": "npm test",
                            "role_instructions": "Use accessible React components and strict TS.",
                        },
                        "backend": {
                            "relative_path": "backend",
                            "install_command": "pip install -r requirements.txt",
                            "dev_command": "uvicorn app.main:app",
                            "build_command": "",
                            "test_command": "pytest",
                            "role_instructions": "Validate all FastAPI inputs with Pydantic.",
                        },
                    },
                    "instructions": "Keep PRs minimal and well-tested.",
                    "memory": {
                        "architecture_decisions": "REST JSON API between Next.js and FastAPI.",
                        "api_contracts": "POST /api/widgets returns 201 with widget id.",
                        "data_models": "Widget(id, title, owner_id)",
                        "conventions": "Snake_case in Python, camelCase in TS.",
                        "constraints": "Never store plaintext secrets.",
                    },
                },
            },
        )
    ).json()
    proj_id = proj["id"]

    captured_states = []

    async def fake_ainvoke(initial_state):
        captured_states.append(initial_state)
        return {"messages": [], "final_text": "ok"}

    with patch.object(conv_mod.engineering_graph, "ainvoke", new=AsyncMock(side_effect=fake_ainvoke)):
        # 1. Frontend mode
        fe_conv = (
            await client.post(
                "/api/conversations/",
                headers=headers,
                json={"project_id": proj_id, "title": "FE task", "agent_type": "engineer", "work_mode": "frontend"},
            )
        ).json()
        assert fe_conv["work_mode"] == "frontend"
        r1 = await client.post(
            f"/api/conversations/{fe_conv['id']}/messages",
            headers=headers,
            json={"content": "Build the widget form", "role": "user", "work_mode": "frontend"},
        )
        assert r1.status_code == 201

        # 2. Backend mode
        be_conv = (
            await client.post(
                "/api/conversations/",
                headers=headers,
                json={"project_id": proj_id, "title": "BE task", "agent_type": "engineer", "work_mode": "backend"},
            )
        ).json()
        assert be_conv["work_mode"] == "backend"
        r2 = await client.post(
            f"/api/conversations/{be_conv['id']}/messages",
            headers=headers,
            json={"content": "Add POST /api/widgets", "role": "user", "work_mode": "backend"},
        )
        assert r2.status_code == 201

        # 3. Full Stack mode
        fs_conv = (
            await client.post(
                "/api/conversations/",
                headers=headers,
                json={"project_id": proj_id, "title": "FS task", "agent_type": "engineer", "work_mode": "fullstack"},
            )
        ).json()
        assert fs_conv["work_mode"] == "fullstack"
        r3 = await client.post(
            f"/api/conversations/{fs_conv['id']}/messages",
            headers=headers,
            json={"content": "Wire widget form to API", "role": "user", "work_mode": "fullstack"},
        )
        assert r3.status_code == 201

    assert len(captured_states) == 3
    fe_state, be_state, fs_state = captured_states

    # Verify Frontend mode scoping & context
    assert os.path.normcase(fe_state["workspace_path"]) == os.path.normcase(os.path.realpath(fe_dir))
    assert "Selected work mode: frontend" in fe_state["project_instructions"]
    assert "FRONTEND WORKSTREAM" in fe_state["project_instructions"]
    assert "BACKEND WORKSTREAM" not in fe_state["project_instructions"]
    assert "Use accessible React components and strict TS." in fe_state["project_instructions"]
    assert "Keep PRs minimal and well-tested." in fe_state["project_instructions"]
    assert "build=npm run build" in fe_state["project_instructions"]
    assert "require Forge approval before execution" in fe_state["project_instructions"]
    assert "POST /api/widgets returns 201" in fe_state["project_memory"]
    assert "Widget(id, title, owner_id)" in fe_state["project_memory"]

    # Verify Backend mode scoping & context
    assert os.path.normcase(be_state["workspace_path"]) == os.path.normcase(os.path.realpath(be_dir))
    assert "Selected work mode: backend" in be_state["project_instructions"]
    assert "BACKEND WORKSTREAM" in be_state["project_instructions"]
    assert "FRONTEND WORKSTREAM" not in be_state["project_instructions"]
    assert "Validate all FastAPI inputs with Pydantic." in be_state["project_instructions"]
    assert "test=pytest" in be_state["project_instructions"]
    assert "Keep PRs minimal and well-tested." in be_state["project_instructions"]
    assert "POST /api/widgets returns 201" in be_state["project_memory"]

    # Verify Full Stack mode keeps full project root and includes BOTH workstreams
    assert os.path.normcase(fs_state["workspace_path"]) == os.path.normcase(os.path.realpath(tmp_path))
    assert "Selected work mode: fullstack" in fs_state["project_instructions"]
    assert "FRONTEND WORKSTREAM" in fs_state["project_instructions"]
    assert "BACKEND WORKSTREAM" in fs_state["project_instructions"]
    assert "Use accessible React components and strict TS." in fs_state["project_instructions"]
    assert "Validate all FastAPI inputs with Pydantic." in fs_state["project_instructions"]
    assert "POST /api/widgets returns 201" in fs_state["project_memory"]


@pytest.mark.asyncio
async def test_workstream_path_traversal_is_blocked_to_project_root(fullstack_env, tmp_path):
    client, _ = fullstack_env
    headers = await _register_and_login(client, "fstrav@example.com", "fstrav_user")
    dev = (await client.post("/api/devices/register", headers=headers, json={"name": "TravBox"})).json()
    ws = (
        await client.post(
            "/api/workspaces/",
            headers=headers,
            json={"device_id": dev["id"], "name": "trav-root", "root_path": str(tmp_path)},
        )
    ).json()

    proj = (
        await client.post(
            "/api/projects/",
            headers=headers,
            json={
                "workspace_id": ws["id"],
                "name": "TravProj",
                "root_path": str(tmp_path),
                "settings": {
                    "is_fullstack": True,
                    "fullstack": {
                        "frontend": {"relative_path": "../../outside-secret"},
                        "backend": {"relative_path": "backend"},
                    },
                },
            },
        )
    ).json()

    captured = []

    async def fake_ainvoke(initial_state):
        captured.append(initial_state)
        return {"messages": [], "final_text": "ok"}

    with patch.object(conv_mod.engineering_graph, "ainvoke", new=AsyncMock(side_effect=fake_ainvoke)):
        conv = (
            await client.post(
                "/api/conversations/",
                headers=headers,
                json={"project_id": proj["id"], "title": "Trav", "work_mode": "frontend"},
            )
        ).json()
        await client.post(
            f"/api/conversations/{conv['id']}/messages",
            headers=headers,
            json={"content": "Inspect files", "role": "user", "work_mode": "frontend"},
        )

    assert len(captured) == 1
    assert os.path.normcase(captured[0]["workspace_path"]) == os.path.normcase(os.path.realpath(tmp_path))


@pytest.mark.asyncio
async def test_legacy_full_stack_settings_remain_compatible(fullstack_env, tmp_path):
    client, session_factory = fullstack_env
    api_dir = tmp_path / "api"
    api_dir.mkdir()

    headers = await _register_and_login(client, "fslegacy@example.com", "fslegacy_user")
    dev = (await client.post("/api/devices/register", headers=headers, json={"name": "LegBox"})).json()
    ws = (
        await client.post(
            "/api/workspaces/",
            headers=headers,
            json={"device_id": dev["id"], "name": "leg-root", "root_path": str(tmp_path)},
        )
    ).json()

    # Insert a pre-existing legacy project directly in DB (bypassing canonical normalization on write).
    me = (await client.get("/api/auth/me", headers=headers)).json()
    import uuid as _uuid

    legacy_proj = Project(
        workspace_id=_uuid.UUID(ws["id"]),
        user_id=_uuid.UUID(me["id"]),
        name="LegacyFS",
        root_path=str(tmp_path),
        settings={
            "full_stack": {
                "enabled": True,
                "default_role": "backend",
                "shared_memory": "Legacy shared contract: /v1/orders",
                "frontend": {"path": "web", "system_prompt": "Legacy FE prompt"},
                "backend": {"path": "api", "system_prompt": "Legacy BE prompt", "test_command": "pytest -q"},
            }
        },
    )
    async with session_factory() as db:
        db.add(legacy_proj)
        await db.commit()
        await db.refresh(legacy_proj)
        legacy_id = str(legacy_proj.id)

    captured = []

    async def fake_ainvoke(initial_state):
        captured.append(initial_state)
        return {"messages": [], "final_text": "ok"}

    with patch.object(conv_mod.engineering_graph, "ainvoke", new=AsyncMock(side_effect=fake_ainvoke)):
        conv = (
            await client.post(
                "/api/conversations/",
                headers=headers,
                json={"project_id": legacy_id, "title": "Legacy run"},
            )
        ).json()
        await client.post(
            f"/api/conversations/{conv['id']}/messages",
            headers=headers,
            json={"content": "Check orders endpoint", "role": "user"},
        )

    assert len(captured) == 1
    state = captured[0]
    assert os.path.normcase(state["workspace_path"]) == os.path.normcase(os.path.realpath(api_dir))
    assert "Selected work mode: backend" in state["project_instructions"]
    assert "Legacy BE prompt" in state["project_instructions"]
    assert "test=pytest -q" in state["project_instructions"]
    assert "Legacy shared contract: /v1/orders" in state["project_memory"]

    # Updating instructions via PATCH must preserve legacy backend config in canonical form.
    patched = (
        await client.patch(
            f"/api/projects/{legacy_id}",
            headers=headers,
            json={"settings": {"instructions": "New project note"}},
        )
    ).json()
    assert patched["settings"]["is_fullstack"] is True
    assert patched["settings"]["fullstack"]["backend"]["relative_path"] == "api"
    assert patched["settings"]["fullstack"]["backend"]["role_instructions"] == "Legacy BE prompt"
    assert patched["settings"]["instructions"] == "New project note"
    assert "Legacy shared contract: /v1/orders" in patched["settings"]["memory"]["architecture_decisions"]


@pytest.mark.asyncio
async def test_agent_receives_task_ranked_repository_evidence(fullstack_env, tmp_path):
    client, _ = fullstack_env
    payments = tmp_path / "src" / "payments"
    marketing = tmp_path / "src" / "marketing"
    payments.mkdir(parents=True)
    marketing.mkdir(parents=True)
    (payments / "refund_service.py").write_text(
        "def validate_refund(payment_id):\n"
        "    return payment_id is not None\n"
        "\ndef process_refund(payment_id):\n"
        "    if validate_refund(payment_id):\n"
        "        return issue_refund(payment_id)\n",
        encoding="utf-8",
    )
    (marketing / "analytics.py").write_text(
        "def build_marketing_dashboard():\n"
        "    return render_campaign_charts()\n",
        encoding="utf-8",
    )

    headers = await _register_and_login(client, "repo-retrieval@example.com", "repo_retrieval_user")
    device = (await client.post(
        "/api/devices/register", headers=headers, json={"name": "RetrievalBox"},
    )).json()
    workspace = (await client.post(
        "/api/workspaces/", headers=headers,
        json={"device_id": device["id"], "name": "retrieval-root", "root_path": str(tmp_path)},
    )).json()
    project = (await client.post(
        "/api/projects/", headers=headers,
        json={"workspace_id": workspace["id"], "name": "RepoRetrieval", "root_path": str(tmp_path)},
    )).json()

    captured = []

    async def fake_ainvoke(initial_state):
        captured.append(initial_state)
        return {"messages": [], "final_text": "ok"}

    with patch.object(conv_mod.engineering_graph, "ainvoke", new=AsyncMock(side_effect=fake_ainvoke)):
        conversation = (await client.post(
            "/api/conversations/", headers=headers,
            json={"title": "Task-aware retrieval", "project_id": project["id"]},
        )).json()
        response = await client.post(
            f"/api/conversations/{conversation['id']}/messages",
            headers=headers,
            json={"content": "Fix the payment refund validation flow", "role": "user"},
        )
        assert response.status_code == 201

    assert len(captured) == 1
    evidence = captured[0]["repo_context"]
    assert "src/payments/refund_service.py" in evidence
    assert "validate_refund" in evidence
    assert "src/marketing/analytics.py (relevance=" not in evidence
