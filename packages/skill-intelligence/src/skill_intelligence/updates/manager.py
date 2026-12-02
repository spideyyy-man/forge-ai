"""Update monitoring, drift/stale analysis, collection bundles, and registry backup/restore."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from skill_intelligence.core.config import SkillIntelConfig
from skill_intelligence.core.hashing import (
    MANAGED_MARKER_FILE,
    compute_file_sha256,
    compute_package_digest,
    is_path_within,
    is_symlink_or_junction,
    parse_skill_frontmatter,
)
from skill_intelligence.core.models import (
    CollectionRecord,
    UpdateCheckRecord,
    utc_now_iso,
)
from skill_intelligence.registry.repository import SkillRepository


def _file_hash_map(folder: Path) -> Dict[str, str]:
    if not folder.is_dir():
        return {}
    resolved = folder.resolve()
    out: Dict[str, str] = {}
    for root, dirs, files in os.walk(resolved, followlinks=False):
        dirs[:] = [d for d in sorted(dirs) if d not in {"__pycache__", ".git"}]
        for fname in sorted(files):
            if fname == MANAGED_MARKER_FILE:
                continue
            fpath = Path(root) / fname
            if is_symlink_or_junction(fpath):
                continue
            rel = str(fpath.relative_to(resolved)).replace("\\", "/")
            digest = compute_file_sha256(fpath)
            if digest:
                out[rel] = digest
    return out


def compute_directory_diff(old_dir: Optional[Path], new_dir: Optional[Path]) -> List[str]:
    old_map = _file_hash_map(old_dir) if old_dir and old_dir.is_dir() else {}
    new_map = _file_hash_map(new_dir) if new_dir and new_dir.is_dir() else {}
    changed: List[str] = []
    for rel in sorted(set(old_map.keys()) | set(new_map.keys())):
        if rel not in old_map:
            changed.append(f"+ {rel}")
        elif rel not in new_map:
            changed.append(f"- {rel}")
        elif old_map[rel] != new_map[rel]:
            changed.append(f"~ {rel}")
    return changed


class UpdateAndEcosystemManager:
    """Monitors upstream/canonical updates, stale skills, collections, and backup/restore."""

    def __init__(self, config: SkillIntelConfig, repo: SkillRepository):
        self.config = config
        self.repo = repo

    def check_updates(
        self,
        *,
        skill_ids: Optional[Sequence[str]] = None,
        actor: str = "system",
    ) -> List[UpdateCheckRecord]:
        """Compare active installations & sources against latest canonical versions without auto-applying."""
        skills = (
            [s for sid in skill_ids if (s := self.repo.get_skill(sid)) is not None]
            if skill_ids
            else self.repo.list_skills(limit=1000)
        )
        checks: List[UpdateCheckRecord] = []

        for skill in skills:
            latest_ver = self.repo.get_latest_version(skill.skill_id)
            installs = self.repo.list_installations(skill_id=skill.skill_id)

            # Determine reference installed copy (prefer managed/adopted, fallback to any installed copy)
            ref_inst = None
            for inst in installs:
                if inst.ownership in {"managed", "adopted"}:
                    ref_inst = inst
                    break
            if ref_inst is None and installs:
                ref_inst = installs[0]

            installed_sha = ref_inst.installed_sha256 if ref_inst else None
            installed_ver = ref_inst.installed_version if ref_inst else None
            latest_sha = latest_ver.sha256 if latest_ver else skill.latest_sha256
            latest_ver_str = latest_ver.declared_version if latest_ver else skill.latest_version

            # Check whether a local source directory has changed since last indexed
            source_dir = Path(skill.source_location) / skill.skill_id if skill.source_type == "local" and skill.source_location else None
            if source_dir and source_dir.is_dir() and (source_dir / "SKILL.md").is_file():
                live_sha, _, _, _ = compute_package_digest(source_dir)
                if live_sha and live_sha != latest_sha:
                    latest_sha = live_sha

            update_available = bool(installed_sha and latest_sha and installed_sha != latest_sha)

            old_dir = Path(ref_inst.destination_path) if ref_inst and Path(ref_inst.destination_path).is_dir() else None
            new_dir: Optional[Path] = None
            if latest_ver and latest_ver.storage_path and Path(latest_ver.storage_path).is_dir():
                new_dir = Path(latest_ver.storage_path)
            elif source_dir and source_dir.is_dir():
                new_dir = source_dir

            changed_files = compute_directory_diff(old_dir, new_dir) if update_available else []

            compat_changed = False
            if update_available and old_dir and new_dir:
                old_md = old_dir / "SKILL.md"
                new_md = new_dir / "SKILL.md"
                if old_md.is_file() and new_md.is_file():
                    old_fm = parse_skill_frontmatter(old_md.read_text(encoding="utf-8", errors="ignore"))
                    new_fm = parse_skill_frontmatter(new_md.read_text(encoding="utf-8", errors="ignore"))
                    if old_fm.get("compatibility") != new_fm.get("compatibility") or old_fm.get("agents") != new_fm.get("agents"):
                        compat_changed = True

            review_invalidated = False
            if update_available and latest_sha:
                latest_rev = self.repo.get_latest_security_review(skill.skill_id, latest_sha)
                if latest_rev is None or latest_rev.trust_status != "reviewed":
                    review_invalidated = True
            elif skill.trust_status == "stale_review":
                review_invalidated = True

            rec = UpdateCheckRecord(
                check_id=f"upd_{uuid.uuid4().hex[:12]}",
                skill_id=skill.skill_id,
                installed_sha256=installed_sha,
                latest_sha256=latest_sha,
                installed_version=installed_ver,
                latest_version=latest_ver_str,
                update_available=update_available,
                changed_files=changed_files[:100],
                compatibility_changed=compat_changed,
                review_invalidated=review_invalidated,
            )
            checks.append(self.repo.record_update_check(rec))

        avail_count = sum(1 for c in checks if c.update_available)
        self.repo.log_operation(
            operation="update_check",
            actor=actor,
            status="success",
            summary=f"Checked {len(checks)} skill(s) for updates: {avail_count} update(s) available.",
            details={"checked": len(checks), "updates_available": avail_count},
        )
        return checks

    def get_ecosystem_health(self) -> Dict[str, Any]:
        """Return stale skills, duplicate consolidation guidance, and update summary."""
        skills = self.repo.list_skills(limit=1000)
        stale_reviews = [
            {"skill_id": s.skill_id, "name": s.name, "trust_status": s.trust_status, "latest_sha256": s.latest_sha256}
            for s in skills
            if s.trust_status == "stale_review"
        ]
        blocked_skills = [
            {"skill_id": s.skill_id, "name": s.name, "trust_status": s.trust_status}
            for s in skills
            if s.trust_status in {"blocked", "rejected"}
        ]
        drifted_installations = [
            i.to_dict()
            for i in self.repo.list_installations()
            if i.status == "drift_detected" or not i.verified
        ]
        duplicates = self.repo.detect_duplicates_and_divergence()
        updates = [u.to_dict() for u in self.repo.list_update_checks(only_available=True)]

        return {
            "stale_reviews": stale_reviews,
            "blocked_or_rejected": blocked_skills,
            "unverified_or_drifted_count": len(drifted_installations),
            "duplicates": duplicates,
            "updates_available": updates,
        }

    # ── Collections Export / Import ──────────────────────────────────────────

    def export_collection(self, collection_id: str) -> Dict[str, Any]:
        col = self.repo.get_collection(collection_id)
        if not col:
            raise KeyError(f"Collection not found: {collection_id!r}")
        return {
            "format": "forge-skill-collection-v1",
            "exported_at": utc_now_iso(),
            "collection": col.to_dict(),
        }

    def import_collection(self, payload: Dict[str, Any], *, actor: str = "user") -> CollectionRecord:
        col_data = payload.get("collection", payload)
        if not isinstance(col_data, dict) or not col_data.get("name"):
            raise ValueError("Collection payload must include a 'name'.")
        col_id = str(col_data.get("collection_id") or "").strip() or f"col_{uuid.uuid4().hex[:10]}"
        rec = CollectionRecord(
            collection_id=col_id,
            name=str(col_data["name"]).strip(),
            description=str(col_data.get("description") or "").strip(),
            scope=str(col_data.get("scope") or "global").strip(),
            skill_ids=[str(s).strip() for s in col_data.get("skill_ids", []) if str(s).strip()],
            metadata=dict(col_data.get("metadata") or {}),
        )
        saved = self.repo.upsert_collection(rec)
        self.repo.log_operation(
            operation="import_collection",
            actor=actor,
            status="success",
            summary=f"Imported collection '{saved.name}' ({len(saved.skill_ids)} skills).",
            details={"collection_id": saved.collection_id},
        )
        return saved

    # ── Registry & Vault Backup / Restore ────────────────────────────────────

    def create_backup(self, *, label: Optional[str] = None, actor: str = "user") -> Dict[str, Any]:
        self.config.ensure_directories()
        stamp = utc_now_iso().replace(":", "-").replace("+", "_")
        safe_label = "".join(ch for ch in (label or "snapshot") if ch.isalnum() or ch in "-_")[:32]
        archive_path = self.config.backups_dir / f"skill-intel-{safe_label}-{stamp[:19]}-{uuid.uuid4().hex[:6]}.zip"

        files_archived = 0
        with tempfile.TemporaryDirectory(prefix="forge-skill-bak-") as tmp_str:
            tmp_db = Path(tmp_str) / "registry.db"
            # Use SQLite online backup API so all committed WAL frames are captured consistently.
            src_conn = sqlite3.connect(str(self.config.db_path), timeout=15.0)
            dst_conn = sqlite3.connect(str(tmp_db))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()

            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(tmp_db, arcname="registry/registry.db")
                files_archived += 1
                for sub in ("config", "versions", "security-reports", "evaluations"):
                    base = self.config.home / sub
                    if not base.exists():
                        continue
                    for root, dirs, files in os.walk(base, followlinks=False):
                        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
                        for fname in sorted(files):
                            if fname.endswith(("-wal", "-shm")):
                                continue
                            fpath = Path(root) / fname
                            if is_symlink_or_junction(fpath):
                                continue
                            arcname = str(fpath.relative_to(self.config.home)).replace("\\", "/")
                            zf.write(fpath, arcname=arcname)
                            files_archived += 1

        self.repo.log_operation(
            operation="backup_create",
            actor=actor,
            status="success",
            summary=f"Created Skill Intelligence backup ({files_archived} files): {archive_path.name}",
            details={"backup_path": str(archive_path), "files_archived": files_archived},
        )
        return {
            "backup_path": str(archive_path),
            "files_archived": files_archived,
            "size_bytes": archive_path.stat().st_size,
            "created_at": utc_now_iso(),
        }

    def restore_backup(self, backup_path: Path, *, actor: str = "user") -> Dict[str, Any]:
        archive = Path(backup_path).expanduser().resolve()
        if not archive.is_file():
            raise FileNotFoundError(f"Backup archive not found: {archive}")

        allowed_roots = {"registry", "config", "versions", "security-reports", "evaluations"}
        restored_files = 0

        # Stage and verify the entire archive before mutating live home so interrupted
        # or malformed restores never corrupt the existing live registry.
        with tempfile.TemporaryDirectory(prefix="forge-skill-restore-") as stage_str:
            stage_root = Path(stage_str)
            try:
                zf = zipfile.ZipFile(archive, "r")
            except zipfile.BadZipFile as exc:
                raise ValueError("Backup archive is corrupt or not a valid ZIP file.") from exc

            with zf:
                infos = zf.infolist()
                if not infos:
                    raise ValueError("Backup archive is empty.")
                for info in infos:
                    if info.is_dir():
                        continue
                    unix_mode = (info.external_attr >> 16) & 0o170000
                    if unix_mode == 0o120000:
                        raise ValueError(f"Symlink entry rejected in backup: {info.filename}")
                    raw_name = info.filename
                    if (
                        not raw_name
                        or raw_name.startswith(("/", "\\"))
                        or "\x00" in raw_name
                        or ":" in raw_name
                    ):
                        raise ValueError(f"Unsafe or disallowed backup path: {info.filename}")
                    norm = raw_name.replace("\\", "/")
                    parts = [p for p in norm.split("/") if p]
                    if not parts or ".." in parts or "." in parts or parts[0] not in allowed_roots:
                        raise ValueError(f"Unsafe or disallowed backup path: {info.filename}")
                    staged_dest = stage_root.joinpath(*parts)
                    if not is_path_within(staged_dest, stage_root):
                        raise ValueError(f"Backup entry escapes staging root: {info.filename}")
                    staged_dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src_f:
                        staged_dest.write_bytes(src_f.read())
                    restored_files += 1

            staged_db = stage_root / "registry" / "registry.db"
            if staged_db.is_file():
                check_conn = sqlite3.connect(str(staged_db))
                try:
                    integrity = check_conn.execute("PRAGMA integrity_check;").fetchone()
                    if not integrity or str(integrity[0]).lower() != "ok":
                        raise ValueError(f"Backup SQLite database failed integrity_check: {integrity}")
                except sqlite3.DatabaseError as exc:
                    raise ValueError(f"Backup SQLite database is corrupt: {exc}") from exc
                finally:
                    check_conn.close()

            # Apply validated staged files into live home; remove stale WAL/SHM before DB swap.
            self.config.ensure_directories()
            if staged_db.is_file():
                for suffix in ("-wal", "-shm"):
                    stale = Path(str(self.config.db_path) + suffix)
                    if stale.exists():
                        try:
                            stale.unlink()
                        except OSError:
                            pass

            for root, dirs, files in os.walk(stage_root, followlinks=False):
                rel_root = Path(root).relative_to(stage_root)
                target_dir = self.config.home / rel_root
                target_dir.mkdir(parents=True, exist_ok=True)
                for fname in files:
                    src_f = Path(root) / fname
                    dst_f = target_dir / fname
                    tmp_dst = dst_f.with_name(f".{fname}.restore-{uuid.uuid4().hex[:6]}")
                    shutil.copy2(src_f, tmp_dst)
                    os.replace(tmp_dst, dst_f)

        # Re-initialize WAL mode & re-run migrations in case backup came from an older schema version
        self.repo.db._init_wal()
        self.repo.db.migrate()
        self.repo.log_operation(
            operation="backup_restore",
            actor=actor,
            status="success",
            summary=f"Restored {restored_files} file(s) from backup {archive.name}",
            details={"backup_path": str(archive), "restored_files": restored_files},
        )
        return {
            "restored_files": restored_files,
            "backup_path": str(archive),
            "restored_at": utc_now_iso(),
        }
