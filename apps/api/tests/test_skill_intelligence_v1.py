"""Integration and security tests for the versioned Global Skill Intelligence API (/v1/* & /api/v1/*)."""
from __future__ import annotations

import io
import uuid
import zipfile
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.main as main_mod
from app.api.skill_intelligence import get_skill_intelligence_service
from app.core.database import Base, get_db
from app.core.deps import get_current_user
from app.models.device import Device, DeviceStatus, DeviceType
from app.models.project import Project
from app.models.user import User
from app.models.workspace import Workspace
from skill_intelligence.service import SkillIntelligenceService


@pytest_asyncio.fixture
async def v1_client(tmp_path: Path):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    owner = User(
        id=uuid.uuid4(),
        email="owner@forge.local",
        username="owner",
        hashed_password="unused",
        is_active=True,
        is_verified=True,
    )
    other_user = User(
        id=uuid.uuid4(),
        email="other@forge.local",
        username="other",
        hashed_password="unused",
        is_active=True,
        is_verified=True,
    )
    device = Device(
        id=uuid.uuid4(),
        user_id=owner.id,
        name="Win Dev",
        device_type=DeviceType.WINDOWS,
        status=DeviceStatus.ACTIVE,
    )
    ws = Workspace(
        id=uuid.uuid4(),
        device_id=device.id,
        user_id=owner.id,
        name="ws",
        root_path=str(tmp_path),
        is_active=True,
    )
    owned_project = Project(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        user_id=owner.id,
        name="ForgeWeb",
        root_path=str(tmp_path),
        detected_languages=["typescript", "python"],
        detected_frameworks=["react", "nextjs", "fastapi"],
        settings={"project_map": {"dependencies": ["next", "pydantic"], "top_directories": ["apps/web", "apps/api"]}},
    )
    other_project = Project(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        user_id=other_user.id,
        name="OtherSecretProject",
        root_path=str(tmp_path),
        detected_languages=["rust"],
        detected_frameworks=[],
        settings={},
    )
    async with session_factory() as session:
        session.add_all([owner, other_user, device, ws, owned_project, other_project])
        await session.commit()

    agent_roots = {
        "claude": tmp_path / "agents" / "claude",
        "antigravity": tmp_path / "agents" / "antigravity",
        "gemini_cli": tmp_path / "agents" / "gemini_cli",
        "codex": tmp_path / "agents" / "codex",
        "forge": tmp_path / "intel_home" / "library",
    }
    for r in agent_roots.values():
        r.mkdir(parents=True, exist_ok=True)

    svc = SkillIntelligenceService(
        home=tmp_path / "intel_home",
        agent_root_overrides=agent_roots,
    )

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = _override_get_db
    main_mod.app.dependency_overrides[get_current_user] = lambda: owner
    main_mod.app.dependency_overrides[get_skill_intelligence_service] = lambda: svc
    try:
        transport = ASGITransport(app=main_mod.app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac, owned_project, other_project, agent_roots
    finally:
        main_mod.app.dependency_overrides.pop(get_db, None)
        main_mod.app.dependency_overrides.pop(get_current_user, None)
        main_mod.app.dependency_overrides.pop(get_skill_intelligence_service, None)
        await engine.dispose()


@pytest.mark.asyncio
async def test_unauthenticated_v1_requests_rejected(tmp_path: Path):
    transport = ASGITransport(app=main_mod.app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        assert (await ac.get("/v1/overview")).status_code == 401
        assert (await ac.get("/v1/skills")).status_code == 401
        assert (await ac.get("/api/v1/agents")).status_code == 401


@pytest.mark.asyncio
async def test_full_v1_lifecycle_zip_security_install_eval_updates_and_recommendations(v1_client, tmp_path: Path):
    client, owned_project, other_project, agent_roots = v1_client

    # 1. Overview & Agents
    ov = await client.get("/v1/overview")
    assert ov.status_code == 200
    assert ov.json()["agents_total"] == 5

    # Also verify /api/v1 alias works identically
    ag = await client.get("/api/v1/agents")
    assert ag.status_code == 200
    assert {a["agent_id"] for a in ag.json()["agents"]} == {
        "claude", "antigravity", "gemini_cli", "codex", "forge"
    }

    # 2. Import valid ZIP skill
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "react-next-guard/SKILL.md",
            (
                "---\nname: React Next Guard\n"
                "description: React Next.js waterfall render performance memo suspense aria ui\n"
                "version: 1.0.0\nlicense: MIT\n---\n"
                "# React Next Guard\nEliminate Next.js waterfall, use Server Components, Suspense, aria contrast keyboard focus.\n"
            ),
        )
    imp = await client.post(
        "/v1/skills/import/zip",
        files={"file": ("react-next-guard.zip", buf.getvalue(), "application/zip")},
    )
    assert imp.status_code == 200
    sha = imp.json()["version"]["sha256"]
    assert imp.json()["skill"]["skill_id"] == "react-next-guard"

    # Reject unsafe traversal ZIP
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../bad/SKILL.md", "# nope")
    bad_res = await client.post(
        "/v1/skills/import/zip",
        files={"file": ("bad.zip", bad.getvalue(), "application/zip")},
    )
    assert bad_res.status_code == 422

    # 3. Inspect & Security Scan & Hash-bound Trust Review
    insp = await client.get("/v1/skills/react-next-guard")
    assert insp.status_code == 200
    assert insp.json()["skill"]["trust_status"] == "unreviewed"

    scan = await client.post("/v1/security/scan", json={"skill_id": "react-next-guard"})
    assert scan.status_code == 200
    assert scan.json()["review"]["severity"] in {"clean", "info"}

    reports = await client.get("/v1/security/reports?skill_id=react-next-guard")
    assert reports.status_code == 200
    assert reports.json()["total"] >= 1

    # Hash mismatch rejected
    bad_rev = await client.post(
        "/v1/security/review",
        json={"skill_id": "react-next-guard", "version_sha256": "0" * 64, "decision": "reviewed"},
    )
    assert bad_rev.status_code == 422

    # Approve exact SHA
    rev = await client.post(
        "/v1/security/review",
        json={
            "skill_id": "react-next-guard",
            "version_sha256": sha,
            "decision": "reviewed",
            "notes": "Verified clean",
        },
    )
    assert rev.status_code == 200
    assert rev.json()["review"]["trust_status"] == "reviewed"

    # 4. Plan -> Apply -> Verify -> Rollback on Claude & Antigravity
    plan = await client.post(
        "/v1/installations/plan",
        json={"skill_id": "react-next-guard", "agent_ids": ["claude", "antigravity"]},
    )
    assert plan.status_code == 200
    assert all(p["action"] == "install" for p in plan.json()["plans"])

    # Create pre-existing unmanaged skill in codex and confirm API refuses to overwrite
    unmanaged = agent_roots["codex"] / "react-next-guard"
    unmanaged.mkdir(parents=True)
    (unmanaged / "SKILL.md").write_text("# Unmanaged user copy", encoding="utf-8")
    blocked = await client.post(
        "/v1/installations/apply",
        json={"skill_id": "react-next-guard", "agent_ids": ["codex"]},
    )
    assert blocked.status_code == 200
    assert blocked.json()["results"][0]["status"] == "blocked"
    assert blocked.json()["results"][0]["conflict"] == "unmanaged_exists"
    assert "Unmanaged user copy" in (unmanaged / "SKILL.md").read_text(encoding="utf-8")

    # Apply to claude + antigravity
    applied = await client.post(
        "/v1/installations/apply",
        json={"skill_id": "react-next-guard", "agent_ids": ["claude", "antigravity"]},
    )
    assert applied.status_code == 200
    assert all(r["status"] == "applied" for r in applied.json()["results"])
    claude_inst_id = applied.json()["results"][0]["installation"]["installation_id"]

    ver = await client.post("/v1/installations/verify")
    assert ver.status_code == 200
    assert all(r["verified"] is True for r in ver.json()["results"])

    # 5. Recommendations enriched by owned Project Map + cross-user ownership check
    rec_owned = await client.post(
        "/v1/recommendations",
        json={
            "project_id": str(owned_project.id),
            "task_text": "Eliminate Next.js waterfall re-renders",
            "target_agent": "forge",
        },
    )
    assert rec_owned.status_code == 200
    assert rec_owned.json()["recommendations"][0]["skill_id"] == "react-next-guard"
    assert rec_owned.json()["recommendations"][0]["outcome"] == "recommend"

    rec_other = await client.post(
        "/v1/recommendations",
        json={"project_id": str(other_project.id), "task_text": "Anything"},
    )
    assert rec_other.status_code == 404

    # 6. Evaluations (POST / GET list / GET detail)
    ev = await client.post(
        "/v1/evaluations",
        json={"skill_id": "react-next-guard", "fixture_name": "frontend_react"},
    )
    assert ev.status_code == 200
    ev_id = ev.json()["evaluation"]["evaluation_id"]
    assert ev.json()["evaluation"]["sample_size"] == 3

    ev_list = await client.get("/v1/evaluations")
    assert ev_list.status_code == 200
    assert ev_list.json()["total"] == 1

    ev_detail = await client.get(f"/v1/evaluations/{ev_id}")
    assert ev_detail.status_code == 200
    assert len(ev_detail.json()["evaluation"]["cases"]) == 6

    # 7. Updates check, Collections, Backup, Discovery Search, and Rollback
    uchk = await client.post("/v1/updates/check", json={})
    assert uchk.status_code == 200
    assert uchk.json()["checked"] == 1

    ulist = await client.get("/v1/updates")
    assert ulist.status_code == 200
    assert "ecosystem_health" in ulist.json()

    cols = await client.get("/v1/collections")
    assert cols.status_code == 200
    assert len(cols.json()["collections"]) >= 8

    bak = await client.post("/v1/backups", json={"label": "api-test"})
    assert bak.status_code == 200
    assert Path(bak.json()["backup_path"]).is_file()

    srch = await client.post(
        "/v1/discovery/search",
        json={"query": "react", "sources": ["local"]},
    )
    assert srch.status_code == 200
    assert srch.json()["total"] == 1

    rb = await client.post(
        "/v1/installations/rollback",
        json={"installation_id": claude_inst_id},
    )
    assert rb.status_code == 200
    assert rb.json()["ok"] is True
    assert not (agent_roots["claude"] / "react-next-guard").exists()


@pytest.mark.asyncio
async def test_v1_unified_divergence_and_legacy_cache_invalidation(
    v1_client,
    tmp_path: Path,
):
    from app.skills import runtime as legacy_skill_runtime

    client, _, _, agent_roots = v1_client
    extra_root = tmp_path / "canonical_shared"
    extra_root.mkdir(parents=True)

    # Create identical copies in claude & antigravity, divergent copy in extra_root
    for root, body in (
        (agent_roots["claude"], "v1 body"),
        (agent_roots["antigravity"], "v1 body"),
        (extra_root, "v2 divergent body"),
    ):
        d = root / "shared-ui-skill"
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(
            f"---\nname: shared-ui-skill\ndescription: Shared UI skill\n---\n# shared-ui-skill\n\n{body}\n",
            encoding="utf-8",
        )

    scan = await client.post(
        "/v1/discovery/scan",
        json={"extra_roots": [str(extra_root)], "materialize_vault": False, "run_security_scan": False},
    )
    assert scan.status_code == 200
    scan_data = scan.json()
    assert scan_data["duplicates"]["agent_divergent_count"] == 0
    assert scan_data["duplicates"]["cross_root_divergent_count"] == 1

    div = await client.get("/v1/divergence")
    assert div.status_code == 200
    div_data = div.json()
    assert div_data["logical_skills_count"] == 1
    assert div_data["immutable_versions_count"] == 2
    assert div_data["multi_version_skills_count"] == 1
    assert div_data["source_root_copies_count"] == 3
    assert div_data["agent_installations_count"] == 2
    assert div_data["agent_divergent_count"] == 0
    assert div_data["cross_root_divergent_count"] == 1

    insts = await client.get("/v1/installations")
    assert insts.status_code == 200
    assert insts.json()["duplicates"]["cross_root_divergent_count"] == 1

    fixtures = await client.get("/v1/evaluations/fixtures")
    assert fixtures.status_code == 200
    fixture_names = {f["fixture_name"] for f in fixtures.json()["fixtures"]}
    assert "live_python_safety" in fixture_names

    # Verify legacy runtime discovery cache is cleared on /v1/installations/apply
    pkg_dir = tmp_path / "cache-test-skill"
    pkg_dir.mkdir()
    (pkg_dir / "SKILL.md").write_text(
        "---\nname: cache-test-skill\ndescription: Cache invalidation skill\n---\n# cache-test-skill\n",
        encoding="utf-8",
    )
    imp = await client.post(
        "/v1/skills/import",
        json={"source_type": "local", "source_location": str(pkg_dir), "skill_id": "cache-test-skill"},
    )
    assert imp.status_code == 200
    sha = imp.json()["version"]["sha256"]
    await client.post(
        "/v1/security/review",
        json={"skill_id": "cache-test-skill", "version_sha256": sha, "decision": "reviewed"},
    )
    legacy_skill_runtime._DISCOVERY_CACHE[("sentinel",)] = (9999999999.0, {})
    assert len(legacy_skill_runtime._DISCOVERY_CACHE) >= 1
    app_res = await client.post(
        "/v1/installations/apply",
        json={"skill_id": "cache-test-skill", "agent_ids": ["forge"]},
    )
    assert app_res.status_code == 200
    assert len(legacy_skill_runtime._DISCOVERY_CACHE) == 0
