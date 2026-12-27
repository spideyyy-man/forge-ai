"""Authenticated skill discovery and project-level activation."""
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from uuid import UUID
import hashlib
import io
import re
import zipfile
from pathlib import Path

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.project import Project
from app.models.user import User
from app.schemas.skill import SkillLibraryUpload, SkillSettingsUpdate
from app.skills.library import globally_enabled, package_problem, save_packages, site_owner, skill_catalog
from app.skills.runtime import enabled_skill_ids, _parse_frontmatter, _SKILL_ID_RE

router = APIRouter()


async def _get_owned_project(project_id: UUID, user: User, db: AsyncSession) -> Project:
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == user.id)
    )
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.get("/")
async def list_skills(
    project_id: UUID | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return skill metadata only; instruction bodies are loaded during relevant runs."""
    project = await _get_owned_project(project_id, current_user, db) if project_id else None
    settings = project.settings if project and isinstance(project.settings, dict) else {}
    enabled = set(enabled_skill_ids(settings))
    skills = await skill_catalog(db, project.root_path if project else None, current_user.id)
    user_settings = current_user.settings if isinstance(current_user.settings, dict) else {}
    preferences = user_settings.get("skill_preferences") if isinstance(user_settings.get("skill_preferences"), dict) else {}
    global_enabled = set(await globally_enabled(db, user_settings))
    owner = await site_owner(db)
    reviewed = preferences.get("reviewed", {}) if isinstance(preferences.get("reviewed"), dict) else {}
    decorated = []
    for skill in skills:
        review = reviewed.get(skill["skill_id"], {}) if isinstance(reviewed.get(skill["skill_id"]), dict) else {}
        is_currently_reviewed = review.get("decision") == "reviewed" and review.get("sha256") == skill["sha256"]
        decision = review.get("decision") if review.get("sha256") == skill["sha256"] else None
        decorated.append({**skill, "enabled": skill["skill_id"] in enabled, "globally_enabled": skill["skill_id"] in global_enabled, "trust_status": "rejected" if decision == "rejected" else "reviewed" if is_currently_reviewed else "untrusted", "review_decision": decision})
    return {
        "skills": decorated,
        "enabled_skill_ids": sorted(enabled),
        "global_enabled_skill_ids": sorted(global_enabled),
        "is_site_owner": owner is not None and owner.id == current_user.id,
        "activation": "explicitly_enabled_then_task_matched",
        "max_active_per_task": 4,
    }


@router.put("/projects/{project_id}")
async def update_project_skills(
    project_id: UUID,
    data: SkillSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Enable selected skills for one owned project; never executes skill scripts."""
    project = await _get_owned_project(project_id, current_user, db)
    catalog = await skill_catalog(db, project.root_path, current_user.id)
    available = {skill["skill_id"] for skill in catalog}
    unknown = sorted(set(data.enabled_skill_ids) - available)
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown skill IDs: {', '.join(unknown)}")

    settings = dict(project.settings or {})
    runtime = dict(settings.get("skill_runtime") or {})
    runtime["enabled_skill_ids"] = data.enabled_skill_ids
    runtime["activation_mode"] = "task_match"
    settings["skill_runtime"] = runtime
    project.settings = settings
    await db.commit()
    await db.refresh(project)
    return {
        "enabled_skill_ids": data.enabled_skill_ids,
        "activation_mode": "task_match",
    }


@router.get("/preferences")
async def get_skill_preferences(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    settings = current_user.settings if isinstance(current_user.settings, dict) else {}
    prefs = settings.get("skill_preferences") if isinstance(settings.get("skill_preferences"), dict) else {}
    return {"enabled_skill_ids": await globally_enabled(db, settings), "reviewed": prefs.get("reviewed", {})}


@router.put("/preferences")
async def update_skill_preferences(data: dict, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    enabled = data.get("enabled_skill_ids", [])
    if not isinstance(enabled, list) or len(enabled) > 100 or any(not isinstance(v, str) or not _SKILL_ID_RE.fullmatch(v) for v in enabled) or len(set(enabled)) != len(enabled):
        raise HTTPException(status_code=422, detail="enabled_skill_ids must contain up to 100 unique valid skill IDs")
    settings = dict(current_user.settings or {})
    prefs = dict(settings.get("skill_preferences") or {})
    prefs["enabled_skill_ids"] = enabled
    settings["skill_preferences"] = prefs
    current_user.settings = settings
    await db.commit()
    return {"enabled_skill_ids": enabled}


@router.put("/trust/{skill_id}")
async def review_skill(skill_id: str, data: dict, project_id: UUID | None = None, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if not _SKILL_ID_RE.fullmatch(skill_id):
        raise HTTPException(status_code=422, detail="Invalid skill ID")
    decision = data.get("decision")
    if decision not in {"reviewed", "unreviewed", "rejected"}:
        raise HTTPException(status_code=422, detail="decision must be reviewed, unreviewed, or rejected")
    project = await _get_owned_project(project_id, current_user, db) if project_id else None
    catalog = await skill_catalog(db, project.root_path if project else None, current_user.id)
    skill = next((item for item in catalog if item["skill_id"] == skill_id), None)
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    settings = dict(current_user.settings or {})
    prefs = dict(settings.get("skill_preferences") or {})
    reviewed = dict(prefs.get("reviewed") or {})
    reviewed[skill_id] = {"decision": decision, "sha256": skill["sha256"], "source": skill["source"]}
    prefs["reviewed"] = reviewed
    settings["skill_preferences"] = prefs
    current_user.settings = settings
    await db.commit()
    return {"skill_id": skill_id, "decision": decision, "sha256": skill["sha256"]}


@router.post("/library")
async def import_skill_folder(data: SkillLibraryUpload, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Add or update skills. The site owner's are offered to every account. Text only; nothing is executed or switched on."""
    packages: dict[str, dict[str, str]] = {}
    skipped = []
    for skill in data.skills:
        problem = package_problem(skill.skill_id, skill.files)
        if problem:
            skipped.append({"skill_id": skill.skill_id, "reason": problem})
        else:
            packages[skill.skill_id] = skill.files
    if packages:
        try:
            await save_packages(db, current_user.id, packages)
        except ValueError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
    return {"imported": sorted(packages), "skipped": skipped}


@router.post("/imports")
async def import_skill_archive(file: UploadFile = File(...), replace_existing: bool = False, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Install a reviewed ZIP package into the current user's private skill directory. Never execute package content."""
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=415, detail="Upload a .zip skill package")
    payload = await file.read(2 * 1024 * 1024 + 1)
    if len(payload) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Skill archive exceeds 2 MiB")
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile:
        raise HTTPException(status_code=422, detail="Invalid ZIP archive")
    files = {}
    total = 0
    if len(archive.infolist()) > 64:
        raise HTTPException(status_code=413, detail="Skill archive contains too many entries")
    for info in archive.infolist():
        if info.is_dir():
            continue
        path = Path(info.filename.replace("\\", "/"))
        if path.is_absolute() or ".." in path.parts or any(":" in part for part in path.parts) or len(path.parts) > 3 or not path.parts:
            raise HTTPException(status_code=422, detail="Archive contains an unsafe path")
        mode = (info.external_attr >> 16) & 0xFFFF
        if mode & 0o170000 == 0o120000:
            raise HTTPException(status_code=422, detail="Archive symlinks are not allowed")
        if path.suffix.lower() not in {".md", ".txt", ".json", ".yaml", ".yml"} or (path.parts[0].lower() not in {"skill.md", "references", "assets"}):
            raise HTTPException(status_code=422, detail="Only SKILL.md and Markdown/reference metadata files are accepted")
        if len(path.parts) == 1 and path.name.lower() != "skill.md":
            raise HTTPException(status_code=422, detail="Archive root may contain only SKILL.md")
        if len(path.parts) == 3 and path.parts[0].lower() != "references":
            raise HTTPException(status_code=422, detail="Nested package files are not allowed")
        total += info.file_size
        if total > 1024 * 1024 or info.file_size > 256 * 1024:
            raise HTTPException(status_code=413, detail="Uncompressed skill content exceeds limits")
        files["SKILL.md" if len(path.parts) == 1 else path.as_posix()] = archive.read(info)
    entry = files.get("SKILL.md")
    if entry is None:
        raise HTTPException(status_code=422, detail="Archive must contain SKILL.md at its root")
    try:
        texts = {name: content.decode("utf-8") for name, content in files.items()}
    except UnicodeDecodeError:
        raise HTTPException(status_code=422, detail="Skill files must be UTF-8 text")
    if any("\0" in text for text in texts.values()):
        raise HTTPException(status_code=422, detail="Skill files must be UTF-8 text")
    metadata = _parse_frontmatter(texts["SKILL.md"])
    if not metadata:
        raise HTTPException(status_code=422, detail="SKILL.md requires valid name and description frontmatter")
    skill_id = re.sub(r"[^a-z0-9._-]+", "-", metadata["name"].strip().lower()).strip("-.")[:80]
    if not _SKILL_ID_RE.fullmatch(skill_id):
        raise HTTPException(status_code=422, detail="Skill name cannot be converted to a valid skill ID")
    problem = package_problem(skill_id, {name: text for name, text in texts.items() if name == "SKILL.md"})
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    known = {item["skill_id"] for item in await skill_catalog(db, None, current_user.id) if item["source"] == "user_import"}
    if skill_id in known and not replace_existing:
        raise HTTPException(status_code=409, detail="Skill already exists. Re-upload with replace_existing=true to review and update it.")
    try:
        await save_packages(db, current_user.id, {skill_id: texts})
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    return {"skill_id": skill_id, "name": metadata["name"], "sha256": hashlib.sha256(entry).hexdigest(), "source": "user_import", "trust_status": "untrusted", "review_required": True, "updated": bool(replace_existing), "scripts_executed": False}
