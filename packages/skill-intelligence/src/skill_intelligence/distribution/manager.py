"""Canonical immutable version vault and atomic multi-agent distribution manager."""
from __future__ import annotations

import io
import os
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from skill_intelligence.adapters.base import (
    SkillAdapter,
    _copy_tree_no_symlinks,
    _remove_path_safely,
    is_excluded_skill_name,
)
from skill_intelligence.core.config import SkillIntelConfig
from skill_intelligence.core.hashing import (
    MANAGED_MARKER_FILE,
    compute_package_digest,
    infer_category,
    is_path_within,
    is_valid_skill_id,
    parse_skill_frontmatter,
    slugify_skill_id,
)
from skill_intelligence.core.models import (
    InstallPlan,
    InstallationRecord,
    SecurityReviewRecord,
    SkillRecord,
    SkillVersionRecord,
    SourceRecord,
)
from skill_intelligence.registry.repository import SkillRepository
from skill_intelligence.security.scanner import StaticSecurityScanner, WINDOWS_RESERVED_NAMES


MAX_ZIP_COMPRESSED_BYTES = 2 * 1024 * 1024


def _extract_skill_metadata(skill_dir: Path, fallback_id: str) -> Dict[str, Any]:
    skill_md = skill_dir / "SKILL.md"
    raw = ""
    if skill_md.is_file():
        try:
            raw = skill_md.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            raw = ""
    fm = parse_skill_frontmatter(raw)
    raw_name = str(fm.get("name") or fallback_id).strip()
    skill_id = slugify_skill_id(fallback_id) or slugify_skill_id(raw_name)
    desc = str(fm.get("description") or "").strip()
    if not desc and raw:
        # Take first non-heading prose line as description fallback
        body = raw
        if body.startswith("---"):
            parts = body.split("---", 2)
            body = parts[2] if len(parts) >= 3 else body
        for line in body.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and not stripped.startswith("```"):
                desc = stripped[:240]
                break
    declared_ver = fm.get("version")
    if isinstance(declared_ver, list):
        declared_ver = declared_ver[0] if declared_ver else None
    declared_ver_str = str(declared_ver).strip() if declared_ver else None

    lic = str(fm.get("license") or "unknown").strip() or "unknown"
    if lic == "unknown":
        for lic_name in ("LICENSE", "LICENSE.md", "LICENSE.txt"):
            if (skill_dir / lic_name).is_file():
                lic = "see-license-file"
                break

    compat_raw = fm.get("compatibility") or fm.get("agents") or []
    if isinstance(compat_raw, str):
        compat = [c.strip().lower() for c in compat_raw.split(",") if c.strip()]
    elif isinstance(compat_raw, list):
        compat = [str(c).strip().lower() for c in compat_raw if str(c).strip()]
    else:
        compat = []

    tools_raw = fm.get("required_tools") or fm.get("tools") or fm.get("allowed-tools") or []
    if isinstance(tools_raw, str):
        tools = [t.strip() for t in tools_raw.split(",") if t.strip()]
    elif isinstance(tools_raw, list):
        tools = [str(t).strip() for t in tools_raw if str(t).strip()]
    else:
        tools = []

    category = infer_category(
        skill_id,
        raw_name,
        desc,
        declared_category=str(fm.get("category") or "") if fm.get("category") else None,
    )
    return {
        "skill_id": skill_id,
        "name": raw_name or skill_id,
        "description": desc,
        "category": category,
        "declared_version": declared_ver_str,
        "license": lic,
        "compatibility": compat or ["claude", "antigravity", "gemini_cli", "codex", "forge"],
        "required_tools": tools,
        "frontmatter": fm,
    }


class DistributionManager:
    """Manages the immutable version vault and safe multi-agent installation lifecycle."""

    def __init__(
        self,
        config: SkillIntelConfig,
        repo: SkillRepository,
        scanner: StaticSecurityScanner,
        adapters: Dict[str, SkillAdapter],
    ):
        self.config = config
        self.repo = repo
        self.scanner = scanner
        self.adapters = adapters

    def vault_path_for(self, skill_id: str, sha256: str) -> Path:
        return self.config.versions_dir / skill_id / sha256[:16]

    def materialize_into_vault(self, skill_id: str, source_dir: Path, sha256: str) -> Path:
        """Copy package contents into immutable content-addressed vault directory."""
        self.config.ensure_directories()
        target = self.vault_path_for(skill_id, sha256)
        if target.exists() and (target / "SKILL.md").is_file():
            # Immutable: verify existing vault copy matches hash; never mutate valid snapshot
            existing_sha, _, _, _ = compute_package_digest(target)
            if existing_sha == sha256:
                return target
        target.parent.mkdir(parents=True, exist_ok=True)
        stage = target.parent / f".stage-{sha256[:12]}-{uuid.uuid4().hex[:6]}"
        try:
            _copy_tree_no_symlinks(source_dir, stage)
            staged_sha, _, _, _ = compute_package_digest(stage)
            if staged_sha != sha256:
                raise RuntimeError(
                    f"Vault staging hash mismatch for {skill_id}: {staged_sha[:12]} != {sha256[:12]}"
                )
            if target.exists():
                _remove_path_safely(target)
            os.replace(stage, target)
        finally:
            if stage.exists():
                _remove_path_safely(stage)
        return target

    def ingest_directory(
        self,
        package_dir: Path,
        *,
        skill_id: Optional[str] = None,
        source_type: str = "local",
        source_location: Optional[str] = None,
        source_commit: Optional[str] = None,
        materialize: bool = True,
        run_security_scan: bool = True,
        actor: str = "system",
        precomputed_digest: Optional[Tuple[str, int, int, List[str]]] = None,
        source_id_override: Optional[str] = None,
    ) -> Tuple[SkillRecord, SkillVersionRecord, Optional[SecurityReviewRecord]]:
        package_dir = Path(package_dir)
        if not package_dir.is_dir():
            raise FileNotFoundError(f"Skill directory not found: {package_dir}")
        if not (package_dir / "SKILL.md").is_file():
            raise ValueError(f"Directory does not contain SKILL.md: {package_dir}")

        fallback_id = skill_id or package_dir.name
        if is_excluded_skill_name(fallback_id):
            raise ValueError(f"Skill name {fallback_id!r} is excluded.")

        meta = _extract_skill_metadata(package_dir, fallback_id)
        resolved_id = meta["skill_id"]
        if not is_valid_skill_id(resolved_id):
            raise ValueError(f"Invalid skill identifier derived from {fallback_id!r}")

        if precomputed_digest is not None:
            sha256, file_count, total_bytes, scripts = precomputed_digest
        else:
            sha256, file_count, total_bytes, scripts = compute_package_digest(package_dir)

        storage_path: Optional[str] = None
        if materialize:
            vault_dir = self.materialize_into_vault(resolved_id, package_dir, sha256)
            storage_path = str(vault_dir)

        if source_id_override:
            resolved_source_id = source_id_override
        else:
            src_rec = self.repo.upsert_source(
                SourceRecord(
                    source_id="",
                    source_type=source_type,
                    name=f"{source_type}:{Path(source_location or package_dir).name}",
                    location=str(source_location or package_dir),
                )
            )
            resolved_source_id = src_rec.source_id

        skill = self.repo.upsert_skill(
            SkillRecord(
                skill_id=resolved_id,
                name=meta["name"],
                description=meta["description"],
                category=meta["category"],
                latest_version=meta["declared_version"],
                latest_sha256=sha256,
                source_type=source_type,
                source_location=str(source_location or package_dir),
                license=meta["license"],
                compatibility=meta["compatibility"],
                required_tools=meta["required_tools"],
            )
        )

        version, created_new = self.repo.add_skill_version(
            SkillVersionRecord(
                version_id="",
                skill_id=resolved_id,
                sha256=sha256,
                declared_version=meta["declared_version"],
                source_commit=source_commit,
                source_id=resolved_source_id,
                storage_path=storage_path,
                file_count=file_count,
                total_bytes=total_bytes,
                has_scripts=bool(scripts),
                license=meta["license"],
                metadata={
                    "scripts": scripts,
                    "frontmatter": meta["frontmatter"],
                },
            ),
            set_as_latest=True,
        )

        review: Optional[SecurityReviewRecord] = None
        if run_security_scan:
            scan_target = Path(storage_path) if storage_path else package_dir
            existing_review = self.repo.get_latest_security_review(resolved_id, sha256)
            if existing_review is None or created_new:
                review_rec, _ = self.scanner.scan_package(
                    scan_target, skill_id=resolved_id, expected_sha256=sha256
                )
                review = self.repo.record_security_review(review_rec, update_skill_trust=True)
            else:
                review = existing_review

        # Refresh skill in case trust transitioned to blocked/stale_review
        refreshed = self.repo.get_skill(resolved_id) or skill
        if created_new:
            self.repo.log_operation(
                operation="ingest_skill",
                actor=actor,
                status="success",
                summary=f"Ingested {resolved_id} rev {version.revision} ({sha256[:12]}) from {source_type}",
                skill_id=resolved_id,
                details={
                    "sha256": sha256,
                    "source_type": source_type,
                    "source_location": str(source_location or package_dir),
                    "has_scripts": bool(scripts),
                },
            )
        return refreshed, version, review

    def import_zip_bytes(
        self,
        zip_bytes: bytes,
        *,
        filename: str = "upload.zip",
        skill_id: Optional[str] = None,
        actor: str = "user",
    ) -> Tuple[SkillRecord, SkillVersionRecord, Optional[SecurityReviewRecord]]:
        """Safely validate and import a Forge ZIP skill package into the canonical vault."""
        if len(zip_bytes) > MAX_ZIP_COMPRESSED_BYTES:
            raise ValueError(
                f"ZIP archive exceeds {MAX_ZIP_COMPRESSED_BYTES} byte compressed limit."
            )

        with tempfile.TemporaryDirectory(prefix="forge-skill-zip-") as tmp_str:
            tmp_root = Path(tmp_str)
            try:
                zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
            except zipfile.BadZipFile as exc:
                raise ValueError("Invalid ZIP archive.") from exc

            with zf:
                infos = zf.infolist()
                if not infos:
                    raise ValueError("ZIP archive is empty.")
                if len(infos) > self.config.max_package_files:
                    raise ValueError(
                        f"ZIP contains {len(infos)} entries (limit {self.config.max_package_files})."
                    )

                total_uncompressed = 0
                actual_uncompressed = 0
                for info in infos:
                    if info.is_dir():
                        continue
                    # Reject symlinks encoded in POSIX external_attr (0o120000)
                    unix_mode = (info.external_attr >> 16) & 0o170000
                    if unix_mode == 0o120000:
                        raise ValueError(f"Symlink entry rejected in ZIP: {info.filename}")

                    raw_name = info.filename
                    if (
                        not raw_name
                        or raw_name.startswith(("/", "\\"))
                        or "\x00" in raw_name
                        or ":" in raw_name
                    ):
                        raise ValueError(f"Unsafe ZIP entry path rejected: {info.filename}")
                    norm = raw_name.replace("\\", "/")
                    parts = [p for p in norm.split("/") if p]
                    if not parts or ".." in parts or "." in parts:
                        raise ValueError(f"Unsafe ZIP entry path rejected: {info.filename}")
                    if Path(parts[-1]).stem.lower() in WINDOWS_RESERVED_NAMES:
                        raise ValueError(f"Reserved filename rejected in ZIP: {info.filename}")
                    if info.file_size > self.config.max_file_bytes:
                        raise ValueError(
                            f"ZIP file {info.filename} exceeds {self.config.max_file_bytes} byte limit."
                        )
                    total_uncompressed += info.file_size
                    if total_uncompressed > self.config.max_package_bytes:
                        raise ValueError(
                            f"ZIP uncompressed size exceeds {self.config.max_package_bytes} byte limit."
                        )

                    target = tmp_root.joinpath(*parts)
                    if not is_path_within(target, tmp_root):
                        raise ValueError(f"Path escape rejected in ZIP: {info.filename}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src_f:
                        data = src_f.read(self.config.max_file_bytes + 1)
                    if len(data) > self.config.max_file_bytes:
                        raise ValueError(f"ZIP entry exceeded max_file_bytes while streaming: {info.filename}")
                    actual_uncompressed += len(data)
                    if actual_uncompressed > self.config.max_package_bytes:
                        raise ValueError(
                            f"ZIP actual decompressed size exceeds {self.config.max_package_bytes} byte limit."
                        )
                    target.write_bytes(data)

            # Locate root directory containing SKILL.md (either archive root or single top-level folder)
            pkg_root: Optional[Path] = None
            inferred_name = Path(filename).stem
            if (tmp_root / "SKILL.md").is_file():
                pkg_root = tmp_root
            else:
                top_dirs = [p for p in tmp_root.iterdir() if p.is_dir() and not p.name.startswith("__MACOSX")]
                if len(top_dirs) == 1 and (top_dirs[0] / "SKILL.md").is_file():
                    pkg_root = top_dirs[0]
                    inferred_name = top_dirs[0].name
            if pkg_root is None:
                raise ValueError("ZIP archive must contain SKILL.md at root or inside a single top-level directory.")

            return self.ingest_directory(
                pkg_root,
                skill_id=skill_id or inferred_name,
                source_type="forge_zip",
                source_location=f"zip://{filename}",
                materialize=True,
                run_security_scan=True,
                actor=actor,
            )

    def plan_install(
        self,
        *,
        skill_id: str,
        agent_ids: Sequence[str],
        version_sha256: Optional[str] = None,
        adopt_existing: bool = False,
    ) -> List[InstallPlan]:
        skill = self.repo.get_skill(skill_id)
        if not skill:
            raise KeyError(f"Skill not found in registry: {skill_id!r}")

        version = (
            self.repo.get_version_by_sha(skill_id, version_sha256)
            if version_sha256
            else self.repo.get_latest_version(skill_id)
        )
        if not version:
            raise KeyError(f"No registered version found for skill {skill_id!r}")

        # Materialize from known local installation if version was indexed without vault copy yet
        if not version.storage_path or not Path(version.storage_path).is_dir():
            existing_insts = self.repo.list_installations(skill_id=skill_id)
            for inst in existing_insts:
                if inst.installed_sha256 == version.sha256 and Path(inst.destination_path).is_dir():
                    vault_dir = self.materialize_into_vault(
                        skill_id, Path(inst.destination_path), version.sha256
                    )
                    version.storage_path = str(vault_dir)
                    self.repo.add_skill_version(version, set_as_latest=False)
                    break

        plans: List[InstallPlan] = []
        for aid in agent_ids:
            adapter = self.adapters.get(aid)
            if adapter is None:
                plans.append(
                    InstallPlan(
                        skill_id=skill_id,
                        version_sha256=version.sha256,
                        declared_version=version.declared_version,
                        agent_id=aid,
                        destination_path="",
                        source_storage_path=version.storage_path or "",
                        ownership="managed",
                        action="blocked",
                        conflict="unknown_agent",
                        warnings=[f"Unknown agent adapter: {aid!r}"],
                    )
                )
                continue
            plans.append(adapter.plan_install(skill, version, adopt_existing=adopt_existing))
        return plans

    def apply_plans(
        self,
        plans: Sequence[InstallPlan],
        *,
        actor: str = "user",
        allow_unreviewed: bool = False,
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for plan in plans:
            adapter = self.adapters.get(plan.agent_id)
            if adapter is None:
                results.append(
                    {
                        "agent_id": plan.agent_id,
                        "skill_id": plan.skill_id,
                        "status": "error",
                        "message": f"Unknown agent adapter: {plan.agent_id!r}",
                    }
                )
                continue

            if plan.action == "blocked":
                results.append(
                    {
                        "agent_id": plan.agent_id,
                        "skill_id": plan.skill_id,
                        "status": "blocked",
                        "conflict": plan.conflict,
                        "message": "; ".join(plan.warnings) or f"Blocked: {plan.conflict}",
                    }
                )
                continue

            skill = self.repo.get_skill(plan.skill_id)
            if skill and skill.trust_status in {"unreviewed", "stale_review"} and not allow_unreviewed:
                # Explicitly surface trust requirement instead of silently installing unreviewed code
                # unless the caller explicitly passed allow_unreviewed=True (e.g. after reviewing warnings).
                results.append(
                    {
                        "agent_id": plan.agent_id,
                        "skill_id": plan.skill_id,
                        "status": "blocked",
                        "conflict": "review_required",
                        "message": (
                            f"Skill {plan.skill_id!r} has trust_status={skill.trust_status!r}. "
                            "Approve the security review first or pass allow_unreviewed=True explicitly."
                        ),
                    }
                )
                continue

            try:
                inst = adapter.install(plan)
                saved = self.repo.upsert_installation(inst)
                self.repo.log_operation(
                    operation=f"install_{plan.action}",
                    actor=actor,
                    status="success",
                    summary=f"{plan.action.upper()} {plan.skill_id}@{plan.version_sha256[:12]} on {plan.agent_id}",
                    skill_id=plan.skill_id,
                    agent_id=plan.agent_id,
                    details={
                        "destination_path": saved.destination_path,
                        "ownership": saved.ownership,
                        "backup_path": saved.backup_path,
                        "verified": saved.verified,
                    },
                )
                results.append(
                    {
                        "agent_id": plan.agent_id,
                        "skill_id": plan.skill_id,
                        "status": "applied",
                        "action": plan.action,
                        "installation": saved.to_dict(),
                    }
                )
            except Exception as exc:
                self.repo.log_operation(
                    operation=f"install_{plan.action}",
                    actor=actor,
                    status="error",
                    summary=f"Failed to {plan.action} {plan.skill_id} on {plan.agent_id}: {exc}",
                    skill_id=plan.skill_id,
                    agent_id=plan.agent_id,
                )
                results.append(
                    {
                        "agent_id": plan.agent_id,
                        "skill_id": plan.skill_id,
                        "status": "error",
                        "message": str(exc),
                    }
                )
        return results

    def rollback_installation(
        self,
        installation_id: str,
        *,
        actor: str = "user",
    ) -> Dict[str, Any]:
        inst = self.repo.get_installation(installation_id)
        if not inst:
            raise KeyError(f"Installation not found: {installation_id!r}")
        adapter = self.adapters.get(inst.agent_id)
        if not adapter:
            raise KeyError(f"Unknown agent adapter: {inst.agent_id!r}")
        ok, msg = adapter.rollback(inst)
        if ok:
            dest = Path(inst.destination_path)
            if dest.exists():
                new_sha, _, _, _ = compute_package_digest(dest)
                updated = self.repo.mark_installation_status(
                    installation_id, status="rolled_back", verified=True, installed_sha256=new_sha
                )
            else:
                updated = self.repo.mark_installation_status(
                    installation_id, status="removed", verified=False
                )
            self.repo.log_operation(
                operation="rollback",
                actor=actor,
                status="success",
                summary=f"Rolled back {inst.skill_id} on {inst.agent_id}: {msg}",
                skill_id=inst.skill_id,
                agent_id=inst.agent_id,
            )
            return {
                "ok": True,
                "message": msg,
                "installation": updated.to_dict() if updated else None,
            }
        self.repo.log_operation(
            operation="rollback",
            actor=actor,
            status="error",
            summary=f"Rollback refused/failed for {inst.skill_id} on {inst.agent_id}: {msg}",
            skill_id=inst.skill_id,
            agent_id=inst.agent_id,
        )
        return {"ok": False, "message": msg, "installation": inst.to_dict()}

    def verify_installations(self, *, agent_id: Optional[str] = None) -> List[Dict[str, Any]]:
        installs = self.repo.list_installations(agent_id=agent_id)
        report: List[Dict[str, Any]] = []
        for inst in installs:
            adapter = self.adapters.get(inst.agent_id)
            if not adapter:
                report.append(
                    {
                        "installation_id": inst.installation_id,
                        "skill_id": inst.skill_id,
                        "agent_id": inst.agent_id,
                        "verified": False,
                        "message": "No adapter registered for agent.",
                    }
                )
                continue
            ok, msg = adapter.verify_installation(inst)
            self.repo.mark_installation_status(
                inst.installation_id,
                status="installed" if ok else "drift_detected",
                verified=ok,
            )
            report.append(
                {
                    "installation_id": inst.installation_id,
                    "skill_id": inst.skill_id,
                    "agent_id": inst.agent_id,
                    "ownership": inst.ownership,
                    "verified": ok,
                    "message": msg,
                }
            )
        return report

    def sync_managed_skills(
        self,
        *,
        agent_ids: Optional[Sequence[str]] = None,
        dry_run: bool = True,
        actor: str = "user",
        allow_unreviewed: bool = False,
    ) -> Dict[str, Any]:
        """Plan (or apply) updates across all managed/adopted installations without touching unmanaged copies."""
        target_agents = set(agent_ids) if agent_ids else set(self.adapters.keys())
        installs = [
            i
            for i in self.repo.list_installations()
            if i.agent_id in target_agents and i.ownership in {"managed", "adopted"}
        ]
        plans: List[InstallPlan] = []
        for inst in installs:
            skill = self.repo.get_skill(inst.skill_id)
            latest = self.repo.get_latest_version(inst.skill_id)
            adapter = self.adapters.get(inst.agent_id)
            if not skill or not latest or not adapter:
                continue
            if inst.installed_sha256 != latest.sha256:
                plans.append(adapter.plan_update(inst, skill, latest))

        applied: List[Dict[str, Any]] = []
        if not dry_run and plans:
            applied = self.apply_plans(plans, actor=actor, allow_unreviewed=allow_unreviewed)

        return {
            "dry_run": dry_run,
            "checked_installations": len(installs),
            "plans": [p.to_dict() for p in plans],
            "applied": applied,
        }
