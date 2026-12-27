"""Skill library stored in the database; only skills in use are written to disk for the runtime.

The site owner's skills are built in for every account. Everyone else's imports stay private to them.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import shutil
import uuid
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.imported_skill import ImportedSkill
from app.models.user import User
from app.skills.runtime import (
    _SKILL_ID_RE,
    MAX_REFERENCE_BYTES,
    MAX_SKILL_BYTES,
    MAX_SKILLS,
    _parse_frontmatter,
    discover_skills,
)

logger = logging.getLogger(__name__)
MAX_PACKAGE_BYTES = 2 * 1024 * 1024


def user_library(user_id) -> Path:
    return Path.home() / ".forge" / "skills" / str(user_id)


def package_problem(skill_id: str, files: dict[str, str]) -> str | None:
    """Why the runtime could not use this package, or None. Paths come from the browser, so they are untrusted."""
    if not _SKILL_ID_RE.fullmatch(skill_id):
        return "The folder name is not a valid skill ID"
    entry = files.get("SKILL.md")
    if entry is None:
        return "SKILL.md is missing"
    total = 0
    for name, text in files.items():
        parts = PurePosixPath(name).parts
        if name != "SKILL.md" and (
            not 2 <= len(parts) <= 4
            or name != "/".join(parts)
            or not name.lower().endswith(".md")
            or any(part.startswith(".") or part.endswith((".", " ")) or "\\" in part or ":" in part for part in parts)
        ):
            return "It contains an unsafe or unsupported file path"
        try:
            size = len(text.encode("utf-8"))
        except UnicodeEncodeError:
            return "It contains invalid text"
        if "\0" in text:
            return "It contains binary data"
        if size > (MAX_SKILL_BYTES if name == "SKILL.md" else MAX_REFERENCE_BYTES):
            return f"{name} is too long"
        total += size
    if total > MAX_PACKAGE_BYTES:
        return "The skill is larger than 2 MB"
    metadata = _parse_frontmatter(entry)
    if not metadata or len(metadata["name"]) > 100 or len(metadata["description"]) > 3000:
        return "SKILL.md needs a name and a description at the top"
    return None


def install_package(user_id, skill_id: str, files: dict[str, str]) -> None:
    """Swap the whole package into the user's folder, keeping the old one if writing fails."""
    root = user_library(user_id)
    root.mkdir(parents=True, exist_ok=True)
    destination = root / skill_id
    if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
        raise FileExistsError("Existing skill path is not a regular directory")
    staging = root / f".staging-{uuid.uuid4().hex}"
    backup = root / f".backup-{uuid.uuid4().hex}"
    try:
        for name, text in files.items():
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(text.encode("utf-8"))
        if destination.exists():
            destination.rename(backup)
        staging.rename(destination)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        if backup.exists() and not destination.exists():
            backup.rename(destination)
        raise
    shutil.rmtree(backup, ignore_errors=True)


async def save_packages(db: AsyncSession, user_id, packages: dict[str, dict[str, str]]) -> None:
    """Store valid packages. Raises ValueError when the library would be too big."""
    existing = {
        row.skill_id: row
        for row in (await db.execute(
            select(ImportedSkill).where(ImportedSkill.user_id == user_id, ImportedSkill.skill_id.in_(packages))
        )).scalars()
    }
    count = await db.scalar(select(func.count()).select_from(ImportedSkill).where(ImportedSkill.user_id == user_id))
    if (count or 0) + len(packages) - len(existing) > MAX_SKILLS:
        raise ValueError(f"A library can hold up to {MAX_SKILLS} skills")
    for skill_id, files in packages.items():
        metadata = _parse_frontmatter(files["SKILL.md"]) or {}
        row = existing.get(skill_id)
        if row is None:
            row = ImportedSkill(user_id=user_id, skill_id=skill_id)
            db.add(row)
        row.name = metadata["name"]
        row.description = metadata["description"]
        row.version = metadata.get("version")
        row.license = metadata.get("license")
        # The runtime hashes text read from disk, where line endings are normalised.
        row.sha256 = hashlib.sha256(_normalised(files["SKILL.md"]).encode("utf-8")).hexdigest()
        row.files = files
    await db.commit()


def _normalised(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


async def site_owner(db: AsyncSession) -> User | None:
    """The first account: on a closed server nobody else can sign up before it."""
    return await db.scalar(select(User).order_by(User.created_at, User.id).limit(1))


async def globally_enabled(db: AsyncSession, user_settings: Any) -> list[str]:
    """The account's own choice, or the site owner's until it makes one."""
    def preferences(value: Any) -> dict[str, Any]:
        found = value.get("skill_preferences") if isinstance(value, dict) else None
        return found if isinstance(found, dict) else {}

    chosen = preferences(user_settings).get("enabled_skill_ids")
    if isinstance(chosen, list):
        return chosen
    owner = await site_owner(db)
    inherited = preferences(owner.settings if owner else None)
    reviewed = inherited.get("reviewed") or {}
    return [
        skill_id for skill_id in inherited.get("enabled_skill_ids") or []
        if (reviewed.get(skill_id) or {}).get("decision") != "rejected"
    ]


async def skill_catalog(db: AsyncSession, project_root: str | None, user_id) -> list[dict[str, Any]]:
    """Everything this user can turn on: skills found on the server, the site owner's, and their own."""
    owner = await site_owner(db)
    owner_id = owner.id if owner else user_id
    columns = ("user_id", "skill_id", "name", "description", "version", "license", "sha256")
    rows = (await db.execute(
        select(*(getattr(ImportedSkill, column) for column in columns)).where(ImportedSkill.user_id.in_({owner_id, user_id}))
    )).mappings().all()
    catalog = {item["skill_id"]: item for item in await asyncio.to_thread(discover_skills, project_root, str(user_id))}
    stored = {}
    for row in sorted(rows, key=lambda row: row["user_id"] == user_id):  # their own copy wins
        item = dict(row)
        own = item.pop("user_id") == user_id
        stored[item["skill_id"]] = {**item, "source": "user_import" if own else "built_in", "trust_status": "untrusted"}
    for skill_id, item in stored.items():
        if catalog.get(skill_id, {}).get("source", "user_import") == "user_import":
            catalog[skill_id] = item
    return sorted(catalog.values(), key=lambda item: item["skill_id"])


async def write_enabled_skills(db: AsyncSession, user_id, skill_ids: list[str]) -> None:
    """Put the stored skills a run may use on disk, where the skill runtime reads them."""
    if not skill_ids:
        return
    user_id = uuid.UUID(str(user_id))
    owner = await site_owner(db)
    rows = (await db.execute(
        select(ImportedSkill.user_id, ImportedSkill.skill_id, ImportedSkill.files).where(
            ImportedSkill.user_id.in_({owner.id if owner else user_id, user_id}), ImportedSkill.skill_id.in_(skill_ids))
    )).all()
    chosen = {skill_id: files for _, skill_id, files in sorted(rows, key=lambda row: row.user_id == user_id)}
    await asyncio.to_thread(_write_changed, user_id, chosen)


def _write_changed(user_id, packages: dict[str, dict[str, str]]) -> None:
    for skill_id, files in packages.items():
        folder = user_library(user_id) / skill_id
        try:
            if all((folder / name).is_file() and (folder / name).read_bytes() == text.encode("utf-8") for name, text in files.items()):
                continue
            install_package(user_id, skill_id, files)
        except OSError:
            logger.exception("Could not write skill %s; the run continues without it", skill_id)
