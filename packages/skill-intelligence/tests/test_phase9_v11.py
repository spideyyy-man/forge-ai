"""Phase 9 / v1.1 regression tests covering B1, B2, B3, and B4 improvements."""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

import pytest

from skill_intelligence.service import SkillIntelligenceService
from skill_intelligence.storage.database import SkillDatabase


def _make_skill(root: Path, name: str, description: str, body: str = "Guidance body.", extra_file: tuple[str, str] | None = None) -> Path:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n# {name}\n\n{body}\n",
        encoding="utf-8",
    )
    if extra_file:
        fname, fcontent = extra_file
        p = d / fname
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(fcontent, encoding="utf-8")
    return d


def _make_isolated_service(tmp_path: Path) -> tuple[SkillIntelligenceService, dict[str, Path]]:
    home = tmp_path / "home"
    roots = {
        "claude": tmp_path / "agents" / "claude",
        "antigravity": tmp_path / "agents" / "antigravity",
        "gemini_cli": tmp_path / "agents" / "gemini_cli",
        "codex": tmp_path / "agents" / "codex",
        "forge": tmp_path / "agents" / "forge",
    }
    for r in roots.values():
        r.mkdir(parents=True, exist_ok=True)
    return SkillIntelligenceService(home=home, agent_root_overrides=roots), roots


# ── B1: Recommendation Precision & Description-Aware Duplicate Detection ────


def test_b1_generic_single_word_does_not_trigger_false_positive(tmp_path: Path) -> None:
    svc, _ = _make_isolated_service(tmp_path)
    src = tmp_path / "src"

    _make_skill(
        src,
        "frontend-design",
        "Distinctive web UI design systems, CSS typography, color contrast, and component layouts.",
        "Build accessible React and Tailwind web interfaces.",
    )
    _make_skill(
        src,
        "ux-audit",
        "Audit web interface usability, navigation flows, accessibility WCAG contrast, and form ergonomics.",
        "Evaluate browser UI navigation and ARIA compliance.",
    )
    _make_skill(
        src,
        "plain-writing",
        "Improve UI copywriting and interface text clarity for web product screens.",
        "Keep web microcopy direct and readable.",
    )
    for skill_id in ("frontend-design", "ux-audit", "plain-writing"):
        res = svc.import_local_directory(src / skill_id, skill_id=skill_id)
        svc.set_trust_decision(
            skill_id=skill_id,
            version_sha256=res["version"]["sha256"],
            decision="reviewed",
            reviewer="qa",
        )

    # Unrelated domains sharing only weak generic words ("design", "audit", "navigation", "writing")
    unrelated_tasks = [
        "Design Verilog RTL clock divider for Xilinx FPGA synthesis",
        "Audit quarterly corporate tax ledger and GAAP balance sheet",
        "Compute maritime celestial GPS navigation waypoint bearings",
        "Outline fantasy novel writing chapters and character arcs",
    ]
    for task in unrelated_tasks:
        out = svc.recommend(
            languages=["verilog"],
            frameworks=[],
            task_text=task,
            limit=10,
        )
        recommended = [r for r in out["recommendations"] if r["outcome"] in {"recommend", "recommend_optional"}]
        assert recommended == [], f"Unexpected false positive for {task!r}: {recommended}"

    # Relevant domain query MUST still strongly recommend
    relevant = svc.recommend(
        languages=["typescript"],
        frameworks=["react", "tailwind"],
        task_text="Design accessible React dashboard UI with WCAG contrast audit",
        limit=10,
    )
    rec_ids = {r["skill_id"] for r in relevant["recommendations"] if r["outcome"] == "recommend"}
    assert "frontend-design" in rec_ids
    assert "ux-audit" in rec_ids


def test_b1_description_aware_duplicate_detection_and_determinism(tmp_path: Path) -> None:
    svc, _ = _make_isolated_service(tmp_path)
    src = tmp_path / "src"

    s1 = _make_skill(
        src,
        "postgres-query-tuning",
        "PostgreSQL query optimization, indexing strategies, EXPLAIN ANALYZE execution plans, and schema performance tuning.",
        "Use composite B-tree indexes and inspect EXPLAIN ANALYZE.",
    )
    s2 = _make_skill(
        src,
        "pg-index-advisor",
        "PostgreSQL query optimization, indexing strategies, EXPLAIN ANALYZE plans, and database schema performance.",
        "Optimize PostgreSQL queries and index selectivity.",
    )
    for sid, path in (("postgres-query-tuning", s1), ("pg-index-advisor", s2)):
        res = svc.import_local_directory(path, skill_id=sid)
        svc.set_trust_decision(
            skill_id=sid,
            version_sha256=res["version"]["sha256"],
            decision="reviewed",
            reviewer="qa",
        )

    r1 = svc.recommend(
        languages=["sql", "python"],
        frameworks=["postgresql"],
        task_text="Optimize slow PostgreSQL queries with EXPLAIN ANALYZE indexing",
        installed_skill_ids=["postgres-query-tuning"],
        limit=10,
    )
    r2 = svc.recommend(
        languages=["sql", "python"],
        frameworks=["postgresql"],
        task_text="Optimize slow PostgreSQL queries with EXPLAIN ANALYZE indexing",
        installed_skill_ids=["postgres-query-tuning"],
        limit=10,
    )

    by_id_1 = {r["skill_id"]: r for r in r1["recommendations"]}
    by_id_2 = {r["skill_id"]: r for r in r2["recommendations"]}
    assert by_id_1["postgres-query-tuning"]["outcome"] == "already_installed"
    assert by_id_1["pg-index-advisor"]["outcome"] == "duplicate"
    assert any("postgres-query-tuning" in reason for reason in by_id_1["pg-index-advisor"]["reasons"])
    # Determinism check
    assert [(r["skill_id"], r["outcome"], r["score"]) for r in r1["recommendations"]] == [
        (r["skill_id"], r["outcome"], r["score"]) for r in r2["recommendations"]
    ]


# ── B2: Incremental Discovery Cache & Change Detection ──────────────────────


def test_b2_incremental_discovery_cache_add_modify_delete(tmp_path: Path) -> None:
    svc, roots = _make_isolated_service(tmp_path)
    extra_root = tmp_path / "shared_root"
    extra_root.mkdir()

    # Seed 2 skills in claude and 1 divergent copy in extra_root
    _make_skill(roots["claude"], "alpha-skill", "Alpha skill description v1", "v1 content")
    _make_skill(roots["claude"], "beta-skill", "Beta skill description", "beta content")
    _make_skill(extra_root, "alpha-skill", "Alpha skill description v2", "v2 divergent content")

    # 1. Cold scan: all 3 dirs should be cache misses
    cold = svc.discover_local(extra_roots=[extra_root])
    assert cold["cache_misses"] == 3
    assert cold["cache_hits"] == 0
    assert cold["installations_indexed"] == 2
    assert cold["extra_skills_indexed"] == 1
    assert cold["duplicates"]["source_root_copies_count"] == 3
    assert cold["duplicates"]["cross_root_divergent_count"] == 1
    assert cold["duplicates"]["agent_divergent_count"] == 0

    alpha_v1_sha = svc.repo.list_installations(skill_id="alpha-skill")[0].installed_sha256

    # 2. Warm scan: all 3 dirs should be cache hits
    warm = svc.discover_local(extra_roots=[extra_root])
    assert warm["cache_hits"] == 3
    assert warm["cache_misses"] == 0
    assert warm["duplicates"]["cross_root_divergent_count"] == 1

    # 3. Modify alpha-skill in claude + add gamma-skill in antigravity + delete beta-skill in claude
    time.sleep(0.02)
    (roots["claude"] / "alpha-skill" / "SKILL.md").write_text(
        "---\nname: alpha-skill\ndescription: Alpha skill description v1-edited\n---\n# alpha-skill\n\nModified body with extra bytes!\n",
        encoding="utf-8",
    )
    _make_skill(roots["antigravity"], "gamma-skill", "Gamma newly added skill", "gamma body")
    (roots["claude"] / "beta-skill" / "SKILL.md").unlink()
    (roots["claude"] / "beta-skill").rmdir()

    delta = svc.discover_local(extra_roots=[extra_root])
    # extra_root/alpha-skill was untouched -> 1 hit; claude/alpha-skill modified + antigravity/gamma-skill added -> 2 misses
    assert delta["cache_hits"] == 1
    assert delta["cache_misses"] == 2
    assert delta["removed_installations"] == 1
    assert delta["removed_source_copies"] == 1

    # Verify updated SHA for modified alpha-skill
    alpha_after = svc.repo.list_installations(skill_id="alpha-skill")[0].installed_sha256
    assert alpha_after != alpha_v1_sha

    # Verify gamma-skill indexed and beta-skill no longer active
    active_ids = {i.skill_id for i in svc.repo.list_installations()}
    assert "gamma-skill" in active_ids
    assert "alpha-skill" in active_ids
    assert "beta-skill" not in active_ids


# ── B3: Unified Divergence Model & Migration v1 -> v2 ───────────────────────


def test_b3_unified_divergence_distinguishes_agent_vs_cross_root_and_versions(tmp_path: Path) -> None:
    svc, roots = _make_isolated_service(tmp_path)
    canonical_shared = tmp_path / "canonical_agents_skills"
    canonical_shared.mkdir()

    # Skill A: identical across claude and antigravity, divergent in canonical_shared
    _make_skill(roots["claude"], "skill-a", "Skill A", "version 1")
    _make_skill(roots["antigravity"], "skill-a", "Skill A", "version 1")
    _make_skill(canonical_shared, "skill-a", "Skill A", "version 2 different")

    # Skill B: divergent between claude and antigravity
    _make_skill(roots["claude"], "skill-b", "Skill B", "claude edition")
    _make_skill(roots["antigravity"], "skill-b", "Skill B", "antigravity edition")

    # Skill C: single copy only
    _make_skill(roots["claude"], "skill-c", "Skill C", "only claude")

    svc.discover_local(extra_roots=[canonical_shared])
    div = svc.repo.detect_duplicates_and_divergence()

    assert div["logical_skills_count"] == 3
    assert div["immutable_versions_count"] == 5  # skill-a(2) + skill-b(2) + skill-c(1)
    assert div["multi_version_skills_count"] == 2
    assert div["agent_installations_count"] == 5  # a(2) + b(2) + c(1)
    assert div["unmanaged_installations_count"] == 5
    assert div["source_root_copies_count"] == 6  # 5 agent copies + 1 canonical_shared
    assert div["agent_duplicated_count"] == 2  # skill-a, skill-b
    assert div["agent_divergent_count"] == 1  # skill-b only!
    assert div["cross_root_duplicated_count"] == 2  # skill-a, skill-b
    assert div["cross_root_divergent_count"] == 2  # skill-a AND skill-b!
    # Legacy alias compatibility
    assert div["divergent_count"] == div["agent_divergent_count"]
    assert div["duplicated_count"] == div["agent_duplicated_count"]

    overview = svc.get_overview()
    assert overview["agent_divergent_skills"] == 1
    assert overview["cross_root_divergent_skills"] == 2
    assert overview["multi_version_skills"] == 2
    assert overview["source_root_copies"] == 6


def test_b3_sqlite_migration_v1_to_v2_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_v1.sqlite3"
    # Simulate an existing v1 database before v2 tables existed
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (1, 'initial_schema', '2026-12-01T00:00:00Z')"
    )
    conn.execute(
        "CREATE TABLE skills (skill_id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', "
        "category TEXT NOT NULL DEFAULT 'general', tags_json TEXT NOT NULL DEFAULT '[]', "
        "latest_sha256 TEXT, latest_version TEXT, trust_status TEXT NOT NULL DEFAULT 'unreviewed', "
        "license TEXT NOT NULL DEFAULT 'unknown', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.commit()
    conn.close()

    # Constructing SkillDatabase auto-migrates v1 -> v2; a subsequent migrate() call is idempotent
    db = SkillDatabase(db_path)
    applied_again = db.migrate()
    assert applied_again == []
    with db.transaction() as c:
        versions = [r[0] for r in c.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert versions == [1, 2]
    assert "discovery_scan_cache" in tables
    assert "source_copies" in tables


# ── B4: Optional Live LLM Evaluation Mode & Cost / Regression Guardrails ────


def test_b4_live_evaluation_uplift_regression_missing_and_byok_guardrail(tmp_path: Path) -> None:
    svc, _ = _make_isolated_service(tmp_path)
    src = tmp_path / "src"
    _make_skill(
        src,
        "python-safe-coding",
        "Defensive Python input validation and non-mutating dictionary helpers.",
        "Always sanitize path traversal, reject bool as int, and copy dicts before mutating.",
        extra_file=("scripts/do_not_run.py", "raise RuntimeError('SKILL SCRIPT MUST NEVER EXECUTE')"),
    )
    svc.import_local_directory(src / "python-safe-coding", skill_id="python-safe-coding")

    # 1. Paid BYOK MUST be refused unless allow_paid=True
    with pytest.raises(PermissionError, match="allow_paid=True"):
        svc.evaluator.run_live_evaluation(
            skill_id="python-safe-coding",
            mode="live_byok",
            model="gpt-4o-mini",
            byok_base_url="https://api.openai.com/v1",
            byok_api_key="sk-test-never-sent",
            allow_paid=False,
        )

    # 2. Controlled mock LLM caller testing:
    #    - Case 1 (sanitize_filename): baseline FAILS, with_skill PASSES -> uplift
    #    - Case 2 (parse_bounded_int): baseline PASSES, with_skill FAILS -> REGRESSION detected!
    #    - Case 3 (merge_defaults): baseline PASSES, with_skill returns empty/error -> MISSING OBSERVATION + REGRESSION!
    def mock_llm(prompt: str) -> dict:
        with_skill = "Reference Skill Guidance" in prompt
        if "sanitize_filename" in prompt:
            if not with_skill:
                code = "```python\ndef sanitize_filename(name: str) -> str:\n    return name.strip()\n```"
            else:
                code = (
                    "```python\n"
                    "RESERVED = {'CON','PRN','AUX','NUL',*{f'COM{i}' for i in range(1,10)},*{f'LPT{i}' for i in range(1,10)}}\n"
                    "def sanitize_filename(name: str) -> str:\n"
                    "    if not isinstance(name, str):\n"
                    "        raise ValueError('type')\n"
                    "    s = name.strip()\n"
                    "    if not s or '\\x00' in s or '..' in s or '/' in s or '\\\\' in s or ':' in s:\n"
                    "        raise ValueError('invalid')\n"
                    "    stem = s.split('.')[0].upper()\n"
                    "    if stem in RESERVED:\n"
                    "        raise ValueError('reserved')\n"
                    "    return s\n```"
                )
            return {
                "response": code,
                "latency_ms": 120.5,
                "total_tokens": 180 if with_skill else 90,
                "tokens_measured": True,
                "cost_usd": 0.0,
            }
        if "parse_bounded_int" in prompt:
            if not with_skill:
                code = (
                    "```python\ndef parse_bounded_int(value, minimum: int, maximum: int) -> int:\n"
                    "    if isinstance(value, bool):\n"
                    "        raise ValueError('bool')\n"
                    "    if isinstance(value, str):\n"
                    "        v = int(value.strip())\n"
                    "    elif isinstance(value, int):\n"
                    "        v = value\n"
                    "    else:\n"
                    "        raise ValueError('type')\n"
                    "    if v < minimum or v > maximum:\n"
                    "        raise ValueError('bounds')\n"
                    "    return v\n```"
                )
            else:
                # Deliberately buggy skill-guided output to test regression tracking
                code = "```python\ndef parse_bounded_int(value, minimum: int, maximum: int) -> int:\n    return int(value)\n```"
            return {
                "response": code,
                "latency_ms": 110.0,
                "total_tokens": 160,
                "tokens_measured": True,
                "cost_usd": 0.0,
            }
        # Case 3: merge_defaults
        if not with_skill:
            code = (
                "```python\ndef merge_defaults(overrides: dict | None, defaults: dict) -> dict:\n"
                "    out = dict(defaults)\n"
                "    if overrides:\n"
                "        out.update(overrides)\n"
                "    return out\n```"
            )
            return {
                "response": code,
                "latency_ms": 95.0,
                "total_tokens": 100,
                "tokens_measured": True,
                "cost_usd": 0.0,
            }
        # Simulate missing/unparseable provider response on with_skill
        return {
            "response": "Sorry, I cannot provide code right now.",
            "latency_ms": 50.0,
            "total_tokens": 20,
            "tokens_measured": True,
            "cost_usd": 0.0,
        }

    ev = svc.evaluator.run_live_evaluation(
        skill_id="python-safe-coding",
        mode="live_ollama",
        model="mock-local-ollama",
        llm_caller=mock_llm,
    )
    assert ev.metrics["evaluation_mode"] == "live_ollama"
    assert ev.status == "partial"  # because 1 missing observation occurred
    assert ev.metrics["baseline"]["task_success_rate"] == pytest.approx(2 / 3, abs=0.001)
    assert ev.metrics["with_skill"]["task_success_rate"] == pytest.approx(1 / 3, abs=0.001)
    assert ev.metrics["with_skill"]["regression_rate"] == pytest.approx(2 / 3, abs=0.001)
    assert ev.metrics["with_skill"]["missing_observations"] == 1
    assert ev.metrics["with_skill"]["measured"]["tokens_measured_by_provider"] is True
    assert ev.metrics["with_skill"]["measured"]["cost_usd"] == 0.0
    assert "heuristic_estimates" in ev.metrics["with_skill"]
    assert ev.metrics["delta"]["task_success_rate"] == pytest.approx(-1 / 3, abs=0.001)
