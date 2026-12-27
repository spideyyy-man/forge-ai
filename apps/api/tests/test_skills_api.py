"""Authenticated project skill settings API tests without expensive password hashing."""
import uuid
import io
import shutil
import zipfile
from contextlib import asynccontextmanager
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
from app.skills.library import write_enabled_skills
from app.skills.runtime import discover_skills, load_project_skills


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


@pytest_asyncio.fixture
async def db(skill_client):
    async with asynccontextmanager(main_mod.app.dependency_overrides[get_db])() as session:
        yield session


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
async def test_skill_zip_import_rejects_scripts_and_supports_reviewed_update(skill_client, db, tmp_path, monkeypatch):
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
    await write_enabled_skills(db, user.id, ["community-ux"])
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


@pytest.mark.asyncio
async def test_imported_folder_survives_a_wiped_disk(skill_client, db, tmp_path, monkeypatch):
    client, project, user = skill_client
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    entry = "---\nname: Quiz maker\ndescription: >-\n  Use when building\n  a quiz.\nlicense: MIT\n---\nAsk questions."
    good = {"SKILL.md": entry, "references/scoring.md": "One point each."}
    response = await client.post("/api/skills/library", json={"skills": [
        {"skill_id": "quiz-maker", "files": good},
        {"skill_id": "escape", "files": {"SKILL.md": entry, "../../evil.md": "x"}},
        {"skill_id": "absolute", "files": {"SKILL.md": entry, "/etc/evil.md": "x"}},
        {"skill_id": "script", "files": {"SKILL.md": entry, "scripts/run.py": "x"}},
        {"skill_id": "../up", "files": {"SKILL.md": entry}},
        {"skill_id": "no-header", "files": {"SKILL.md": "plain text"}},
        {"skill_id": "too-long", "files": {"SKILL.md": entry + "x" * 40_000}},
    ]})
    assert response.status_code == 200
    assert response.json()["imported"] == ["quiz-maker"]
    assert len(response.json()["skipped"]) == 6

    listed = {item["skill_id"]: item for item in (await client.get("/api/skills/")).json()["skills"]}
    assert listed["quiz-maker"]["description"] == "Use when building a quiz."
    assert listed["quiz-maker"]["globally_enabled"] is False
    enabled = await client.put(f"/api/skills/projects/{project.id}", json={"enabled_skill_ids": ["quiz-maker"]})
    assert enabled.status_code == 200

    # Nothing is on disk until a run needs it, and a run brings it back after a wipe.
    library = tmp_path / ".forge" / "skills" / str(user.id)
    assert not library.exists()
    for _ in range(2):
        await write_enabled_skills(db, user.id, ["quiz-maker"])
        assert (library / "quiz-maker" / "references" / "scoring.md").read_text(encoding="utf-8") == "One point each."
        loaded = load_project_skills({"skill_runtime": {"enabled_skill_ids": ["quiz-maker"]}}, "make a quiz", None, str(user.id))
        assert loaded["skill_ids"] == ["quiz-maker"]
        assert next(item["sha256"] for item in discover_skills(None, str(user.id)) if item["skill_id"] == "quiz-maker") == listed["quiz-maker"]["sha256"]
        shutil.rmtree(library)


@pytest.mark.asyncio
async def test_owner_skills_are_built_in_for_everyone_and_member_imports_stay_private(skill_client, db, tmp_path, monkeypatch):
    client, project, owner = skill_client
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))

    def upload(skill_id, body):
        text = f"---\nname: {skill_id}\ndescription: Use for a quiz.\n---\n{body}"
        return client.post("/api/skills/library", json={"skills": [{"skill_id": skill_id, "files": {"SKILL.md": text}}]})

    async def catalog():
        body = (await client.get("/api/skills/")).json()
        return body, {item["skill_id"]: item for item in body["skills"]}

    member = User(id=uuid.uuid4(), email="member@example.com", username="member", hashed_password="unused", settings={})
    db.add(member)
    await db.commit()

    assert (await upload("quiz-maker", "Owner text")).status_code == 200
    await client.put("/api/skills/preferences", json={"enabled_skill_ids": ["quiz-maker"]})
    await db.merge(owner)
    await db.commit()

    main_mod.app.dependency_overrides[get_current_user] = lambda: member
    body, skills = await catalog()
    assert body["is_site_owner"] is False
    assert skills["quiz-maker"]["source"] == "built_in"
    assert skills["quiz-maker"]["globally_enabled"] is True  # on by default, because the owner turned it on
    await write_enabled_skills(db, member.id, ["quiz-maker"])
    entry = tmp_path / ".forge" / "skills" / str(member.id) / "quiz-maker" / "SKILL.md"
    assert "Owner text" in entry.read_text(encoding="utf-8")

    # A member can use their own version without changing anyone else's.
    assert (await upload("quiz-maker", "Member text")).status_code == 200
    assert (await upload("member-only", "Mine")).status_code == 200
    _, skills = await catalog()
    assert skills["quiz-maker"]["source"] == "user_import"
    await write_enabled_skills(db, member.id, ["quiz-maker"])
    assert "Member text" in entry.read_text(encoding="utf-8")

    main_mod.app.dependency_overrides[get_current_user] = lambda: owner
    body, skills = await catalog()
    assert body["is_site_owner"] is True
    assert "member-only" not in skills
    await write_enabled_skills(db, owner.id, ["quiz-maker", "member-only"])
    folder = tmp_path / ".forge" / "skills" / str(owner.id)
    assert "Owner text" in (folder / "quiz-maker" / "SKILL.md").read_text(encoding="utf-8")
    assert not (folder / "member-only").exists()

    # Turning everything off is a choice too, so the owner's defaults do not come back.
    from app.skills.library import globally_enabled

    assert await globally_enabled(db, {"skill_preferences": {"enabled_skill_ids": []}}) == []
