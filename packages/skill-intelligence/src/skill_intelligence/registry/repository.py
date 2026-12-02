"""Normalized SQLite repository for all 12 Global Skill Intelligence entities."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from skill_intelligence.core.models import (
    AgentRecord,
    CollectionRecord,
    EvaluationCaseRecord,
    EvaluationRecord,
    InstallationRecord,
    OWNERSHIP_STATES,
    OperationLogRecord,
    RecommendationRecord,
    SecurityReviewRecord,
    SkillRecord,
    SkillVersionRecord,
    SourceRecord,
    TRUST_STATES,
    UpdateCheckRecord,
    utc_now_iso,
)
from skill_intelligence.storage.database import SkillDatabase


DEFAULT_COLLECTIONS: Tuple[Dict[str, Any], ...] = (
    {
        "collection_id": "full-stack-engineering",
        "name": "Full Stack Engineering",
        "description": "End-to-end web engineering skills across React, backend APIs, databases, and testing.",
        "scope": "global",
        "skill_ids": [
            "vercel-react-best-practices",
            "python-fastapi-development",
            "web-design-guidelines",
            "playwright-best-practices",
        ],
        "metadata": {"curated": True, "categories": ["frontend", "backend", "database", "testing"]},
    },
    {
        "collection_id": "react-development",
        "name": "React Development",
        "description": "React, Next.js performance optimization, accessibility, and modern frontend craft.",
        "scope": "global",
        "skill_ids": ["vercel-react-best-practices", "web-design-guidelines", "frontend-design"],
        "metadata": {"curated": True, "categories": ["frontend"]},
    },
    {
        "collection_id": "python-backend",
        "name": "Python Backend",
        "description": "Typed async Python services, FastAPI patterns, Pydantic validation, and API reliability.",
        "scope": "global",
        "skill_ids": ["python-fastapi-development", "llm-security"],
        "metadata": {"curated": True, "categories": ["backend", "security"]},
    },
    {
        "collection_id": "security-engineering",
        "name": "Security Engineering",
        "description": "LLM safety, prompt-injection defense, authentication, and secure coding reviews.",
        "scope": "global",
        "skill_ids": ["llm-security"],
        "metadata": {"curated": True, "categories": ["security"]},
    },
    {
        "collection_id": "browser-testing",
        "name": "Browser Testing",
        "description": "Automated browser inspection, Playwright reliability, and end-to-end verification.",
        "scope": "global",
        "skill_ids": ["playwright-best-practices", "agent-browser"],
        "metadata": {"curated": True, "categories": ["testing"]},
    },
    {
        "collection_id": "agentic-ai",
        "name": "Agentic AI",
        "description": "Skill discovery, AI agent architectures, safe tool execution, and guardrails.",
        "scope": "global",
        "skill_ids": ["find-skills", "llm-security", "agent-browser"],
        "metadata": {"curated": True, "categories": ["agentic", "security"]},
    },
    {
        "collection_id": "ui-ux-design",
        "name": "UI/UX Design",
        "description": "Visual hierarchy, typography, accessibility guidelines, and UX heuristic audits.",
        "scope": "global",
        "skill_ids": ["frontend-design", "refactoring-ui", "ux-heuristics", "web-design-guidelines"],
        "metadata": {"curated": True, "categories": ["design", "frontend"]},
    },
    {
        "collection_id": "database-engineering",
        "name": "Database Engineering",
        "description": "Schema normalization, Postgres/SQLite best practices, migrations, and query tuning.",
        "scope": "global",
        "skill_ids": ["supabase-postgres-best-practices"],
        "metadata": {"curated": True, "categories": ["database"]},
    },
)


def _loads_list(raw: Optional[str]) -> List[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _loads_dict(raw: Optional[str]) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


class SkillRepository:
    """Data-access layer for the Global Skill Intelligence SQLite registry."""

    def __init__(self, db: SkillDatabase):
        self.db = db

    # ── Sources ──────────────────────────────────────────────────────────────

    def upsert_source(self, source: SourceRecord) -> SourceRecord:
        now = utc_now_iso()
        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT source_id, created_at FROM sources WHERE source_type = ? AND location = ?",
                (source.source_type, source.location),
            ).fetchone()
            if existing:
                source.source_id = existing["source_id"]
                source.created_at = existing["created_at"]
                conn.execute(
                    """
                    UPDATE sources
                    SET name = ?, last_synced_at = ?, metadata_json = ?
                    WHERE source_id = ?
                    """,
                    (
                        source.name,
                        source.last_synced_at or now,
                        json.dumps(source.metadata),
                        source.source_id,
                    ),
                )
            else:
                if not source.source_id:
                    source.source_id = f"src_{uuid.uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO sources (
                        source_id, source_type, name, location, last_synced_at, metadata_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source.source_id,
                        source.source_type,
                        source.name,
                        source.location,
                        source.last_synced_at or now,
                        json.dumps(source.metadata),
                        source.created_at or now,
                    ),
                )
        return source

    def list_sources(self) -> List[SourceRecord]:
        with self.db.transaction() as conn:
            rows = conn.execute("SELECT * FROM sources ORDER BY source_type, name").fetchall()
        return [
            SourceRecord(
                source_id=r["source_id"],
                source_type=r["source_type"],
                name=r["name"],
                location=r["location"],
                last_synced_at=r["last_synced_at"],
                metadata=_loads_dict(r["metadata_json"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    # ── Skills & Immutable Versions ──────────────────────────────────────────

    @staticmethod
    def _row_to_skill(row: Any) -> SkillRecord:
        return SkillRecord(
            skill_id=row["skill_id"],
            name=row["name"],
            description=row["description"],
            category=row["category"],
            latest_version=row["latest_version"],
            latest_sha256=row["latest_sha256"],
            trust_status=row["trust_status"],
            source_type=row["source_type"],
            source_location=row["source_location"],
            license=row["license"],
            compatibility=_loads_list(row["compatibility_json"]),
            required_tools=_loads_list(row["required_tools_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_version(row: Any) -> SkillVersionRecord:
        return SkillVersionRecord(
            version_id=row["version_id"],
            skill_id=row["skill_id"],
            declared_version=row["declared_version"],
            revision=int(row["revision"]),
            sha256=row["sha256"],
            source_commit=row["source_commit"],
            source_id=row["source_id"],
            storage_path=row["storage_path"],
            file_count=int(row["file_count"]),
            total_bytes=int(row["total_bytes"]),
            has_scripts=bool(row["has_scripts"]),
            license=row["license"],
            metadata=_loads_dict(row["metadata_json"]),
            created_at=row["created_at"],
        )

    def upsert_skill(self, skill: SkillRecord) -> SkillRecord:
        now = utc_now_iso()
        trust = skill.trust_status if skill.trust_status in TRUST_STATES else "unreviewed"
        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM skills WHERE skill_id = ?",
                (skill.skill_id,),
            ).fetchone()
            if existing:
                # Preserve existing hash-bound review state unless hash changed or explicitly escalated.
                prev_sha = existing["latest_sha256"]
                prev_trust = existing["trust_status"]
                new_sha = skill.latest_sha256 or prev_sha
                if prev_trust == "reviewed" and new_sha and prev_sha and new_sha != prev_sha:
                    resolved_trust = "stale_review"
                elif prev_trust in {"reviewed", "rejected", "blocked", "stale_review"} and trust == "unreviewed":
                    resolved_trust = prev_trust
                else:
                    resolved_trust = trust

                merged_compat = sorted(
                    set(_loads_list(existing["compatibility_json"])) | set(skill.compatibility)
                )
                merged_tools = sorted(
                    set(_loads_list(existing["required_tools_json"])) | set(skill.required_tools)
                )
                conn.execute(
                    """
                    UPDATE skills
                    SET name = ?,
                        description = ?,
                        category = ?,
                        latest_version = COALESCE(?, latest_version),
                        latest_sha256 = COALESCE(?, latest_sha256),
                        trust_status = ?,
                        source_type = CASE WHEN ? != '' THEN ? ELSE source_type END,
                        source_location = CASE WHEN ? != '' THEN ? ELSE source_location END,
                        license = CASE WHEN ? != 'unknown' THEN ? ELSE license END,
                        compatibility_json = ?,
                        required_tools_json = ?,
                        updated_at = ?
                    WHERE skill_id = ?
                    """,
                    (
                        skill.name or existing["name"],
                        skill.description if skill.description else existing["description"],
                        skill.category if skill.category != "general" else existing["category"],
                        skill.latest_version,
                        new_sha,
                        resolved_trust,
                        skill.source_type,
                        skill.source_type,
                        skill.source_location,
                        skill.source_location,
                        skill.license,
                        skill.license,
                        json.dumps(merged_compat),
                        json.dumps(merged_tools),
                        now,
                        skill.skill_id,
                    ),
                )
                updated = conn.execute(
                    "SELECT * FROM skills WHERE skill_id = ?", (skill.skill_id,)
                ).fetchone()
                return self._row_to_skill(updated)

            conn.execute(
                """
                INSERT INTO skills (
                    skill_id, name, description, category, latest_version, latest_sha256,
                    trust_status, source_type, source_location, license,
                    compatibility_json, required_tools_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    skill.skill_id,
                    skill.name,
                    skill.description,
                    skill.category,
                    skill.latest_version,
                    skill.latest_sha256,
                    trust,
                    skill.source_type,
                    skill.source_location,
                    skill.license or "unknown",
                    json.dumps(sorted(set(skill.compatibility))),
                    json.dumps(sorted(set(skill.required_tools))),
                    skill.created_at or now,
                    now,
                ),
            )
            created = conn.execute(
                "SELECT * FROM skills WHERE skill_id = ?", (skill.skill_id,)
            ).fetchone()
            return self._row_to_skill(created)

    def add_skill_version(
        self,
        version: SkillVersionRecord,
        *,
        set_as_latest: bool = True,
    ) -> Tuple[SkillVersionRecord, bool]:
        """Insert an immutable version record keyed by (skill_id, sha256).

        Returns ``(record, created_new)``. Existing hashes are never overwritten;
        only an empty ``storage_path`` may be backfilled once materialized in the vault.
        """
        now = utc_now_iso()
        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM skill_versions WHERE skill_id = ? AND sha256 = ?",
                (version.skill_id, version.sha256),
            ).fetchone()
            if existing:
                if version.storage_path and not existing["storage_path"]:
                    conn.execute(
                        "UPDATE skill_versions SET storage_path = ? WHERE version_id = ?",
                        (version.storage_path, existing["version_id"]),
                    )
                    existing = conn.execute(
                        "SELECT * FROM skill_versions WHERE version_id = ?",
                        (existing["version_id"],),
                    ).fetchone()
                return self._row_to_version(existing), False

            max_rev_row = conn.execute(
                "SELECT COALESCE(MAX(revision), 0) AS max_rev FROM skill_versions WHERE skill_id = ?",
                (version.skill_id,),
            ).fetchone()
            next_rev = int(max_rev_row["max_rev"]) + 1
            version_id = version.version_id or f"ver_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO skill_versions (
                    version_id, skill_id, declared_version, revision, sha256,
                    source_commit, source_id, storage_path, file_count, total_bytes,
                    has_scripts, license, metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    version_id,
                    version.skill_id,
                    version.declared_version,
                    next_rev,
                    version.sha256,
                    version.source_commit,
                    version.source_id,
                    version.storage_path,
                    int(version.file_count),
                    int(version.total_bytes),
                    1 if version.has_scripts else 0,
                    version.license or "unknown",
                    json.dumps(version.metadata),
                    version.created_at or now,
                ),
            )

            if set_as_latest:
                skill_row = conn.execute(
                    "SELECT latest_sha256, trust_status FROM skills WHERE skill_id = ?",
                    (version.skill_id,),
                ).fetchone()
                if skill_row:
                    new_trust = skill_row["trust_status"]
                    if (
                        skill_row["trust_status"] == "reviewed"
                        and skill_row["latest_sha256"]
                        and skill_row["latest_sha256"] != version.sha256
                    ):
                        new_trust = "stale_review"
                    conn.execute(
                        """
                        UPDATE skills
                        SET latest_version = COALESCE(?, latest_version),
                            latest_sha256 = ?,
                            trust_status = ?,
                            updated_at = ?
                        WHERE skill_id = ?
                        """,
                        (
                            version.declared_version,
                            version.sha256,
                            new_trust,
                            now,
                            version.skill_id,
                        ),
                    )

            row = conn.execute(
                "SELECT * FROM skill_versions WHERE version_id = ?",
                (version_id,),
            ).fetchone()
            return self._row_to_version(row), True

    def get_skill(self, skill_id: str) -> Optional[SkillRecord]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM skills WHERE skill_id = ?", (skill_id,)
            ).fetchone()
        return self._row_to_skill(row) if row else None

    def list_skills(
        self,
        *,
        search: Optional[str] = None,
        category: Optional[str] = None,
        trust_status: Optional[str] = None,
        source_type: Optional[str] = None,
        agent_id: Optional[str] = None,
        installed_only: bool = False,
        limit: int = 200,
        offset: int = 0,
    ) -> List[SkillRecord]:
        clauses: List[str] = []
        params: List[Any] = []
        if search and search.strip():
            like = f"%{search.strip().lower()}%"
            clauses.append(
                "(LOWER(s.skill_id) LIKE ? OR LOWER(s.name) LIKE ? OR LOWER(s.description) LIKE ? OR LOWER(s.category) LIKE ?)"
            )
            params.extend([like, like, like, like])
        if category and category != "all":
            clauses.append("s.category = ?")
            params.append(category)
        if trust_status and trust_status != "all":
            clauses.append("s.trust_status = ?")
            params.append(trust_status)
        if source_type and source_type != "all":
            clauses.append("s.source_type = ?")
            params.append(source_type)
        if agent_id:
            clauses.append(
                "EXISTS (SELECT 1 FROM installations i WHERE i.skill_id = s.skill_id AND i.agent_id = ? AND i.status != 'removed')"
            )
            params.append(agent_id)
        elif installed_only:
            clauses.append(
                "EXISTS (SELECT 1 FROM installations i WHERE i.skill_id = s.skill_id AND i.status != 'removed')"
            )

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT s.*
            FROM skills s
            {where}
            ORDER BY s.name COLLATE NOCASE ASC
            LIMIT ? OFFSET ?
        """
        params.extend([max(1, min(limit, 1000)), max(0, offset)])
        with self.db.transaction() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_skill(r) for r in rows]

    def list_versions(self, skill_id: str) -> List[SkillVersionRecord]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM skill_versions WHERE skill_id = ? ORDER BY revision DESC, created_at DESC",
                (skill_id,),
            ).fetchall()
        return [self._row_to_version(r) for r in rows]

    def get_version_by_sha(self, skill_id: str, sha256: str) -> Optional[SkillVersionRecord]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM skill_versions WHERE skill_id = ? AND sha256 = ?",
                (skill_id, sha256),
            ).fetchone()
        return self._row_to_version(row) if row else None

    def get_latest_version(self, skill_id: str) -> Optional[SkillVersionRecord]:
        with self.db.transaction() as conn:
            skill = conn.execute(
                "SELECT latest_sha256 FROM skills WHERE skill_id = ?", (skill_id,)
            ).fetchone()
            if skill and skill["latest_sha256"]:
                row = conn.execute(
                    "SELECT * FROM skill_versions WHERE skill_id = ? AND sha256 = ?",
                    (skill_id, skill["latest_sha256"]),
                ).fetchone()
                if row:
                    return self._row_to_version(row)
            row = conn.execute(
                "SELECT * FROM skill_versions WHERE skill_id = ? ORDER BY revision DESC LIMIT 1",
                (skill_id,),
            ).fetchone()
        return self._row_to_version(row) if row else None

    # ── Security Reviews & Hash-Bound Trust Decisions ────────────────────────

    @staticmethod
    def _row_to_review(row: Any) -> SecurityReviewRecord:
        return SecurityReviewRecord(
            review_id=row["review_id"],
            skill_id=row["skill_id"],
            version_sha256=row["version_sha256"],
            trust_status=row["trust_status"],
            severity=row["severity"],
            findings=_loads_list(row["findings_json"]),
            script_inventory=_loads_list(row["script_inventory_json"]),
            dependencies=_loads_list(row["dependencies_json"]),
            network_references=_loads_list(row["network_references_json"]),
            report_path=row["report_path"],
            reviewer=row["reviewer"],
            notes=row["notes"],
            created_at=row["created_at"],
        )

    def record_security_review(
        self,
        review: SecurityReviewRecord,
        *,
        update_skill_trust: bool = True,
    ) -> SecurityReviewRecord:
        now = utc_now_iso()
        review_id = review.review_id or f"rev_{uuid.uuid4().hex[:12]}"
        trust = review.trust_status if review.trust_status in TRUST_STATES else "unreviewed"
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO security_reviews (
                    review_id, skill_id, version_sha256, trust_status, severity,
                    findings_json, script_inventory_json, dependencies_json,
                    network_references_json, report_path, reviewer, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    review_id,
                    review.skill_id,
                    review.version_sha256,
                    trust,
                    review.severity,
                    json.dumps(review.findings),
                    json.dumps(review.script_inventory),
                    json.dumps(review.dependencies),
                    json.dumps(review.network_references),
                    review.report_path,
                    review.reviewer,
                    review.notes,
                    review.created_at or now,
                ),
            )
            if update_skill_trust:
                skill = conn.execute(
                    "SELECT latest_sha256, trust_status FROM skills WHERE skill_id = ?",
                    (review.skill_id,),
                ).fetchone()
                if skill and (
                    skill["latest_sha256"] == review.version_sha256
                    or not skill["latest_sha256"]
                ):
                    # Automatic static scan only blocks on critical; otherwise preserve human approval
                    # unless this call is an explicit human review/rejection/block.
                    if review.reviewer == "static-scanner":
                        if trust == "blocked":
                            conn.execute(
                                "UPDATE skills SET trust_status = ?, updated_at = ? WHERE skill_id = ?",
                                ("blocked", now, review.skill_id),
                            )
                    else:
                        conn.execute(
                            "UPDATE skills SET trust_status = ?, updated_at = ? WHERE skill_id = ?",
                            (trust, now, review.skill_id),
                        )
            row = conn.execute(
                "SELECT * FROM security_reviews WHERE review_id = ?", (review_id,)
            ).fetchone()
        return self._row_to_review(row)

    def get_latest_security_review(
        self,
        skill_id: str,
        version_sha256: Optional[str] = None,
    ) -> Optional[SecurityReviewRecord]:
        with self.db.transaction() as conn:
            if version_sha256:
                row = conn.execute(
                    """
                    SELECT * FROM security_reviews
                    WHERE skill_id = ? AND version_sha256 = ?
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (skill_id, version_sha256),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT * FROM security_reviews
                    WHERE skill_id = ?
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (skill_id,),
                ).fetchone()
        return self._row_to_review(row) if row else None

    def list_security_reviews(
        self,
        *,
        skill_id: Optional[str] = None,
        severity: Optional[str] = None,
        limit: int = 100,
    ) -> List[SecurityReviewRecord]:
        clauses: List[str] = []
        params: List[Any] = []
        if skill_id:
            clauses.append("skill_id = ?")
            params.append(skill_id)
        if severity and severity != "all":
            clauses.append("severity = ?")
            params.append(severity)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 500)))
        with self.db.transaction() as conn:
            rows = conn.execute(
                f"SELECT * FROM security_reviews {where} ORDER BY created_at DESC LIMIT ?",
                params,
            ).fetchall()
        return [self._row_to_review(r) for r in rows]

    def set_trust_decision(
        self,
        *,
        skill_id: str,
        version_sha256: str,
        decision: str,
        reviewer: str = "owner",
        notes: str = "",
    ) -> SecurityReviewRecord:
        if decision not in TRUST_STATES:
            raise ValueError(f"Invalid trust status: {decision!r}")
        version = self.get_version_by_sha(skill_id, version_sha256)
        if not version:
            raise ValueError(
                f"Version hash {version_sha256!r} is not registered for skill {skill_id!r}"
            )
        prev = self.get_latest_security_review(skill_id, version_sha256)
        review = SecurityReviewRecord(
            review_id=f"rev_{uuid.uuid4().hex[:12]}",
            skill_id=skill_id,
            version_sha256=version_sha256,
            trust_status=decision,
            severity=prev.severity if prev else "clean",
            findings=prev.findings if prev else [],
            script_inventory=prev.script_inventory if prev else [],
            dependencies=prev.dependencies if prev else [],
            network_references=prev.network_references if prev else [],
            report_path=prev.report_path if prev else None,
            reviewer=reviewer,
            notes=notes,
        )
        saved = self.record_security_review(review, update_skill_trust=True)
        self.log_operation(
            operation="trust_decision",
            actor=reviewer,
            status="success",
            summary=f"Marked {skill_id}@{version_sha256[:12]} as {decision}",
            skill_id=skill_id,
            details={"version_sha256": version_sha256, "decision": decision, "notes": notes},
        )
        return saved

    # ── Agents & Installations ───────────────────────────────────────────────

    def upsert_agent(self, agent: AgentRecord) -> AgentRecord:
        now = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO agents (
                    agent_id, display_name, detected, root_path, capabilities_json, last_checked_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(agent_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    detected = excluded.detected,
                    root_path = excluded.root_path,
                    capabilities_json = excluded.capabilities_json,
                    last_checked_at = excluded.last_checked_at
                """,
                (
                    agent.agent_id,
                    agent.display_name,
                    1 if agent.detected else 0,
                    agent.root_path,
                    json.dumps(agent.capabilities),
                    agent.last_checked_at or now,
                ),
            )
        return agent

    def list_agents(self) -> List[AgentRecord]:
        with self.db.transaction() as conn:
            rows = conn.execute("SELECT * FROM agents ORDER BY agent_id ASC").fetchall()
        return [
            AgentRecord(
                agent_id=r["agent_id"],
                display_name=r["display_name"],
                detected=bool(r["detected"]),
                root_path=r["root_path"],
                capabilities=_loads_dict(r["capabilities_json"]),
                last_checked_at=r["last_checked_at"],
            )
            for r in rows
        ]

    @staticmethod
    def _row_to_installation(row: Any) -> InstallationRecord:
        return InstallationRecord(
            installation_id=row["installation_id"],
            skill_id=row["skill_id"],
            agent_id=row["agent_id"],
            destination_path=row["destination_path"],
            ownership=row["ownership"],
            installed_version=row["installed_version"],
            installed_sha256=row["installed_sha256"],
            is_symlink=bool(row["is_symlink"]),
            backup_path=row["backup_path"],
            verified=bool(row["verified"]),
            status=row["status"],
            installed_at=row["installed_at"],
            updated_at=row["updated_at"],
        )

    def upsert_installation(self, inst: InstallationRecord) -> InstallationRecord:
        now = utc_now_iso()
        ownership = inst.ownership if inst.ownership in OWNERSHIP_STATES else "unmanaged"
        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM installations WHERE agent_id = ? AND destination_path = ?",
                (inst.agent_id, inst.destination_path),
            ).fetchone()
            if existing:
                inst_id = existing["installation_id"]
                conn.execute(
                    """
                    UPDATE installations
                    SET skill_id = ?,
                        ownership = ?,
                        installed_version = ?,
                        installed_sha256 = ?,
                        is_symlink = ?,
                        backup_path = COALESCE(?, backup_path),
                        verified = ?,
                        status = ?,
                        updated_at = ?
                    WHERE installation_id = ?
                    """,
                    (
                        inst.skill_id,
                        ownership,
                        inst.installed_version,
                        inst.installed_sha256,
                        1 if inst.is_symlink else 0,
                        inst.backup_path,
                        1 if inst.verified else 0,
                        inst.status,
                        now,
                        inst_id,
                    ),
                )
            else:
                inst_id = inst.installation_id or f"inst_{uuid.uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO installations (
                        installation_id, skill_id, agent_id, destination_path,
                        ownership, installed_version, installed_sha256, is_symlink,
                        backup_path, verified, status, installed_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        inst_id,
                        inst.skill_id,
                        inst.agent_id,
                        inst.destination_path,
                        ownership,
                        inst.installed_version,
                        inst.installed_sha256,
                        1 if inst.is_symlink else 0,
                        inst.backup_path,
                        1 if inst.verified else 0,
                        inst.status,
                        inst.installed_at or now,
                        now,
                    ),
                )
            row = conn.execute(
                "SELECT * FROM installations WHERE installation_id = ?", (inst_id,)
            ).fetchone()
        return self._row_to_installation(row)

    def get_installation(self, installation_id: str) -> Optional[InstallationRecord]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM installations WHERE installation_id = ?", (installation_id,)
            ).fetchone()
        return self._row_to_installation(row) if row else None

    def list_installations(
        self,
        *,
        skill_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        ownership: Optional[str] = None,
        include_removed: bool = False,
    ) -> List[InstallationRecord]:
        clauses: List[str] = []
        params: List[Any] = []
        if skill_id:
            clauses.append("skill_id = ?")
            params.append(skill_id)
        if agent_id and agent_id != "all":
            clauses.append("agent_id = ?")
            params.append(agent_id)
        if ownership and ownership != "all":
            clauses.append("ownership = ?")
            params.append(ownership)
        if not include_removed:
            clauses.append("status != 'removed'")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.transaction() as conn:
            rows = conn.execute(
                f"SELECT * FROM installations {where} ORDER BY agent_id, skill_id",
                params,
            ).fetchall()
        return [self._row_to_installation(r) for r in rows]

    def mark_installation_status(
        self,
        installation_id: str,
        *,
        status: str,
        verified: Optional[bool] = None,
        installed_sha256: Optional[str] = None,
    ) -> Optional[InstallationRecord]:
        now = utc_now_iso()
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM installations WHERE installation_id = ?", (installation_id,)
            ).fetchone()
            if not row:
                return None
            conn.execute(
                """
                UPDATE installations
                SET status = ?,
                    verified = COALESCE(?, verified),
                    installed_sha256 = COALESCE(?, installed_sha256),
                    updated_at = ?
                WHERE installation_id = ?
                """,
                (
                    status,
                    None if verified is None else (1 if verified else 0),
                    installed_sha256,
                    now,
                    installation_id,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM installations WHERE installation_id = ?", (installation_id,)
            ).fetchone()
        return self._row_to_installation(updated)

    # ── Discovery Scan Cache & Unified Source Copies (B2 + B3) ───────────────

    def get_scan_cache_map(self) -> Dict[str, Dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute("SELECT * FROM discovery_scan_cache").fetchall()
        return {
            r["path_key"]: {
                "path_key": r["path_key"],
                "root_location": r["root_location"],
                "agent_id": r["agent_id"],
                "skill_id": r["skill_id"],
                "fingerprint": r["fingerprint"],
                "sha256": r["sha256"],
                "file_count": int(r["file_count"]),
                "total_bytes": int(r["total_bytes"]),
                "has_scripts": bool(r["has_scripts"]),
                "declared_version": r["declared_version"],
                "metadata": _loads_dict(r["metadata_json"]),
                "updated_at": r["updated_at"],
            }
            for r in rows
        }

    def upsert_scan_cache(
        self,
        *,
        path_key: str,
        root_location: str,
        agent_id: Optional[str],
        skill_id: str,
        fingerprint: str,
        sha256: str,
        file_count: int,
        total_bytes: int,
        has_scripts: bool,
        declared_version: Optional[str],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        now = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO discovery_scan_cache (
                    path_key, root_location, agent_id, skill_id, fingerprint, sha256,
                    file_count, total_bytes, has_scripts, declared_version, metadata_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path_key) DO UPDATE SET
                    root_location = excluded.root_location,
                    agent_id = excluded.agent_id,
                    skill_id = excluded.skill_id,
                    fingerprint = excluded.fingerprint,
                    sha256 = excluded.sha256,
                    file_count = excluded.file_count,
                    total_bytes = excluded.total_bytes,
                    has_scripts = excluded.has_scripts,
                    declared_version = excluded.declared_version,
                    metadata_json = excluded.metadata_json,
                    updated_at = excluded.updated_at
                """,
                (
                    path_key,
                    root_location,
                    agent_id,
                    skill_id,
                    fingerprint,
                    sha256,
                    int(file_count),
                    int(total_bytes),
                    1 if has_scripts else 0,
                    declared_version,
                    json.dumps(metadata or {}),
                    now,
                ),
            )

    def evict_scan_cache_for_root(self, root_location: str, active_path_keys: set[str]) -> int:
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT path_key FROM discovery_scan_cache WHERE root_location = ?",
                (root_location,),
            ).fetchall()
            stale = [r["path_key"] for r in rows if r["path_key"] not in active_path_keys]
            for pk in stale:
                conn.execute("DELETE FROM discovery_scan_cache WHERE path_key = ?", (pk,))
        return len(stale)

    def upsert_source_copy(
        self,
        *,
        skill_id: str,
        source_location: str,
        copy_path: str,
        sha256: str,
        agent_id: Optional[str] = None,
        ownership: str = "unmanaged",
        is_symlink: bool = False,
        status: str = "active",
    ) -> None:
        now = utc_now_iso()
        own = ownership if ownership in OWNERSHIP_STATES else "unmanaged"
        copy_id = f"copy_{uuid.uuid4().hex[:12]}"
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO source_copies (
                    copy_id, skill_id, source_location, copy_path, agent_id,
                    ownership, sha256, is_symlink, status, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(copy_path) DO UPDATE SET
                    skill_id = excluded.skill_id,
                    source_location = excluded.source_location,
                    agent_id = excluded.agent_id,
                    ownership = excluded.ownership,
                    sha256 = excluded.sha256,
                    is_symlink = excluded.is_symlink,
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (
                    copy_id,
                    skill_id,
                    source_location,
                    copy_path,
                    agent_id,
                    own,
                    sha256,
                    1 if is_symlink else 0,
                    status,
                    now,
                ),
            )

    def list_source_copies(
        self,
        *,
        skill_id: Optional[str] = None,
        include_removed: bool = False,
    ) -> List[Dict[str, Any]]:
        clauses: List[str] = []
        params: List[Any] = []
        if skill_id:
            clauses.append("skill_id = ?")
            params.append(skill_id)
        if not include_removed:
            clauses.append("status != 'removed'")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.transaction() as conn:
            rows = conn.execute(
                f"SELECT * FROM source_copies {where} ORDER BY skill_id, source_location, copy_path",
                params,
            ).fetchall()
        return [
            {
                "copy_id": r["copy_id"],
                "skill_id": r["skill_id"],
                "source_location": r["source_location"],
                "copy_path": r["copy_path"],
                "agent_id": r["agent_id"],
                "ownership": r["ownership"],
                "sha256": r["sha256"],
                "is_symlink": bool(r["is_symlink"]),
                "status": r["status"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def mark_missing_installations_removed(self, agent_id: str, observed_paths: set[str]) -> int:
        now = utc_now_iso()
        removed = 0
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT installation_id, destination_path FROM installations WHERE agent_id = ? AND status != 'removed'",
                (agent_id,),
            ).fetchall()
            for r in rows:
                if r["destination_path"] not in observed_paths:
                    conn.execute(
                        "UPDATE installations SET status = 'removed', verified = 0, updated_at = ? WHERE installation_id = ?",
                        (now, r["installation_id"]),
                    )
                    removed += 1
        return removed

    def mark_missing_source_copies_removed(self, source_location: str, observed_paths: set[str]) -> int:
        now = utc_now_iso()
        removed = 0
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT copy_id, copy_path FROM source_copies WHERE source_location = ? AND status != 'removed'",
                (source_location,),
            ).fetchall()
            for r in rows:
                if r["copy_path"] not in observed_paths:
                    conn.execute(
                        "UPDATE source_copies SET status = 'removed', updated_at = ? WHERE copy_id = ?",
                        (now, r["copy_id"]),
                    )
                    removed += 1
        return removed

    def detect_duplicates_and_divergence(self) -> Dict[str, Any]:
        """Unified divergence model distinguishing agent installations, source-root copies, and immutable versions."""
        installs = self.list_installations()
        source_copies = self.list_source_copies()

        with self.db.transaction() as conn:
            logical_skills_count = int(conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0])
            immutable_versions_count = int(conn.execute("SELECT COUNT(*) FROM skill_versions").fetchone()[0])
            multi_ver_rows = conn.execute(
                """
                SELECT skill_id, COUNT(*) AS cnt
                FROM skill_versions
                GROUP BY skill_id
                HAVING COUNT(*) > 1
                """
            ).fetchall()
        multi_version_skills_count = len(multi_ver_rows)

        # 1. Agent-specific installation duplicates & divergences
        by_skill_agent: Dict[str, List[InstallationRecord]] = {}
        for inst in installs:
            by_skill_agent.setdefault(inst.skill_id, []).append(inst)

        duplicated: List[Dict[str, Any]] = []
        divergent: List[Dict[str, Any]] = []
        for skill_id, copies in sorted(by_skill_agent.items()):
            if len(copies) <= 1:
                continue
            hashes = sorted({c.installed_sha256 for c in copies if c.installed_sha256})
            entry = {
                "skill_id": skill_id,
                "scope": "agent_installations",
                "copy_count": len(copies),
                "unique_hashes": len(hashes),
                "divergent": len(hashes) > 1,
                "unmanaged_count": sum(1 for c in copies if c.ownership == "unmanaged"),
                "copies": [
                    {
                        "installation_id": c.installation_id,
                        "agent_id": c.agent_id,
                        "destination_path": c.destination_path,
                        "ownership": c.ownership,
                        "installed_sha256": c.installed_sha256,
                        "is_symlink": c.is_symlink,
                    }
                    for c in copies
                ],
                "recommendation": (
                    "Divergent agent installations detected — inspect diffs and adopt or align to one reviewed canonical version."
                    if len(hashes) > 1
                    else "Identical copies across agents — safe to manage from the canonical library."
                ),
            }
            duplicated.append(entry)
            if len(hashes) > 1:
                divergent.append(entry)

        # 2. Unified cross-root copies (agent roots + extra shared/repo source roots)
        # Fall back to installations if source_copies is empty (e.g. legacy DB before re-scan)
        effective_copies: List[Dict[str, Any]] = list(source_copies)
        seen_paths = {c["copy_path"] for c in effective_copies}
        for inst in installs:
            if inst.destination_path not in seen_paths and inst.installed_sha256:
                effective_copies.append(
                    {
                        "copy_id": inst.installation_id,
                        "skill_id": inst.skill_id,
                        "source_location": str(Path(inst.destination_path).parent),
                        "copy_path": inst.destination_path,
                        "agent_id": inst.agent_id,
                        "ownership": inst.ownership,
                        "sha256": inst.installed_sha256,
                        "is_symlink": inst.is_symlink,
                        "status": "active",
                    }
                )

        by_skill_all: Dict[str, List[Dict[str, Any]]] = {}
        for copy in effective_copies:
            by_skill_all.setdefault(copy["skill_id"], []).append(copy)

        cross_root_duplicated: List[Dict[str, Any]] = []
        cross_root_divergent: List[Dict[str, Any]] = []
        for skill_id, copies in sorted(by_skill_all.items()):
            if len(copies) <= 1:
                continue
            hashes = sorted({c["sha256"] for c in copies if c.get("sha256")})
            entry = {
                "skill_id": skill_id,
                "scope": "cross_root",
                "copy_count": len(copies),
                "unique_hashes": len(hashes),
                "divergent": len(hashes) > 1,
                "unmanaged_count": sum(1 for c in copies if c.get("ownership") == "unmanaged"),
                "agent_copy_count": sum(1 for c in copies if c.get("agent_id")),
                "source_only_copy_count": sum(1 for c in copies if not c.get("agent_id")),
                "copies": [
                    {
                        "copy_id": c["copy_id"],
                        "source_location": c["source_location"],
                        "copy_path": c["copy_path"],
                        "agent_id": c.get("agent_id"),
                        "ownership": c.get("ownership", "unmanaged"),
                        "sha256": c["sha256"],
                        "is_symlink": bool(c.get("is_symlink")),
                    }
                    for c in copies
                ],
                "recommendation": (
                    "Divergent versions exist across roots/agents — distinct immutable hashes are preserved; review before adopting."
                    if len(hashes) > 1
                    else "All source-root and agent copies share an identical SHA-256 hash."
                ),
            }
            cross_root_duplicated.append(entry)
            if len(hashes) > 1:
                cross_root_divergent.append(entry)

        unmanaged_installations_count = sum(1 for i in installs if i.ownership == "unmanaged")
        return {
            # Legacy-compatible keys (agent installation scope)
            "duplicated_count": len(duplicated),
            "divergent_count": len(divergent),
            "duplicated": duplicated,
            "divergent": divergent,
            # Unified B3 breakdown (explicitly separating every layer)
            "logical_skills_count": logical_skills_count,
            "immutable_versions_count": immutable_versions_count,
            "multi_version_skills_count": multi_version_skills_count,
            "agent_installations_count": len(installs),
            "unmanaged_installations_count": unmanaged_installations_count,
            "source_root_copies_count": len(effective_copies),
            "agent_duplicated_count": len(duplicated),
            "agent_divergent_count": len(divergent),
            "cross_root_duplicated_count": len(cross_root_duplicated),
            "cross_root_divergent_count": len(cross_root_divergent),
            "cross_root_divergent": cross_root_divergent,
        }

    # ── Collections ──────────────────────────────────────────────────────────

    def ensure_default_collections(self) -> List[CollectionRecord]:
        existing_ids = {c.collection_id for c in self.list_collections()}
        created: List[CollectionRecord] = []
        for spec in DEFAULT_COLLECTIONS:
            if spec["collection_id"] in existing_ids:
                continue
            rec = CollectionRecord(
                collection_id=spec["collection_id"],
                name=spec["name"],
                description=spec["description"],
                scope=spec["scope"],
                skill_ids=list(spec["skill_ids"]),
                metadata=dict(spec["metadata"]),
            )
            created.append(self.upsert_collection(rec))
        return created

    def upsert_collection(self, collection: CollectionRecord) -> CollectionRecord:
        now = utc_now_iso()
        cid = collection.collection_id or f"col_{uuid.uuid4().hex[:10]}"
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO collections (
                    collection_id, name, description, scope, skill_ids_json,
                    metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(collection_id) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description,
                    scope = excluded.scope,
                    skill_ids_json = excluded.skill_ids_json,
                    metadata_json = excluded.metadata_json,
                    updated_at = excluded.updated_at
                """,
                (
                    cid,
                    collection.name,
                    collection.description,
                    collection.scope,
                    json.dumps(list(dict.fromkeys(collection.skill_ids))),
                    json.dumps(collection.metadata),
                    collection.created_at or now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM collections WHERE collection_id = ?", (cid,)
            ).fetchone()
        return CollectionRecord(
            collection_id=row["collection_id"],
            name=row["name"],
            description=row["description"],
            scope=row["scope"],
            skill_ids=_loads_list(row["skill_ids_json"]),
            metadata=_loads_dict(row["metadata_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_collection(self, collection_id: str) -> Optional[CollectionRecord]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM collections WHERE collection_id = ?", (collection_id,)
            ).fetchone()
        if not row:
            return None
        return CollectionRecord(
            collection_id=row["collection_id"],
            name=row["name"],
            description=row["description"],
            scope=row["scope"],
            skill_ids=_loads_list(row["skill_ids_json"]),
            metadata=_loads_dict(row["metadata_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_collections(self) -> List[CollectionRecord]:
        with self.db.transaction() as conn:
            rows = conn.execute("SELECT * FROM collections ORDER BY name COLLATE NOCASE ASC").fetchall()
        return [
            CollectionRecord(
                collection_id=r["collection_id"],
                name=r["name"],
                description=r["description"],
                scope=r["scope"],
                skill_ids=_loads_list(r["skill_ids_json"]),
                metadata=_loads_dict(r["metadata_json"]),
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    # ── Recommendations ──────────────────────────────────────────────────────

    def record_recommendations(
        self, recommendations: Sequence[RecommendationRecord]
    ) -> List[RecommendationRecord]:
        saved: List[RecommendationRecord] = []
        with self.db.transaction() as conn:
            for rec in recommendations:
                rec_id = rec.recommendation_id or f"rec_{uuid.uuid4().hex[:12]}"
                rec.recommendation_id = rec_id
                conn.execute(
                    """
                    INSERT INTO recommendations (
                        recommendation_id, project_id, task_text, skill_id,
                        outcome, score, reasons_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rec_id,
                        rec.project_id,
                        rec.task_text,
                        rec.skill_id,
                        rec.outcome,
                        float(rec.score),
                        json.dumps(rec.reasons),
                        rec.created_at or utc_now_iso(),
                    ),
                )
                saved.append(rec)
        return saved

    def list_recommendations(
        self, *, project_id: Optional[str] = None, limit: int = 100
    ) -> List[RecommendationRecord]:
        with self.db.transaction() as conn:
            if project_id:
                rows = conn.execute(
                    "SELECT * FROM recommendations WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                    (project_id, max(1, min(limit, 500))),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM recommendations ORDER BY created_at DESC LIMIT ?",
                    (max(1, min(limit, 500)),),
                ).fetchall()
        return [
            RecommendationRecord(
                recommendation_id=r["recommendation_id"],
                project_id=r["project_id"],
                task_text=r["task_text"],
                skill_id=r["skill_id"],
                outcome=r["outcome"],
                score=float(r["score"]),
                reasons=_loads_list(r["reasons_json"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    # ── Evaluations ──────────────────────────────────────────────────────────

    def record_evaluation(self, evaluation: EvaluationRecord) -> EvaluationRecord:
        eval_id = evaluation.evaluation_id or f"eval_{uuid.uuid4().hex[:12]}"
        evaluation.evaluation_id = eval_id
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO evaluations (
                    evaluation_id, skill_id, version_sha256, model, provider,
                    fixture_name, status, sample_size, metrics_json, limitations_json,
                    created_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eval_id,
                    evaluation.skill_id,
                    evaluation.version_sha256,
                    evaluation.model,
                    evaluation.provider,
                    evaluation.fixture_name,
                    evaluation.status,
                    int(evaluation.sample_size),
                    json.dumps(evaluation.metrics),
                    json.dumps(evaluation.limitations),
                    evaluation.created_at or utc_now_iso(),
                    evaluation.completed_at or utc_now_iso(),
                ),
            )
            for case in evaluation.cases:
                case_id = case.case_id or f"case_{uuid.uuid4().hex[:12]}"
                case.case_id = case_id
                case.evaluation_id = eval_id
                conn.execute(
                    """
                    INSERT INTO evaluation_cases (
                        case_id, evaluation_id, variant, task_prompt, success,
                        patch_correct, regression, tool_calls_valid,
                        activation_precision, activation_recall, context_bytes,
                        latency_ms, token_count, human_interventions, details_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        case_id,
                        eval_id,
                        case.variant,
                        case.task_prompt,
                        1 if case.success else 0,
                        1 if case.patch_correct else 0,
                        1 if case.regression else 0,
                        1 if case.tool_calls_valid else 0,
                        float(case.activation_precision),
                        float(case.activation_recall),
                        int(case.context_bytes),
                        float(case.latency_ms),
                        int(case.token_count),
                        int(case.human_interventions),
                        json.dumps(case.details),
                    ),
                )
        return evaluation

    def get_evaluation(self, evaluation_id: str) -> Optional[EvaluationRecord]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM evaluations WHERE evaluation_id = ?", (evaluation_id,)
            ).fetchone()
            if not row:
                return None
            case_rows = conn.execute(
                "SELECT * FROM evaluation_cases WHERE evaluation_id = ? ORDER BY rowid ASC",
                (evaluation_id,),
            ).fetchall()
        cases = [
            EvaluationCaseRecord(
                case_id=c["case_id"],
                evaluation_id=c["evaluation_id"],
                variant=c["variant"],
                task_prompt=c["task_prompt"],
                success=bool(c["success"]),
                patch_correct=bool(c["patch_correct"]),
                regression=bool(c["regression"]),
                tool_calls_valid=bool(c["tool_calls_valid"]),
                activation_precision=float(c["activation_precision"]),
                activation_recall=float(c["activation_recall"]),
                context_bytes=int(c["context_bytes"]),
                latency_ms=float(c["latency_ms"]),
                token_count=int(c["token_count"]),
                human_interventions=int(c["human_interventions"]),
                details=_loads_dict(c["details_json"]),
            )
            for c in case_rows
        ]
        return EvaluationRecord(
            evaluation_id=row["evaluation_id"],
            skill_id=row["skill_id"],
            version_sha256=row["version_sha256"],
            model=row["model"],
            provider=row["provider"],
            fixture_name=row["fixture_name"],
            status=row["status"],
            sample_size=int(row["sample_size"]),
            metrics=_loads_dict(row["metrics_json"]),
            limitations=_loads_list(row["limitations_json"]),
            cases=cases,
            created_at=row["created_at"],
            completed_at=row["completed_at"],
        )

    def list_evaluations(
        self, *, skill_id: Optional[str] = None, limit: int = 50
    ) -> List[EvaluationRecord]:
        with self.db.transaction() as conn:
            if skill_id:
                rows = conn.execute(
                    "SELECT evaluation_id FROM evaluations WHERE skill_id = ? ORDER BY created_at DESC LIMIT ?",
                    (skill_id, max(1, min(limit, 200))),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT evaluation_id FROM evaluations ORDER BY created_at DESC LIMIT ?",
                    (max(1, min(limit, 200)),),
                ).fetchall()
        result: List[EvaluationRecord] = []
        for r in rows:
            ev = self.get_evaluation(r["evaluation_id"])
            if ev is not None:
                result.append(ev)
        return result

    # ── Update Checks ────────────────────────────────────────────────────────

    def record_update_check(self, check: UpdateCheckRecord) -> UpdateCheckRecord:
        check_id = check.check_id or f"upd_{uuid.uuid4().hex[:12]}"
        check.check_id = check_id
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO update_checks (
                    check_id, skill_id, installed_sha256, latest_sha256,
                    installed_version, latest_version, update_available,
                    changed_files_json, compatibility_changed, review_invalidated,
                    checked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    check_id,
                    check.skill_id,
                    check.installed_sha256,
                    check.latest_sha256,
                    check.installed_version,
                    check.latest_version,
                    1 if check.update_available else 0,
                    json.dumps(check.changed_files),
                    1 if check.compatibility_changed else 0,
                    1 if check.review_invalidated else 0,
                    check.checked_at or utc_now_iso(),
                ),
            )
        return check

    def list_update_checks(
        self, *, only_available: bool = False, limit: int = 200
    ) -> List[UpdateCheckRecord]:
        where = "WHERE update_available = 1" if only_available else ""
        with self.db.transaction() as conn:
            rows = conn.execute(
                f"""
                SELECT u.*
                FROM update_checks u
                INNER JOIN (
                    SELECT skill_id, MAX(checked_at) AS max_checked
                    FROM update_checks
                    GROUP BY skill_id
                ) latest
                ON u.skill_id = latest.skill_id AND u.checked_at = latest.max_checked
                {where}
                ORDER BY u.update_available DESC, u.checked_at DESC
                LIMIT ?
                """,
                (max(1, min(limit, 500)),),
            ).fetchall()
        return [
            UpdateCheckRecord(
                check_id=r["check_id"],
                skill_id=r["skill_id"],
                installed_sha256=r["installed_sha256"],
                latest_sha256=r["latest_sha256"],
                installed_version=r["installed_version"],
                latest_version=r["latest_version"],
                update_available=bool(r["update_available"]),
                changed_files=_loads_list(r["changed_files_json"]),
                compatibility_changed=bool(r["compatibility_changed"]),
                review_invalidated=bool(r["review_invalidated"]),
                checked_at=r["checked_at"],
            )
            for r in rows
        ]

    # ── Operation Logs & Overview ────────────────────────────────────────────

    def log_operation(
        self,
        *,
        operation: str,
        actor: str = "system",
        status: str = "success",
        summary: str = "",
        skill_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> OperationLogRecord:
        rec = OperationLogRecord(
            log_id=f"op_{uuid.uuid4().hex[:12]}",
            operation=operation,
            actor=actor,
            status=status,
            summary=summary,
            skill_id=skill_id,
            agent_id=agent_id,
            details=details or {},
        )
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO operation_logs (
                    log_id, operation, actor, skill_id, agent_id, status,
                    summary, details_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.log_id,
                    rec.operation,
                    rec.actor,
                    rec.skill_id,
                    rec.agent_id,
                    rec.status,
                    rec.summary,
                    json.dumps(rec.details),
                    rec.created_at,
                ),
            )
        return rec

    def list_operation_logs(self, *, limit: int = 50) -> List[OperationLogRecord]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM operation_logs ORDER BY created_at DESC LIMIT ?",
                (max(1, min(limit, 500)),),
            ).fetchall()
        return [
            OperationLogRecord(
                log_id=r["log_id"],
                operation=r["operation"],
                actor=r["actor"],
                skill_id=r["skill_id"],
                agent_id=r["agent_id"],
                status=r["status"],
                summary=r["summary"],
                details=_loads_dict(r["details_json"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def get_overview_metrics(self) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            total_skills = int(conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0])
            total_versions = int(conn.execute("SELECT COUNT(*) FROM skill_versions").fetchone()[0])
            trust_rows = conn.execute(
                "SELECT trust_status, COUNT(*) AS cnt FROM skills GROUP BY trust_status"
            ).fetchall()
            ownership_rows = conn.execute(
                "SELECT ownership, COUNT(*) AS cnt FROM installations WHERE status != 'removed' GROUP BY ownership"
            ).fetchall()
            agent_rows = conn.execute(
                "SELECT agent_id, display_name, detected, root_path FROM agents ORDER BY agent_id"
            ).fetchall()
            eval_count = int(conn.execute("SELECT COUNT(*) FROM evaluations").fetchone()[0])
            review_count = int(conn.execute("SELECT COUNT(*) FROM security_reviews").fetchone()[0])
            source_count = int(conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0])
            collection_count = int(conn.execute("SELECT COUNT(*) FROM collections").fetchone()[0])

        trust_breakdown = {state: 0 for state in TRUST_STATES}
        for r in trust_rows:
            trust_breakdown[r["trust_status"]] = int(r["cnt"])

        ownership_breakdown = {state: 0 for state in OWNERSHIP_STATES}
        for r in ownership_rows:
            ownership_breakdown[r["ownership"]] = int(r["cnt"])

        dup = self.detect_duplicates_and_divergence()
        updates = self.list_update_checks(only_available=True)
        recent_ops = [op.to_dict() for op in self.list_operation_logs(limit=15)]

        return {
            "total_skills": total_skills,
            "total_versions": total_versions,
            "total_installations": sum(ownership_breakdown.values()),
            "trust_breakdown": trust_breakdown,
            "ownership_breakdown": ownership_breakdown,
            "agents_detected": sum(1 for r in agent_rows if r["detected"]),
            "agents_total": len(agent_rows),
            "agents": [
                {
                    "agent_id": r["agent_id"],
                    "display_name": r["display_name"],
                    "detected": bool(r["detected"]),
                    "root_path": r["root_path"],
                }
                for r in agent_rows
            ],
            "duplicated_skills": dup["duplicated_count"],
            "divergent_skills": dup["divergent_count"],
            "agent_divergent_skills": dup["agent_divergent_count"],
            "cross_root_duplicated_skills": dup["cross_root_duplicated_count"],
            "cross_root_divergent_skills": dup["cross_root_divergent_count"],
            "multi_version_skills": dup["multi_version_skills_count"],
            "source_root_copies": dup["source_root_copies_count"],
            "updates_available": len(updates),
            "security_reviews_count": review_count,
            "evaluations_count": eval_count,
            "sources_count": source_count,
            "collections_count": collection_count,
            "recent_operations": recent_ops,
        }
