"""Common SkillAdapter interface and safe staged filesystem installation helpers."""
from __future__ import annotations

import json
import os
import shutil
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from skill_intelligence.core.config import SkillIntelConfig
from skill_intelligence.core.hashing import (
    MANAGED_MARKER_FILE,
    compute_package_digest,
    is_path_within,
    is_symlink_or_junction,
    is_valid_skill_id,
    parse_skill_frontmatter,
)
from skill_intelligence.core.models import (
    AgentRecord,
    InstallPlan,
    InstallationRecord,
    SkillRecord,
    SkillVersionRecord,
    utc_now_iso,
)


EXCLUDED_DIR_NAMES = {".trash", ".system", "synced", "__pycache__", ".git"}


def is_excluded_skill_name(name: str) -> bool:
    low = (name or "").strip().lower()
    if not low or low in EXCLUDED_DIR_NAMES or low.startswith("."):
        return True
    if "hyatt" in low:
        return True
    return False


def read_managed_marker(skill_dir: Path) -> Optional[Dict[str, Any]]:
    marker = skill_dir / MANAGED_MARKER_FILE
    if not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def write_managed_marker(
    skill_dir: Path,
    *,
    skill_id: str,
    version_sha256: str,
    declared_version: Optional[str],
    agent_id: str,
    ownership: str,
    source_storage_path: str,
) -> Path:
    marker = skill_dir / MANAGED_MARKER_FILE
    payload = {
        "managed_by": "forge-skill-intelligence",
        "schema_version": 1,
        "skill_id": skill_id,
        "version_sha256": version_sha256,
        "declared_version": declared_version,
        "agent_id": agent_id,
        "ownership": ownership,
        "source_storage_path": source_storage_path,
        "installed_at": utc_now_iso(),
    }
    marker.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return marker


def _copy_tree_no_symlinks(src: Path, dst: Path) -> List[str]:
    """Copy a skill directory cleanly without copying escaping symlinks or markers."""
    copied: List[str] = []
    src_resolved = src.resolve()
    dst.mkdir(parents=True, exist_ok=True)
    for root, dirs, files in os.walk(src_resolved, followlinks=False):
        dirs[:] = [
            d for d in sorted(dirs)
            if d not in {"__pycache__", ".git"}
            and not is_symlink_or_junction(Path(root) / d)
        ]
        rel_root = Path(root).relative_to(src_resolved)
        target_root = dst / rel_root
        target_root.mkdir(parents=True, exist_ok=True)
        for fname in sorted(files):
            if fname == MANAGED_MARKER_FILE:
                continue
            sfile = Path(root) / fname
            if is_symlink_or_junction(sfile):
                continue
            dfile = target_root / fname
            shutil.copy2(sfile, dfile)
            copied.append(str((rel_root / fname)).replace("\\", "/"))
    return copied


def _remove_path_safely(path: Path) -> None:
    """Remove a directory or symlink/junction without deleting symlink targets."""
    if is_symlink_or_junction(path):
        try:
            path.unlink()
        except OSError:
            os.rmdir(path)
    elif path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


class SkillAdapter(ABC):
    """Common contract implemented by every supported AI-agent adapter."""

    agent_id: str = ""
    display_name: str = ""

    def __init__(self, config: SkillIntelConfig, root_override: Optional[Path] = None):
        self.config = config
        self._root_override = root_override

    @abstractmethod
    def default_root_path(self) -> Path:
        """Return the canonical filesystem skill root for this agent."""

    def root_path(self) -> Path:
        if self._root_override is not None:
            return Path(self._root_override).expanduser().resolve()
        override = self.config.agent_root_overrides.get(self.agent_id)
        if override is not None:
            return Path(override).expanduser().resolve()
        return self.default_root_path().expanduser().resolve()

    def detect(self) -> AgentRecord:
        root = self.root_path()
        detected = root.exists() and root.is_dir()
        if not detected:
            # Also inspect parent agent directory (e.g. ~/.codex or ~/.gemini) to detect installed agent
            parent = root.parent
            if parent.exists() and parent.is_dir() and self.agent_id != "gemini_cli":
                detected = any(parent.iterdir())
        return AgentRecord(
            agent_id=self.agent_id,
            display_name=self.display_name,
            detected=detected,
            root_path=str(root),
            capabilities=self.get_capabilities(),
        )

    @abstractmethod
    def get_capabilities(self) -> Dict[str, Any]:
        """Explicitly advertise what this adapter supports."""

    def validate_destination(self, path: Path) -> Tuple[bool, Optional[str]]:
        root = self.root_path()
        candidate = Path(path)
        if any(part == ".." for part in candidate.parts):
            return False, "Path traversal component '..' is forbidden."
        if not is_path_within(candidate, root):
            return False, f"Destination {candidate} is outside agent root {root}."
        if candidate.resolve() == root.resolve():
            return False, "Destination cannot be the agent root directory itself."
        if is_excluded_skill_name(candidate.name):
            return False, f"Destination directory name {candidate.name!r} is excluded."
        return True, None

    def list_installations(self) -> List[InstallationRecord]:
        root = self.root_path()
        if not root.exists() or not root.is_dir():
            return []
        results: List[InstallationRecord] = []
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return []
        for entry in entries:
            if is_excluded_skill_name(entry.name):
                continue
            is_link = is_symlink_or_junction(entry)
            if not entry.is_dir():
                continue
            skill_md = entry / "SKILL.md"
            if not skill_md.is_file():
                continue
            marker = read_managed_marker(entry)
            ownership = "unmanaged"
            installed_ver: Optional[str] = None
            if marker and marker.get("managed_by") == "forge-skill-intelligence":
                raw_own = str(marker.get("ownership", "managed"))
                ownership = raw_own if raw_own in {"managed", "adopted"} else "managed"
                installed_ver = marker.get("declared_version")
            else:
                try:
                    fm = parse_skill_frontmatter(skill_md.read_text(encoding="utf-8", errors="ignore"))
                    if isinstance(fm.get("version"), str):
                        installed_ver = fm["version"].strip()
                except OSError:
                    pass
            try:
                sha, _, _, _ = compute_package_digest(entry)
            except OSError:
                sha = None
            verified = bool(
                marker
                and sha
                and marker.get("version_sha256") == sha
            )
            results.append(
                InstallationRecord(
                    installation_id=f"inst_{self.agent_id}_{entry.name}",
                    skill_id=entry.name.lower(),
                    agent_id=self.agent_id,
                    destination_path=str(entry),
                    ownership=ownership,
                    installed_version=installed_ver,
                    installed_sha256=sha,
                    is_symlink=is_link,
                    verified=verified,
                    status="installed",
                )
            )
        return results

    def plan_install(
        self,
        skill: SkillRecord,
        version: SkillVersionRecord,
        *,
        adopt_existing: bool = False,
    ) -> InstallPlan:
        if not is_valid_skill_id(skill.skill_id):
            raise ValueError(f"Invalid skill_id: {skill.skill_id!r}")
        if not version.storage_path or not Path(version.storage_path).is_dir():
            return InstallPlan(
                skill_id=skill.skill_id,
                version_sha256=version.sha256,
                declared_version=version.declared_version,
                agent_id=self.agent_id,
                destination_path=str(self.root_path() / skill.skill_id),
                source_storage_path=version.storage_path or "",
                ownership="managed",
                action="blocked",
                conflict="missing_canonical_package",
                warnings=["Canonical immutable package files are not materialized in local vault yet."],
            )

        dest = self.root_path() / skill.skill_id
        valid, err = self.validate_destination(dest)
        if not valid:
            return InstallPlan(
                skill_id=skill.skill_id,
                version_sha256=version.sha256,
                declared_version=version.declared_version,
                agent_id=self.agent_id,
                destination_path=str(dest),
                source_storage_path=version.storage_path,
                ownership="managed",
                action="blocked",
                conflict="invalid_destination",
                warnings=[err or "Invalid destination path."],
            )

        warnings: List[str] = []
        if skill.trust_status in {"blocked", "rejected"}:
            return InstallPlan(
                skill_id=skill.skill_id,
                version_sha256=version.sha256,
                declared_version=version.declared_version,
                agent_id=self.agent_id,
                destination_path=str(dest),
                source_storage_path=version.storage_path,
                ownership="managed",
                action="blocked",
                conflict=f"trust_{skill.trust_status}",
                warnings=[f"Skill trust status is {skill.trust_status!r}; installation is blocked."],
            )
        if skill.trust_status in {"unreviewed", "stale_review"}:
            warnings.append(
                f"Skill trust status is {skill.trust_status!r}; inspect security report before applying."
            )
        if version.has_scripts:
            warnings.append("Package contains script files; scripts are never auto-executed.")

        if dest.exists() or is_symlink_or_junction(dest):
            marker = read_managed_marker(dest) if dest.is_dir() else None
            existing_files = [
                str(p.relative_to(dest)).replace("\\", "/")
                for p in (dest.rglob("*") if dest.is_dir() else [])
                if p.is_file()
            ][:100]
            if marker and marker.get("managed_by") == "forge-skill-intelligence":
                current_sha = marker.get("version_sha256")
                if current_sha == version.sha256:
                    return InstallPlan(
                        skill_id=skill.skill_id,
                        version_sha256=version.sha256,
                        declared_version=version.declared_version,
                        agent_id=self.agent_id,
                        destination_path=str(dest),
                        source_storage_path=version.storage_path,
                        ownership=str(marker.get("ownership", "managed")),
                        action="skip",
                        conflict="already_up_to_date",
                        existing_files=existing_files,
                        backup_required=False,
                        intended_changes=["No changes required; managed installation already matches target SHA-256."],
                        warnings=warnings,
                    )
                return InstallPlan(
                    skill_id=skill.skill_id,
                    version_sha256=version.sha256,
                    declared_version=version.declared_version,
                    agent_id=self.agent_id,
                    destination_path=str(dest),
                    source_storage_path=version.storage_path,
                    ownership=str(marker.get("ownership", "managed")),
                    action="update",
                    existing_files=existing_files,
                    backup_required=True,
                    intended_changes=[
                        f"Backup existing managed installation from {dest}.",
                        f"Stage and swap canonical version {version.sha256[:12]} into {dest}.",
                    ],
                    warnings=warnings,
                )

            # Unmanaged existing copy: NEVER overwrite unless explicitly adopting
            if not adopt_existing:
                return InstallPlan(
                    skill_id=skill.skill_id,
                    version_sha256=version.sha256,
                    declared_version=version.declared_version,
                    agent_id=self.agent_id,
                    destination_path=str(dest),
                    source_storage_path=version.storage_path,
                    ownership="unmanaged",
                    action="blocked",
                    conflict="unmanaged_exists",
                    existing_files=existing_files,
                    backup_required=True,
                    intended_changes=[],
                    warnings=warnings
                    + [
                        "Unmanaged skill already exists at destination. "
                        "Refusing to overwrite; explicitly adopt it first if you want Skill Intelligence to manage it."
                    ],
                )
            return InstallPlan(
                skill_id=skill.skill_id,
                version_sha256=version.sha256,
                declared_version=version.declared_version,
                agent_id=self.agent_id,
                destination_path=str(dest),
                source_storage_path=version.storage_path,
                ownership="adopted",
                action="adopt",
                existing_files=existing_files,
                backup_required=True,
                intended_changes=[
                    f"Backup existing unmanaged copy at {dest}.",
                    f"Adopt installation under Skill Intelligence management ({version.sha256[:12]}).",
                ],
                warnings=warnings,
            )

        return InstallPlan(
            skill_id=skill.skill_id,
            version_sha256=version.sha256,
            declared_version=version.declared_version,
            agent_id=self.agent_id,
            destination_path=str(dest),
            source_storage_path=version.storage_path,
            ownership="managed",
            action="install",
            backup_required=False,
            intended_changes=[
                f"Create agent root if absent ({self.root_path()}).",
                f"Stage canonical package {version.sha256[:12]} and atomically move into {dest}.",
                f"Write ownership marker {MANAGED_MARKER_FILE} and verify SHA-256.",
            ],
            warnings=warnings,
        )

    def plan_update(
        self,
        installation: InstallationRecord,
        skill: SkillRecord,
        version: SkillVersionRecord,
    ) -> InstallPlan:
        if installation.ownership == "unmanaged":
            return InstallPlan(
                skill_id=installation.skill_id,
                version_sha256=version.sha256,
                declared_version=version.declared_version,
                agent_id=self.agent_id,
                destination_path=installation.destination_path,
                source_storage_path=version.storage_path or "",
                ownership="unmanaged",
                action="blocked",
                conflict="unmanaged_exists",
                warnings=["Cannot update an unmanaged installation; adopt it explicitly first."],
            )
        return self.plan_install(skill, version, adopt_existing=False)

    def install(self, plan: InstallPlan) -> InstallationRecord:
        if plan.action == "blocked":
            raise PermissionError(
                f"Blocked install plan for {plan.skill_id} on {self.agent_id}: {plan.conflict}"
            )
        dest = Path(plan.destination_path)
        valid, err = self.validate_destination(dest)
        if not valid:
            raise ValueError(err or "Invalid destination")

        if plan.action == "skip":
            sha, _, _, _ = compute_package_digest(dest)
            return InstallationRecord(
                installation_id=f"inst_{self.agent_id}_{plan.skill_id}",
                skill_id=plan.skill_id,
                agent_id=self.agent_id,
                destination_path=str(dest),
                ownership=plan.ownership,
                installed_version=plan.declared_version,
                installed_sha256=sha,
                is_symlink=is_symlink_or_junction(dest),
                verified=(sha == plan.version_sha256),
                status="installed",
            )

        src = Path(plan.source_storage_path)
        if not src.is_dir():
            raise FileNotFoundError(f"Canonical storage directory not found: {src}")

        root = self.root_path()
        root.mkdir(parents=True, exist_ok=True)
        self.config.ensure_directories()

        backup_path: Optional[Path] = None
        if dest.exists() or is_symlink_or_junction(dest):
            # Final runtime safety gate: never overwrite unmanaged unless plan.action == "adopt"
            marker = read_managed_marker(dest) if dest.is_dir() else None
            if plan.action != "adopt" and not (
                marker and marker.get("managed_by") == "forge-skill-intelligence"
            ):
                raise PermissionError(
                    f"Refusing to overwrite unmanaged destination {dest} without explicit adoption."
                )
            backup_name = f"{self.agent_id}-{plan.skill_id}-{uuid.uuid4().hex[:8]}"
            backup_path = self.config.backups_dir / "installations" / backup_name
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_dir() and not is_symlink_or_junction(dest):
                _copy_tree_no_symlinks(dest, backup_path)
                if marker:
                    (backup_path / MANAGED_MARKER_FILE).write_text(
                        json.dumps(marker, indent=2), encoding="utf-8"
                    )

        stage_dir = root / f".forge-stage-{plan.skill_id}-{uuid.uuid4().hex[:8]}"
        old_dir: Optional[Path] = None
        try:
            _copy_tree_no_symlinks(src, stage_dir)
            write_managed_marker(
                stage_dir,
                skill_id=plan.skill_id,
                version_sha256=plan.version_sha256,
                declared_version=plan.declared_version,
                agent_id=self.agent_id,
                ownership="adopted" if plan.action == "adopt" else "managed",
                source_storage_path=str(src),
            )
            # Verify staged digest before swapping into live destination
            staged_sha, _, _, _ = compute_package_digest(stage_dir)
            if staged_sha != plan.version_sha256:
                raise RuntimeError(
                    f"Staged package hash mismatch ({staged_sha[:12]} != {plan.version_sha256[:12]})."
                )

            if dest.exists() or is_symlink_or_junction(dest):
                if is_symlink_or_junction(dest):
                    _remove_path_safely(dest)
                else:
                    old_dir = root / f".forge-old-{plan.skill_id}-{uuid.uuid4().hex[:8]}"
                    os.replace(dest, old_dir)
            os.replace(stage_dir, dest)
            if old_dir and old_dir.exists():
                _remove_path_safely(old_dir)
        except Exception:
            if stage_dir.exists():
                _remove_path_safely(stage_dir)
            if old_dir and old_dir.exists() and not dest.exists():
                os.replace(old_dir, dest)
            elif backup_path and backup_path.exists() and not dest.exists():
                _copy_tree_no_symlinks(backup_path, dest)
                b_marker = backup_path / MANAGED_MARKER_FILE
                if b_marker.is_file():
                    shutil.copy2(b_marker, dest / MANAGED_MARKER_FILE)
            raise

        inst = InstallationRecord(
            installation_id=f"inst_{self.agent_id}_{plan.skill_id}",
            skill_id=plan.skill_id,
            agent_id=self.agent_id,
            destination_path=str(dest),
            ownership="adopted" if plan.action == "adopt" else "managed",
            installed_version=plan.declared_version,
            installed_sha256=plan.version_sha256,
            is_symlink=False,
            backup_path=str(backup_path) if backup_path else None,
            verified=True,
            status="installed",
        )
        verified_ok, _ = self.verify_installation(inst)
        inst.verified = verified_ok
        return inst

    def verify_installation(self, installation: InstallationRecord) -> Tuple[bool, str]:
        dest = Path(installation.destination_path)
        valid, err = self.validate_destination(dest)
        if not valid:
            return False, err or "Destination outside agent root."
        if not dest.exists() or not dest.is_dir():
            return False, "Installation directory is missing."
        if not (dest / "SKILL.md").is_file():
            return False, "SKILL.md missing in installed directory."
        actual_sha, _, _, _ = compute_package_digest(dest)
        if installation.installed_sha256 and actual_sha != installation.installed_sha256:
            return (
                False,
                f"Content hash drift detected: expected {installation.installed_sha256[:12]}, got {actual_sha[:12]}.",
            )
        if installation.ownership in {"managed", "adopted"}:
            marker = read_managed_marker(dest)
            if not marker or marker.get("managed_by") != "forge-skill-intelligence":
                return False, "Managed ownership marker missing or corrupted."
            if marker.get("version_sha256") != actual_sha:
                return False, "Marker hash does not match installed package content."
        return True, "Verified integrity and manifest."

    def rollback(self, installation: InstallationRecord) -> Tuple[bool, str]:
        if installation.ownership == "unmanaged":
            return False, "Refusing to rollback an unmanaged installation."
        dest = Path(installation.destination_path)
        valid, err = self.validate_destination(dest)
        if not valid:
            return False, err or "Invalid installation destination."

        if installation.backup_path and Path(installation.backup_path).is_dir():
            backup_dir = Path(installation.backup_path)
            stage_dir = self.root_path() / f".forge-rollback-{installation.skill_id}-{uuid.uuid4().hex[:8]}"
            try:
                _copy_tree_no_symlinks(backup_dir, stage_dir)
                b_marker = backup_dir / MANAGED_MARKER_FILE
                if b_marker.is_file():
                    shutil.copy2(b_marker, stage_dir / MANAGED_MARKER_FILE)
                if dest.exists() or is_symlink_or_junction(dest):
                    _remove_path_safely(dest)
                os.replace(stage_dir, dest)
            except Exception as exc:
                if stage_dir.exists():
                    _remove_path_safely(stage_dir)
                return False, f"Rollback restore failed: {exc}"
            return True, f"Restored previous snapshot from {backup_dir}."

        # No prior backup means this was a fresh managed install -> remove cleanly
        if dest.exists():
            marker = read_managed_marker(dest) if dest.is_dir() else None
            if not (marker and marker.get("managed_by") == "forge-skill-intelligence"):
                return False, "Refusing to remove directory without Forge managed marker."
            _remove_path_safely(dest)
            return True, f"Removed newly installed managed copy at {dest}."
        return True, "Installation directory was already absent."
