"""Authenticated project skill settings API tests without expensive password hashing."""
import uuid
import io
import zipfile
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.main as main_mod
from app.core.database import Base, get_db
from app.core.deps import get_current_user
from app.models.device import Device, DeviceStatus, DeviceType
from app.models.project import Project
from app.models.user import User
from app.models.workspace import Workspace


@pytest_asyncio.fixture
async def skill_client(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    user = User(
        id=uuid.uuid4(),
        email="skill-owner@example.com",
        username="skill_owner",
        hashed_password="not-used-by-this-test",
        is_active=True,
        is_verified=True,
    )
    device = Device(
        id=uuid.uuid4(),
        user_id=user.id,
        name="Skill test device",
        device_type=DeviceType.WINDOWS,
        status=DeviceStatus.ACTIVE,
    )
    workspace = Workspace(
        id=uuid.uuid4(),
        device_id=device.id,
        user_id=user.id,
        name="test-workspace",
        root_path=str(tmp_path),
        is_active=True,
    )
    project = Project(
        id=uuid.uuid4(),
        workspace_id=workspace.id,
        user_id=user.id,
        name="SkillProject",
        root_path=str(tmp_path),
        settings={"instructions": "Preserve this project note."},
    )
    async with session_factory() as session:
        session.add_all([user, device, workspace, project])
        await session.commit()

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = _override_get_db
    main_mod.app.dependency_overrides[get_current_user] = lambda: user
    try:
        transport = ASGITransport(app=main_mod.app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac, project, user
    finally:
        main_mod.app.dependency_overrides.pop(get_db, None)
        main_mod.app.dependency_overrides.pop(get_current_user, None)
        await engine.dispose()


@pytest.mark.asyncio
async def test_project_skill_catalog_enablement_and_settings_preservation(skill_client, tmp_path):
    client, project, user = skill_client
    skill_dir = tmp_path / ".agents" / "skills" / "ux-heuristics"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: UX Heuristics\ndescription: 'Use for a usability audit.'\nlicense: MIT\n---\n\nAudit usability.\n",
        encoding="utf-8",
    )

    catalog = await client.get(f"/api/skills/?project_id={project.id}")
    assert catalog.status_code == 200
    matches = [item for item in catalog.json()["skills"] if item["skill_id"] == "ux-heuristics"]
    assert len(matches) == 1
    assert matches[0]["enabled"] is False

    enabled = await client.put(
        f"/api/skills/projects/{project.id}",
        json={"enabled_skill_ids": ["ux-heuristics"]},
    )
    assert enabled.status_code == 200
    assert enabled.json()["enabled_skill_ids"] == ["ux-heuristics"]

    # Read from the persisted project record through the authenticated API.
    result = await client.get(f"/api/projects/{project.id}")
    assert result.status_code == 200
    settings = result.json()["settings"]
    assert settings["instructions"] == "Preserve this project note."
    assert settings["skill_runtime"]["enabled_skill_ids"] == ["ux-heuristics"]

    patched = await client.patch(
        f"/api/projects/{project.id}",
        json={"settings": {"instructions": "Updated without losing skills."}},
    )
    assert patched.status_code == 200
    assert patched.json()["settings"]["skill_runtime"]["enabled_skill_ids"] == ["ux-heuristics"]

    refreshed = await client.get(f"/api/skills/?project_id={project.id}")
    matches = [item for item in refreshed.json()["skills"] if item["skill_id"] == "ux-heuristics"]
    assert matches[0]["enabled"] is True


@pytest.mark.asyncio
async def test_cannot_enable_unknown_or_another_users_project_skill(skill_client):
    client, project, _user = skill_client

    unknown = await client.put(
        f"/api/skills/projects/{project.id}",
        json={"enabled_skill_ids": ["not-installed"]},
    )
    assert unknown.status_code == 422

    other_user = User(
        id=uuid.uuid4(),
        email="other@example.com",
        username="other_user",
        hashed_password="not-used",
        is_active=True,
        is_verified=True,
    )
    main_mod.app.dependency_overrides[get_current_user] = lambda: other_user
    try:
        forbidden = await client.put(
            f"/api/skills/projects/{project.id}",
            json={"enabled_skill_ids": []},
        )
        assert forbidden.status_code == 404
    finally:
        # Restore the fixture's owner identity for teardown/other requests.
        main_mod.app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_global_preferences_and_hash_bound_trust_review(skill_client, tmp_path):
    client, project, user = skill_client
    skill_dir = tmp_path / ".agents" / "skills" / "ux-heuristics"
    skill_dir.mkdir(parents=True)
    entry = skill_dir / "SKILL.md"
    entry.write_text("---\nname: UX Heuristics\ndescription: 'Use for a usability audit.'\n---\n\nAudit usability.\n", encoding="utf-8")

    saved = await client.put("/api/skills/preferences", json={"enabled_skill_ids": ["ux-heuristics"]})
    assert saved.status_code == 200
    reviewed = await client.put(f"/api/skills/trust/ux-heuristics?project_id={project.id}", json={"decision": "reviewed"})
    assert reviewed.status_code == 200
    catalog = await client.get(f"/api/skills/?project_id={project.id}")
    skill = next(item for item in catalog.json()["skills"] if item["skill_id"] == "ux-heuristics")
    assert skill["globally_enabled"] is True
    assert skill["trust_status"] == "reviewed"

    entry.write_text(entry.read_text(encoding="utf-8") + "Updated content.\n", encoding="utf-8")
    changed = await client.get(f"/api/skills/?project_id={project.id}")
    skill = next(item for item in changed.json()["skills"] if item["skill_id"] == "ux-heuristics")
    assert skill["trust_status"] == "untrusted"


@pytest.mark.asyncio
async def test_skill_zip_import_rejects_scripts_and_supports_reviewed_update(skill_client, tmp_path, monkeypatch):
    client, _project, user = skill_client
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))

    def archive_with(*entries):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            for name, content in entries:
                archive.writestr(name, content)
        return stream.getvalue()

    unsafe = await client.post("/api/skills/imports", files={"file": ("unsafe.zip", archive_with(
        ("SKILL.md", "---\nname: Unsafe Tool\ndescription: 'Unsafe package.'\n---\nbody"),
        ("scripts/run.py", "print('no')"),
    ), "application/zip")})
    assert unsafe.status_code == 422

    first_bytes = archive_with(("SKILL.md", "---\nname: Community UX\ndescription: 'Use for a UX audit.'\n---\nFirst version."), ("references/audit.md", "Checklist v1"))
    first = await client.post("/api/skills/imports", files={"file": ("community.zip", first_bytes, "application/zip")})
    assert first.status_code == 200
    assert first.json()["review_required"] is True
    assert first.json()["trust_status"] == "untrusted"

    duplicate = await client.post("/api/skills/imports", files={"file": ("community.zip", first_bytes, "application/zip")})
    assert duplicate.status_code == 409

    updated_bytes = archive_with(("SKILL.md", "---\nname: Community UX\ndescription: 'Use for a UX audit.'\n---\nSecond version."))
    updated = await client.post("/api/skills/imports?replace_existing=true", files={"file": ("community.zip", updated_bytes, "application/zip")})
    assert updated.status_code == 200
    assert updated.json()["updated"] is True
    imported_entry = tmp_path / ".forge" / "skills" / str(user.id) / "community-ux" / "SKILL.md"
    assert "Second version" in imported_entry.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_rejected_skill_is_visible_and_cannot_be_reenabled_by_global_preference(skill_client, tmp_path):
    client, project, _user = skill_client
    skill_dir = tmp_path / ".agents" / "skills" / "ux-heuristics"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\nname: UX Heuristics\ndescription: 'Use for a usability audit.'\n---\n\nAudit usability.", encoding="utf-8")
    await client.put("/api/skills/preferences", json={"enabled_skill_ids": ["ux-heuristics"]})
    rejected = await client.put(f"/api/skills/trust/ux-heuristics?project_id={project.id}", json={"decision": "rejected"})
    assert rejected.status_code == 200
    catalog = await client.get(f"/api/skills/?project_id={project.id}")
    skill = next(item for item in catalog.json()["skills"] if item["skill_id"] == "ux-heuristics")
    assert skill["trust_status"] == "rejected"
    assert skill["globally_enabled"] is True


def test_skill_run_telemetry_keeps_ids_and_provenance_not_instruction_bodies():
    from app.agents.run_store import slim_event

    event = slim_event({
        "event_type": "skills_activated",
        "skill_ids": ["ux-heuristics", "refactoring-ui", "hooked-ux", "design-sprint", "ignored-fifth"],
        "sources": ["user", "forge", "claude", "gemini", "ignored"],
        "instructions": "NEVER persist the skill prompt body",
    })

    assert event["type"] == "skills_activated"
    assert event["skill_ids"] == ["ux-heuristics", "refactoring-ui", "hooked-ux", "design-sprint"]
    assert event["sources"] == ["user", "forge", "claude", "gemini"]
    assert "instructions" not in event
