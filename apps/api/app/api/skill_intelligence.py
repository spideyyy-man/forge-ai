"""Versioned Global Skill Intelligence API (/v1/* and /api/v1/*).

Preserves 100% compatibility with legacy /api/skills/* runtime endpoints while
exposing the standalone Global Skill Intelligence Core to Forge Web and external clients.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# Ensure standalone package is importable even if not pip-installed in a dev shell.
_PKG_SRC = Path(__file__).resolve().parents[4] / "packages" / "skill-intelligence" / "src"
if _PKG_SRC.is_dir() and str(_PKG_SRC) not in sys.path:
    sys.path.insert(0, str(_PKG_SRC))

from skill_intelligence.adapters.agents import list_adapter_ids
from skill_intelligence.service import SkillIntelligenceService

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.project import Project
from app.models.user import User
from app.skills import runtime as legacy_skill_runtime
from app.skills.runtime import enabled_skill_ids


_READ_ONLY_POSTS = ("/discovery/search", "/installations/plan", "/recommendations")


async def require_host_operator(request: Request, current_user: User = Depends(get_current_user)) -> None:
    """Writes here read server paths and change skills shared by every user; there is no admin role."""
    if request.method == "GET" or request.url.path.endswith(_READ_ONLY_POSTS):
        return
    if not settings.host_operations_allowed:
        raise HTTPException(status_code=403, detail="Host skill operations are disabled on this server.")


router = APIRouter(dependencies=[Depends(require_host_operator)])


def get_skill_intelligence_service() -> SkillIntelligenceService:
    """Resolve SkillIntelligenceService honoring FORGE_SKILL_INTEL_HOME."""
    return SkillIntelligenceService()


# ── Pydantic Request Contracts ───────────────────────────────────────────────


class DiscoverySearchRequest(BaseModel):
    query: str = Field(default="", max_length=200)
    sources: List[Literal["local", "skills_sh"]] = Field(default_factory=lambda: ["local", "skills_sh"])
    use_cache: bool = True


class DiscoveryScanRequest(BaseModel):
    extra_roots: List[str] = Field(default_factory=list, max_length=10)
    materialize_vault: bool = False
    run_security_scan: bool = False


class SkillImportRequest(BaseModel):
    source_type: Literal["local", "git"] = "local"
    source_location: str = Field(..., min_length=1, max_length=1024)
    skill_id: Optional[str] = Field(default=None, max_length=80)


class SecurityScanRequest(BaseModel):
    skill_id: Optional[str] = Field(default=None, max_length=80)
    package_path: Optional[str] = Field(default=None, max_length=1024)


class TrustDecisionRequest(BaseModel):
    skill_id: str = Field(..., min_length=1, max_length=80)
    version_sha256: str = Field(..., min_length=16, max_length=128)
    decision: Literal["reviewed", "rejected", "blocked", "unreviewed"]
    notes: str = Field(default="", max_length=1000)


class InstallPlanRequest(BaseModel):
    skill_id: str = Field(..., min_length=1, max_length=80)
    agent_ids: List[str] = Field(..., min_length=1, max_length=10)
    version_sha256: Optional[str] = Field(default=None, max_length=128)
    adopt_existing: bool = False


class InstallApplyRequest(InstallPlanRequest):
    allow_unreviewed: bool = False


class RollbackRequest(BaseModel):
    installation_id: str = Field(..., min_length=1, max_length=200)


class SyncRequest(BaseModel):
    agent_ids: Optional[List[str]] = Field(default=None, max_length=10)
    dry_run: bool = True
    allow_unreviewed: bool = False


class UpdateCheckRequest(BaseModel):
    skill_ids: Optional[List[str]] = Field(default=None, max_length=200)


class RecommendationRequest(BaseModel):
    project_id: Optional[UUID] = None
    languages: List[str] = Field(default_factory=list, max_length=30)
    frameworks: List[str] = Field(default_factory=list, max_length=30)
    dependencies: List[str] = Field(default_factory=list, max_length=100)
    folders: List[str] = Field(default_factory=list, max_length=50)
    task_text: str = Field(default="", max_length=2000)
    target_agent: Optional[str] = Field(default=None, max_length=40)
    limit: int = Field(default=12, ge=1, le=50)


class EvaluationRequest(BaseModel):
    skill_id: str = Field(..., min_length=1, max_length=80)
    version_sha256: Optional[str] = Field(default=None, max_length=128)
    alternative_skill_id: Optional[str] = Field(default=None, max_length=80)
    fixture_name: Optional[str] = Field(default=None, max_length=80)
    custom_prompts: List[str] = Field(default_factory=list, max_length=10)
    mode: Literal["deterministic_static", "live_ollama"] = "deterministic_static"
    model: Optional[str] = Field(default=None, max_length=120)


class CollectionUpsertRequest(BaseModel):
    collection_id: Optional[str] = Field(default=None, max_length=80)
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    scope: Literal["global", "project", "agent"] = "global"
    skill_ids: List[str] = Field(default_factory=list, max_length=200)


class BackupCreateRequest(BaseModel):
    label: str = Field(default="api", max_length=32)


def _validate_agent_ids(agent_ids: Optional[List[str]]) -> None:
    if not agent_ids:
        return
    valid = set(list_adapter_ids())
    invalid = [a for a in agent_ids if a not in valid]
    if invalid:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported agent_id(s): {', '.join(invalid)}. Valid: {', '.join(sorted(valid))}",
        )


# ── Overview & Operations ────────────────────────────────────────────────────


@router.get("/overview")
async def get_overview(
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    return await asyncio.to_thread(svc.get_overview)


@router.get("/operations")
async def list_operations(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    logs = await asyncio.to_thread(svc.repo.list_operation_logs, limit=limit)
    return {"operations": [op.to_dict() for op in logs]}


# ── Skills Library & Import ──────────────────────────────────────────────────


@router.get("/skills")
async def list_skills(
    search: Optional[str] = Query(default=None, max_length=120),
    category: Optional[str] = Query(default=None, max_length=40),
    trust_status: Optional[str] = Query(default=None, max_length=32),
    source_type: Optional[str] = Query(default=None, max_length=32),
    agent_id: Optional[str] = Query(default=None, max_length=32),
    installed_only: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    def _query() -> Dict[str, Any]:
        skills = svc.list_skills(
            search=search,
            category=category,
            trust_status=trust_status,
            source_type=source_type,
            agent_id=agent_id,
            installed_only=installed_only,
            limit=limit,
            offset=offset,
        )
        all_insts = svc.repo.list_installations()
        by_skill: Dict[str, List[Dict[str, Any]]] = {}
        for inst in all_insts:
            by_skill.setdefault(inst.skill_id, []).append(
                {
                    "installation_id": inst.installation_id,
                    "agent_id": inst.agent_id,
                    "ownership": inst.ownership,
                    "installed_sha256": inst.installed_sha256,
                    "verified": inst.verified,
                    "status": inst.status,
                }
            )
        enriched = []
        for s in skills:
            d = s.to_dict()
            d["installations"] = by_skill.get(s.skill_id, [])
            enriched.append(d)
        return {"total": len(enriched), "skills": enriched}

    return await asyncio.to_thread(_query)


@router.get("/skills/{skill_id}")
async def inspect_skill(
    skill_id: str,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    detail = await asyncio.to_thread(svc.inspect_skill, skill_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
    return detail


@router.post("/skills/import")
async def import_skill_source(
    payload: SkillImportRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    actor = f"user:{current_user.email}"
    try:
        if payload.source_type == "local":
            return await asyncio.to_thread(
                svc.import_local_directory,
                payload.source_location,
                skill_id=payload.skill_id,
                actor=actor,
            )
        return await asyncio.to_thread(
            svc.discover_git,
            payload.source_location,
            materialize=True,
            run_security_scan=True,
            actor=actor,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/skills/import/zip")
async def import_skill_zip(
    file: UploadFile = File(...),
    skill_id: Optional[str] = Form(default=None),
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    raw = await file.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="ZIP upload exceeds 2 MiB limit.")
    try:
        return await asyncio.to_thread(
            svc.import_zip,
            raw,
            filename=file.filename or "skill.zip",
            skill_id=skill_id,
            actor=f"user:{current_user.email}",
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ── Discovery & Search ───────────────────────────────────────────────────────


@router.post("/discovery/scan")
async def run_local_discovery(
    payload: DiscoveryScanRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    extra = [Path(p) for p in payload.extra_roots if p.strip()]
    return await asyncio.to_thread(
        svc.discover_local,
        extra_roots=extra,
        materialize_vault=payload.materialize_vault,
        run_security_scan=payload.run_security_scan,
        actor=f"user:{current_user.email}",
    )


@router.post("/discovery/search")
async def search_discovery(
    payload: DiscoverySearchRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    return await asyncio.to_thread(
        svc.search,
        payload.query,
        sources=payload.sources,
        use_cache=payload.use_cache,
    )


# ── Security Center ──────────────────────────────────────────────────────────


@router.post("/security/scan")
async def run_security_scan(
    payload: SecurityScanRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    if not payload.skill_id and not payload.package_path:
        raise HTTPException(status_code=422, detail="Provide either skill_id or package_path.")
    try:
        return await asyncio.to_thread(
            svc.scan_skill,
            skill_id=payload.skill_id,
            package_path=payload.package_path,
            actor=f"user:{current_user.email}",
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/security/reports")
async def list_security_reports(
    skill_id: Optional[str] = Query(default=None, max_length=80),
    severity: Optional[str] = Query(default=None, max_length=24),
    limit: int = Query(default=100, ge=1, le=300),
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    reviews = await asyncio.to_thread(
        svc.repo.list_security_reviews, skill_id=skill_id, severity=severity, limit=limit
    )
    return {"total": len(reviews), "reports": [r.to_dict() for r in reviews]}


@router.post("/security/review")
async def record_trust_decision(
    payload: TrustDecisionRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    try:
        rec = await asyncio.to_thread(
            svc.set_trust_decision,
            skill_id=payload.skill_id,
            version_sha256=payload.version_sha256,
            decision=payload.decision,
            reviewer=current_user.email,
            notes=payload.notes,
        )
        return {"review": rec.to_dict()}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ── Agents & Distribution ────────────────────────────────────────────────────


@router.get("/agents")
async def list_agents(
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    def _fetch() -> Dict[str, Any]:
        agents = svc.refresh_agents()
        insts = svc.repo.list_installations()
        counts: Dict[str, Dict[str, int]] = {}
        for i in insts:
            bucket = counts.setdefault(i.agent_id, {"total": 0, "managed": 0, "adopted": 0, "unmanaged": 0})
            bucket["total"] += 1
            if i.ownership in bucket:
                bucket[i.ownership] += 1
        enriched = []
        for a in agents:
            d = a.to_dict()
            d["installation_counts"] = counts.get(
                a.agent_id, {"total": 0, "managed": 0, "adopted": 0, "unmanaged": 0}
            )
            enriched.append(d)
        return {"agents": enriched}

    return await asyncio.to_thread(_fetch)


@router.get("/divergence")
async def get_unified_divergence(
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    return await asyncio.to_thread(svc.repo.detect_duplicates_and_divergence)


@router.get("/installations")
async def list_installations(
    agent_id: Optional[str] = Query(default=None, max_length=32),
    skill_id: Optional[str] = Query(default=None, max_length=80),
    ownership: Optional[str] = Query(default=None, max_length=24),
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    def _fetch() -> Dict[str, Any]:
        insts = svc.repo.list_installations(
            agent_id=agent_id, skill_id=skill_id, ownership=ownership
        )
        duplicates = svc.repo.detect_duplicates_and_divergence()
        return {
            "total": len(insts),
            "installations": [i.to_dict() for i in insts],
            "duplicates": {
                "duplicated_count": duplicates["duplicated_count"],
                "divergent_count": duplicates["divergent_count"],
                "divergent": duplicates["divergent"][:50],
                "logical_skills_count": duplicates["logical_skills_count"],
                "immutable_versions_count": duplicates["immutable_versions_count"],
                "multi_version_skills_count": duplicates["multi_version_skills_count"],
                "agent_installations_count": duplicates["agent_installations_count"],
                "unmanaged_installations_count": duplicates["unmanaged_installations_count"],
                "source_root_copies_count": duplicates["source_root_copies_count"],
                "agent_duplicated_count": duplicates["agent_duplicated_count"],
                "agent_divergent_count": duplicates["agent_divergent_count"],
                "cross_root_duplicated_count": duplicates["cross_root_duplicated_count"],
                "cross_root_divergent_count": duplicates["cross_root_divergent_count"],
                "cross_root_divergent": duplicates["cross_root_divergent"][:50],
            },
        }

    return await asyncio.to_thread(_fetch)


@router.post("/installations/plan")
async def plan_installation(
    payload: InstallPlanRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    _validate_agent_ids(payload.agent_ids)
    try:
        plans = await asyncio.to_thread(
            svc.plan_install,
            skill_id=payload.skill_id,
            agent_ids=payload.agent_ids,
            version_sha256=payload.version_sha256,
            adopt_existing=payload.adopt_existing,
        )
        return {"plans": [p.to_dict() for p in plans]}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/installations/apply")
async def apply_installation(
    payload: InstallApplyRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    _validate_agent_ids(payload.agent_ids)
    try:
        res = await asyncio.to_thread(
            svc.apply_install,
            skill_id=payload.skill_id,
            agent_ids=payload.agent_ids,
            version_sha256=payload.version_sha256,
            adopt_existing=payload.adopt_existing,
            allow_unreviewed=payload.allow_unreviewed,
            actor=f"user:{current_user.email}",
        )
        legacy_skill_runtime._DISCOVERY_CACHE.clear()
        return res
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/installations/rollback")
async def rollback_installation(
    payload: RollbackRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    try:
        res = await asyncio.to_thread(
            svc.rollback_installation,
            payload.installation_id,
            actor=f"user:{current_user.email}",
        )
        legacy_skill_runtime._DISCOVERY_CACHE.clear()
        return res
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/installations/verify")
async def verify_installations(
    agent_id: Optional[str] = Query(default=None, max_length=32),
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    if agent_id:
        _validate_agent_ids([agent_id])
    report = await asyncio.to_thread(svc.verify_installations, agent_id=agent_id)
    return {"total": len(report), "results": report}


@router.post("/installations/sync")
async def sync_installations(
    payload: SyncRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    _validate_agent_ids(payload.agent_ids)
    return await asyncio.to_thread(
        svc.sync_agents,
        agent_ids=payload.agent_ids,
        dry_run=payload.dry_run,
        allow_unreviewed=payload.allow_unreviewed,
        actor=f"user:{current_user.email}",
    )


# ── Updates & Ecosystem ──────────────────────────────────────────────────────


@router.post("/updates/check")
async def check_updates(
    payload: UpdateCheckRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    checks = await asyncio.to_thread(
        svc.check_updates,
        skill_ids=payload.skill_ids,
        actor=f"user:{current_user.email}",
    )
    return {
        "checked": len(checks),
        "updates_available": sum(1 for c in checks if c.update_available),
        "updates": [c.to_dict() for c in checks],
    }


@router.get("/updates")
async def list_updates(
    only_available: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    def _fetch() -> Dict[str, Any]:
        checks = svc.repo.list_update_checks(only_available=only_available)
        health = svc.get_ecosystem_health()
        return {
            "total": len(checks),
            "updates": [c.to_dict() for c in checks],
            "ecosystem_health": health,
        }

    return await asyncio.to_thread(_fetch)


# ── Recommendations (Project Map Integrated) ─────────────────────────────────


@router.post("/recommendations")
async def generate_recommendations(
    payload: RecommendationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    if payload.target_agent:
        _validate_agent_ids([payload.target_agent])

    languages = list(payload.languages)
    frameworks = list(payload.frameworks)
    dependencies = list(payload.dependencies)
    folders = list(payload.folders)
    installed_ids: Optional[List[str]] = None

    if payload.project_id is not None:
        res = await db.execute(
            select(Project).where(
                Project.id == payload.project_id, Project.user_id == current_user.id
            )
        )
        project = res.scalar_one_or_none()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        if isinstance(project.detected_languages, list):
            languages.extend(str(x) for x in project.detected_languages)
        if isinstance(project.detected_frameworks, list):
            frameworks.extend(str(x) for x in project.detected_frameworks)
        proj_settings = project.settings if isinstance(project.settings, dict) else {}
        installed_ids = enabled_skill_ids(proj_settings)
        # Extract any persisted Project Map metadata if available
        pmap = proj_settings.get("project_map") if isinstance(proj_settings.get("project_map"), dict) else {}
        if isinstance(pmap.get("dependencies"), list):
            dependencies.extend(str(x) for x in pmap["dependencies"][:100])
        if isinstance(pmap.get("top_directories"), list):
            folders.extend(str(x) for x in pmap["top_directories"][:50])

    return await asyncio.to_thread(
        svc.recommend,
        project_id=str(payload.project_id) if payload.project_id else None,
        languages=languages,
        frameworks=frameworks,
        dependencies=dependencies,
        folders=folders,
        task_text=payload.task_text,
        target_agent=payload.target_agent,
        installed_skill_ids=installed_ids,
        limit=payload.limit,
    )


# ── Evaluations ──────────────────────────────────────────────────────────────


@router.get("/evaluations/fixtures")
async def list_evaluation_fixtures(
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    return {"fixtures": svc.evaluator.list_fixtures()}


@router.post("/evaluations")
async def run_evaluation(
    payload: EvaluationRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    try:
        ev = await asyncio.to_thread(
            svc.run_evaluation,
            skill_id=payload.skill_id,
            version_sha256=payload.version_sha256,
            alternative_skill_id=payload.alternative_skill_id,
            fixture_name=payload.fixture_name,
            custom_prompts=payload.custom_prompts,
            mode=payload.mode,
            model=payload.model or (
                "qwen3:4b-instruct-2507-q4_K_M"
                if payload.mode == "live_ollama"
                else "deterministic-local-harness"
            ),
            actor=f"user:{current_user.email}",
        )
        return {"evaluation": ev.to_dict()}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/evaluations")
async def list_evaluations(
    skill_id: Optional[str] = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    evals = await asyncio.to_thread(svc.repo.list_evaluations, skill_id=skill_id, limit=limit)
    return {"total": len(evals), "evaluations": [e.to_dict() for e in evals]}


@router.get("/evaluations/{evaluation_id}")
async def get_evaluation(
    evaluation_id: str,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    ev = await asyncio.to_thread(svc.repo.get_evaluation, evaluation_id)
    if ev is None:
        raise HTTPException(status_code=404, detail=f"Evaluation '{evaluation_id}' not found")
    return {"evaluation": ev.to_dict()}


# ── Collections & Backups ────────────────────────────────────────────────────


@router.get("/collections")
async def list_collections(
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    cols = await asyncio.to_thread(svc.repo.list_collections)
    return {"collections": [c.to_dict() for c in cols]}


@router.post("/collections")
async def upsert_collection(
    payload: CollectionUpsertRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    rec = await asyncio.to_thread(
        svc.updates.import_collection,
        payload.model_dump(),
        actor=f"user:{current_user.email}",
    )
    return {"collection": rec.to_dict()}


@router.get("/collections/{collection_id}/export")
async def export_collection(
    collection_id: str,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    try:
        return await asyncio.to_thread(svc.updates.export_collection, collection_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/backups")
async def create_backup(
    payload: BackupCreateRequest,
    current_user: User = Depends(get_current_user),
    svc: SkillIntelligenceService = Depends(get_skill_intelligence_service),
):
    return await asyncio.to_thread(
        svc.create_backup, label=payload.label, actor=f"user:{current_user.email}"
    )
