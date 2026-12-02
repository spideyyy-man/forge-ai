"""Normalized, versioned domain models for Global Skill Intelligence."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


TRUST_STATES = ("unreviewed", "reviewed", "rejected", "stale_review", "blocked")
OWNERSHIP_STATES = ("managed", "adopted", "unmanaged")
SOURCE_TYPES = ("local", "git", "skills_sh", "forge_zip", "marketplace")
RECOMMENDATION_OUTCOMES = (
    "recommend",
    "already_installed",
    "duplicate",
    "not_relevant",
    "incompatible",
    "review_required",
    "insufficient_evidence",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class SkillRecord:
    skill_id: str
    name: str
    description: str = ""
    category: str = "general"
    latest_version: Optional[str] = None
    latest_sha256: Optional[str] = None
    trust_status: str = "unreviewed"
    source_type: str = "local"
    source_location: str = ""
    license: str = "unknown"
    compatibility: List[str] = field(default_factory=list)
    required_tools: List[str] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SkillVersionRecord:
    version_id: str
    skill_id: str
    sha256: str
    revision: int = 1
    declared_version: Optional[str] = None
    source_commit: Optional[str] = None
    source_id: Optional[str] = None
    storage_path: Optional[str] = None
    file_count: int = 0
    total_bytes: int = 0
    has_scripts: bool = False
    license: str = "unknown"
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SourceRecord:
    source_id: str
    source_type: str
    name: str
    location: str
    last_synced_at: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SecurityFinding:
    code: str
    severity: str  # info | low | medium | high | critical
    message: str
    path: Optional[str] = None
    line: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SecurityReviewRecord:
    review_id: str
    skill_id: str
    version_sha256: str
    trust_status: str = "unreviewed"
    severity: str = "clean"
    findings: List[Dict[str, Any]] = field(default_factory=list)
    script_inventory: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)
    network_references: List[str] = field(default_factory=list)
    report_path: Optional[str] = None
    reviewer: str = "static-scanner"
    notes: str = ""
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AgentRecord:
    agent_id: str
    display_name: str
    detected: bool
    root_path: str
    capabilities: Dict[str, Any] = field(default_factory=dict)
    last_checked_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class InstallationRecord:
    installation_id: str
    skill_id: str
    agent_id: str
    destination_path: str
    ownership: str = "unmanaged"  # managed | adopted | unmanaged
    installed_version: Optional[str] = None
    installed_sha256: Optional[str] = None
    is_symlink: bool = False
    backup_path: Optional[str] = None
    verified: bool = False
    status: str = "installed"
    installed_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class InstallPlan:
    skill_id: str
    version_sha256: str
    declared_version: Optional[str]
    agent_id: str
    destination_path: str
    source_storage_path: str
    ownership: str
    action: str  # install | update | adopt | skip | blocked
    conflict: Optional[str] = None
    existing_files: List[str] = field(default_factory=list)
    backup_required: bool = False
    intended_changes: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CollectionRecord:
    collection_id: str
    name: str
    description: str
    scope: str = "global"  # global | project | agent
    skill_ids: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RecommendationRecord:
    recommendation_id: str
    skill_id: str
    outcome: str
    score: float
    reasons: List[str] = field(default_factory=list)
    project_id: Optional[str] = None
    task_text: Optional[str] = None
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EvaluationCaseRecord:
    case_id: str
    evaluation_id: str
    variant: str  # baseline | with_skill | alternative
    task_prompt: str
    success: bool
    patch_correct: bool = False
    regression: bool = False
    tool_calls_valid: bool = True
    activation_precision: float = 0.0
    activation_recall: float = 0.0
    context_bytes: int = 0
    latency_ms: float = 0.0
    token_count: int = 0
    human_interventions: int = 0
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EvaluationRecord:
    evaluation_id: str
    skill_id: str
    version_sha256: str
    model: str
    provider: str
    fixture_name: str
    status: str = "completed"
    sample_size: int = 0
    metrics: Dict[str, Any] = field(default_factory=dict)
    limitations: List[str] = field(default_factory=list)
    cases: List[EvaluationCaseRecord] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now_iso)
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["cases"] = [c.to_dict() for c in self.cases]
        return d


@dataclass
class UpdateCheckRecord:
    check_id: str
    skill_id: str
    installed_sha256: Optional[str]
    latest_sha256: Optional[str]
    installed_version: Optional[str]
    latest_version: Optional[str]
    update_available: bool
    changed_files: List[str] = field(default_factory=list)
    compatibility_changed: bool = False
    review_invalidated: bool = False
    checked_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class OperationLogRecord:
    log_id: str
    operation: str
    actor: str
    status: str
    summary: str
    skill_id: Optional[str] = None
    agent_id: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
