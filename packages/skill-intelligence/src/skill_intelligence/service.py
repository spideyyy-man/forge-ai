"""Unified standalone service facade for the Global Skill Intelligence Ecosystem."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from skill_intelligence.adapters.agents import build_adapters, list_adapter_ids
from skill_intelligence.core.config import SkillIntelConfig, load_config
from skill_intelligence.core.models import (
    CollectionRecord,
    EvaluationRecord,
    InstallPlan,
    SecurityReviewRecord,
    SkillRecord,
    SkillVersionRecord,
    UpdateCheckRecord,
)
from skill_intelligence.discovery.sources import DiscoveryService
from skill_intelligence.distribution.manager import DistributionManager
from skill_intelligence.evaluation.runner import EvaluationRunner
from skill_intelligence.recommendations.engine import ProjectContextInput, RecommendationEngine
from skill_intelligence.registry.repository import SkillRepository
from skill_intelligence.security.scanner import StaticSecurityScanner
from skill_intelligence.storage.database import SkillDatabase
from skill_intelligence.updates.manager import UpdateAndEcosystemManager


class SkillIntelligenceService:
    """Standalone, local-first Global Skill Intelligence orchestrator.

    Works independently via CLI or embedded inside Forge AI's FastAPI backend.
    """

    def __init__(
        self,
        home: Path | str | None = None,
        *,
        agent_root_overrides: Optional[Dict[str, Path]] = None,
        extra_local_roots: Optional[Sequence[Path]] = None,
    ):
        self.config: SkillIntelConfig = load_config(home)
        if agent_root_overrides:
            self.config.agent_root_overrides.update(
                {k: Path(v) for k, v in agent_root_overrides.items()}
            )
        if extra_local_roots:
            self.config.extra_local_roots = [
                *self.config.extra_local_roots,
                *[Path(p) for p in extra_local_roots],
            ]
        self.config.ensure_directories()
        self.db = SkillDatabase(self.config.db_path)
        self.repo = SkillRepository(self.db)
        self.scanner = StaticSecurityScanner(self.config)
        self.adapters = build_adapters(self.config)
        self.distributor = DistributionManager(
            self.config, self.repo, self.scanner, self.adapters
        )
        self.discovery = DiscoveryService(
            self.config, self.repo, self.distributor, self.adapters
        )
        self.recommender = RecommendationEngine(self.repo)
        self.evaluator = EvaluationRunner(self.config, self.repo)
        self.updates = UpdateAndEcosystemManager(self.config, self.repo)

        # Ensure default curated collections and initial agent records exist
        self.repo.ensure_default_collections()
        self.refresh_agents()

    # ── Initialization & Overview ────────────────────────────────────────────

    def initialize(self) -> Dict[str, Any]:
        self.config.ensure_directories()
        applied = self.db.migrate()
        created_cols = self.repo.ensure_default_collections()
        agents = self.refresh_agents()
        self.repo.log_operation(
            operation="init",
            actor="system",
            status="success",
            summary=f"Initialized Skill Intelligence home at {self.config.home}",
        )
        return {
            "home": str(self.config.home),
            "db_path": str(self.config.db_path),
            "migrations_applied": applied,
            "default_collections_created": len(created_cols),
            "agents": [a.to_dict() for a in agents],
        }

    def refresh_agents(self) -> List[Any]:
        records = []
        for adapter in self.adapters.values():
            rec = adapter.detect()
            self.repo.upsert_agent(rec)
            records.append(rec)
        return records

    def get_overview(self) -> Dict[str, Any]:
        self.refresh_agents()
        overview = self.repo.get_overview_metrics()
        overview["home"] = str(self.config.home)
        overview["supported_adapters"] = list_adapter_ids()
        return overview

    # ── Discovery & Search ───────────────────────────────────────────────────

    def discover_local(
        self,
        *,
        extra_roots: Optional[Sequence[Path]] = None,
        materialize_vault: bool = False,
        run_security_scan: bool = False,
        actor: str = "user",
    ) -> Dict[str, Any]:
        return self.discovery.local.scan_agents_and_roots(
            extra_roots=extra_roots,
            materialize_vault=materialize_vault,
            run_security_scan=run_security_scan,
            actor=actor,
        )

    def discover_git(
        self,
        repo_location: str,
        *,
        materialize: bool = True,
        run_security_scan: bool = True,
        actor: str = "user",
    ) -> Dict[str, Any]:
        return self.discovery.git.discover_repository(
            repo_location,
            materialize=materialize,
            run_security_scan=run_security_scan,
            actor=actor,
        )

    def search(
        self,
        query: str,
        *,
        sources: Sequence[str] = ("local", "skills_sh"),
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        return self.discovery.search(query, sources=sources, use_cache=use_cache)

    # ── Registry & Inspection ────────────────────────────────────────────────

    def list_skills(self, **kwargs: Any) -> List[SkillRecord]:
        return self.repo.list_skills(**kwargs)

    def inspect_skill(self, skill_id: str) -> Optional[Dict[str, Any]]:
        skill = self.repo.get_skill(skill_id)
        if not skill:
            return None
        versions = self.repo.list_versions(skill_id)
        reviews = self.repo.list_security_reviews(skill_id=skill_id, limit=20)
        installations = self.repo.list_installations(skill_id=skill_id)
        evaluations = self.repo.list_evaluations(skill_id=skill_id, limit=10)
        updates = [u for u in self.repo.list_update_checks(limit=500) if u.skill_id == skill_id]

        # Read SKILL.md preview safely if stored in vault or installed locally
        skill_md_preview: Optional[str] = None
        for ver in versions:
            if ver.storage_path and (Path(ver.storage_path) / "SKILL.md").is_file():
                skill_md_preview = (Path(ver.storage_path) / "SKILL.md").read_text(
                    encoding="utf-8", errors="ignore"
                )[:8000]
                break
        if skill_md_preview is None:
            for inst in installations:
                p = Path(inst.destination_path) / "SKILL.md"
                if p.is_file():
                    skill_md_preview = p.read_text(encoding="utf-8", errors="ignore")[:8000]
                    break

        return {
            "skill": skill.to_dict(),
            "versions": [v.to_dict() for v in versions],
            "security_reviews": [r.to_dict() for r in reviews],
            "installations": [i.to_dict() for i in installations],
            "evaluations": [e.to_dict() for e in evaluations],
            "latest_update_check": updates[0].to_dict() if updates else None,
            "skill_md_preview": skill_md_preview,
        }

    # ── Ingestion & Import ───────────────────────────────────────────────────

    def import_local_directory(
        self,
        package_dir: Path | str,
        *,
        skill_id: Optional[str] = None,
        actor: str = "user",
    ) -> Dict[str, Any]:
        skill, ver, rev = self.distributor.ingest_directory(
            Path(package_dir),
            skill_id=skill_id,
            source_type="local",
            source_location=str(Path(package_dir).expanduser().resolve()),
            materialize=True,
            run_security_scan=True,
            actor=actor,
        )
        return {
            "skill": skill.to_dict(),
            "version": ver.to_dict(),
            "security_review": rev.to_dict() if rev else None,
        }

    def import_zip(
        self,
        zip_bytes: bytes,
        *,
        filename: str = "skill.zip",
        skill_id: Optional[str] = None,
        actor: str = "user",
    ) -> Dict[str, Any]:
        skill, ver, rev = self.distributor.import_zip_bytes(
            zip_bytes, filename=filename, skill_id=skill_id, actor=actor
        )
        return {
            "skill": skill.to_dict(),
            "version": ver.to_dict(),
            "security_review": rev.to_dict() if rev else None,
        }

    # ── Security Scanning & Trust Decisions ──────────────────────────────────

    def scan_skill(
        self,
        *,
        skill_id: Optional[str] = None,
        package_path: Optional[Path | str] = None,
        actor: str = "user",
    ) -> Dict[str, Any]:
        target_dir: Optional[Path] = None
        expected_sha: Optional[str] = None
        resolved_skill_id = skill_id

        if package_path:
            target_dir = Path(package_path).expanduser().resolve()
            if not resolved_skill_id:
                resolved_skill_id = target_dir.name.lower()
        elif skill_id:
            ver = self.repo.get_latest_version(skill_id)
            if ver and ver.storage_path and Path(ver.storage_path).is_dir():
                target_dir = Path(ver.storage_path)
                expected_sha = ver.sha256
            else:
                for inst in self.repo.list_installations(skill_id=skill_id):
                    if Path(inst.destination_path).is_dir():
                        target_dir = Path(inst.destination_path)
                        expected_sha = inst.installed_sha256
                        break
        if target_dir is None or not resolved_skill_id:
            raise FileNotFoundError(
                f"Unable to locate package files for static scan (skill_id={skill_id!r}, path={package_path!r})."
            )

        review, report_meta = self.scanner.scan_package(
            target_dir, skill_id=resolved_skill_id, expected_sha256=expected_sha
        )
        # Ensure skill exists in registry before saving foreign-key review
        if self.repo.get_skill(resolved_skill_id) is None:
            self.distributor.ingest_directory(
                target_dir,
                skill_id=resolved_skill_id,
                source_type="local",
                materialize=False,
                run_security_scan=False,
                actor=actor,
            )
        saved = self.repo.record_security_review(review, update_skill_trust=True)
        self.repo.log_operation(
            operation="security_scan",
            actor=actor,
            status="success",
            summary=f"Scanned {resolved_skill_id}@{saved.version_sha256[:12]}: severity={saved.severity}",
            skill_id=resolved_skill_id,
            details={"findings_count": len(saved.findings), "severity": saved.severity},
        )
        return {"review": saved.to_dict(), "report": report_meta}

    def set_trust_decision(
        self,
        *,
        skill_id: str,
        version_sha256: str,
        decision: str,
        reviewer: str = "owner",
        notes: str = "",
    ) -> SecurityReviewRecord:
        return self.repo.set_trust_decision(
            skill_id=skill_id,
            version_sha256=version_sha256,
            decision=decision,
            reviewer=reviewer,
            notes=notes,
        )

    # ── Distribution, Agents, Rollback, Verification ─────────────────────────

    def plan_install(
        self,
        *,
        skill_id: str,
        agent_ids: Sequence[str],
        version_sha256: Optional[str] = None,
        adopt_existing: bool = False,
    ) -> List[InstallPlan]:
        return self.distributor.plan_install(
            skill_id=skill_id,
            agent_ids=agent_ids,
            version_sha256=version_sha256,
            adopt_existing=adopt_existing,
        )

    def apply_install(
        self,
        *,
        skill_id: str,
        agent_ids: Sequence[str],
        version_sha256: Optional[str] = None,
        adopt_existing: bool = False,
        allow_unreviewed: bool = False,
        actor: str = "user",
    ) -> Dict[str, Any]:
        plans = self.plan_install(
            skill_id=skill_id,
            agent_ids=agent_ids,
            version_sha256=version_sha256,
            adopt_existing=adopt_existing,
        )
        results = self.distributor.apply_plans(
            plans, actor=actor, allow_unreviewed=allow_unreviewed
        )
        return {
            "plans": [p.to_dict() for p in plans],
            "results": results,
        }

    def rollback_installation(self, installation_id: str, *, actor: str = "user") -> Dict[str, Any]:
        return self.distributor.rollback_installation(installation_id, actor=actor)

    def verify_installations(self, *, agent_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return self.distributor.verify_installations(agent_id=agent_id)

    def sync_agents(
        self,
        *,
        agent_ids: Optional[Sequence[str]] = None,
        dry_run: bool = True,
        allow_unreviewed: bool = False,
        actor: str = "user",
    ) -> Dict[str, Any]:
        return self.distributor.sync_managed_skills(
            agent_ids=agent_ids,
            dry_run=dry_run,
            allow_unreviewed=allow_unreviewed,
            actor=actor,
        )

    # ── Recommendations, Evaluations, Updates, Ecosystem ─────────────────────

    def recommend(
        self,
        *,
        project_id: Optional[str] = None,
        languages: Optional[Sequence[str]] = None,
        frameworks: Optional[Sequence[str]] = None,
        dependencies: Optional[Sequence[str]] = None,
        folders: Optional[Sequence[str]] = None,
        task_text: str = "",
        target_agent: Optional[str] = None,
        installed_skill_ids: Optional[Sequence[str]] = None,
        limit: int = 12,
        persist: bool = True,
    ) -> Dict[str, Any]:
        ctx = ProjectContextInput(
            project_id=project_id,
            languages=list(languages or []),
            frameworks=list(frameworks or []),
            dependencies=list(dependencies or []),
            folders=list(folders or []),
            task_text=task_text,
            target_agent=target_agent,
            installed_skill_ids=list(installed_skill_ids) if installed_skill_ids is not None else None,
        )
        return self.recommender.recommend(ctx, limit=limit, persist=persist)

    def run_evaluation(
        self,
        *,
        skill_id: str,
        version_sha256: Optional[str] = None,
        alternative_skill_id: Optional[str] = None,
        fixture_name: Optional[str] = None,
        custom_prompts: Optional[Sequence[str]] = None,
        mode: str = "deterministic_static",
        model: str = "deterministic-local-harness",
        provider: str = "local-static-evaluator",
        ollama_url: str = "http://127.0.0.1:11434",
        byok_base_url: Optional[str] = None,
        byok_api_key: Optional[str] = None,
        allow_paid: bool = False,
        actor: str = "user",
    ) -> EvaluationRecord:
        if mode in {"live_ollama", "live_byok"}:
            resolved_model = (
                "qwen3:4b-instruct-2507-q4_K_M"
                if model == "deterministic-local-harness"
                else model
            )
            return self.evaluator.run_live_evaluation(
                skill_id=skill_id,
                version_sha256=version_sha256,
                fixture_name=fixture_name or "live_python_safety",
                mode=mode,
                model=resolved_model,
                ollama_url=ollama_url,
                byok_base_url=byok_base_url,
                byok_api_key=byok_api_key,
                allow_paid=allow_paid,
                actor=actor,
            )
        return self.evaluator.run_evaluation(
            skill_id=skill_id,
            version_sha256=version_sha256,
            alternative_skill_id=alternative_skill_id,
            fixture_name=fixture_name,
            custom_prompts=custom_prompts,
            model=model,
            provider=provider,
            actor=actor,
        )

    def check_updates(
        self, *, skill_ids: Optional[Sequence[str]] = None, actor: str = "user"
    ) -> List[UpdateCheckRecord]:
        return self.updates.check_updates(skill_ids=skill_ids, actor=actor)

    def get_ecosystem_health(self) -> Dict[str, Any]:
        return self.updates.get_ecosystem_health()

    def create_backup(self, *, label: Optional[str] = None, actor: str = "user") -> Dict[str, Any]:
        return self.updates.create_backup(label=label, actor=actor)

    def restore_backup(self, backup_path: Path | str, *, actor: str = "user") -> Dict[str, Any]:
        return self.updates.restore_backup(Path(backup_path), actor=actor)
