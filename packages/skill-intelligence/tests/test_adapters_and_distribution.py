"""Tests for the 5 Agent Adapters, unmanaged preservation, atomic installs, verification, and rollback."""
from __future__ import annotations

from pathlib import Path

import pytest

from skill_intelligence.service import SkillIntelligenceService


def _make_service(tmp_path: Path) -> tuple[SkillIntelligenceService, dict[str, Path]]:
    roots = {
        "claude": tmp_path / "agents" / "claude" / "skills",
        "antigravity": tmp_path / "agents" / "gemini" / "config" / "skills",
        "gemini_cli": tmp_path / "agents" / "gemini" / "skills",
        "codex": tmp_path / "agents" / "codex" / "skills",
        "forge": tmp_path / "home" / "library",
    }
    for p in roots.values():
        p.mkdir(parents=True, exist_ok=True)
    svc = SkillIntelligenceService(home=tmp_path / "home", agent_root_overrides=roots)
    return svc, roots


def _make_clean_skill(base: Path, name: str, version: str, body: str) -> Path:
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Test skill {name}\nversion: {version}\nlicense: MIT\n---\n{body}\n",
        encoding="utf-8",
    )
    return d


def test_adapters_distinct_roots_and_exclusions(tmp_path: Path) -> None:
    svc, roots = _make_service(tmp_path)
    # Create excluded dirs (.system, .trash, hyatt-secret) inside codex/claude
    _make_clean_skill(roots["codex"], ".system", "1.0", "internal")
    _make_clean_skill(roots["claude"], ".trash", "1.0", "trash")
    _make_clean_skill(roots["claude"], "hyatt-internal-tool", "1.0", "excluded")
    _make_clean_skill(roots["antigravity"], "ag-only-skill", "1.0", "antigravity")
    _make_clean_skill(roots["gemini_cli"], "gem-only-skill", "1.0", "gemini cli")

    disc = svc.discover_local()
    assert disc["installations_indexed"] == 2

    all_ids = {s.skill_id for s in svc.list_skills()}
    assert "ag-only-skill" in all_ids
    assert "gem-only-skill" in all_ids
    assert ".system" not in all_ids
    assert ".trash" not in all_ids
    assert "hyatt-internal-tool" not in all_ids

    # Antigravity and Gemini CLI roots are explicitly distinct
    agents = {a.agent_id: a for a in svc.refresh_agents()}
    assert agents["antigravity"].root_path != agents["gemini_cli"].root_path


def test_unmanaged_skill_never_overwritten_without_explicit_adoption(tmp_path: Path) -> None:
    svc, roots = _make_service(tmp_path)
    # Pre-existing unmanaged user skill in claude
    unmanaged_dir = _make_clean_skill(roots["claude"], "custom-skill", "0.9", "USER ORIGINAL CONTENT")
    svc.discover_local()

    # Ingest newer version into vault and review it
    src_v2 = _make_clean_skill(tmp_path / "src", "custom-skill", "2.0", "CANONICAL V2 CONTENT")
    imp = svc.import_local_directory(src_v2)
    sha2 = imp["version"]["sha256"]
    svc.set_trust_decision(skill_id="custom-skill", version_sha256=sha2, decision="reviewed")

    # Plan WITHOUT adopt_existing -> BLOCKED with unmanaged_exists
    plans = svc.plan_install(skill_id="custom-skill", agent_ids=["claude"])
    assert plans[0].action == "blocked"
    assert plans[0].conflict == "unmanaged_exists"

    # Apply must refuse and preserve original unmanaged bytes untouched
    applied = svc.apply_install(skill_id="custom-skill", agent_ids=["claude"])
    assert applied["results"][0]["status"] == "blocked"
    assert "USER ORIGINAL CONTENT" in (unmanaged_dir / "SKILL.md").read_text(encoding="utf-8")

    # Explicit adoption backs up original unmanaged copy and adopts cleanly
    adopted = svc.apply_install(skill_id="custom-skill", agent_ids=["claude"], adopt_existing=True)
    assert adopted["results"][0]["status"] == "applied"
    inst = adopted["results"][0]["installation"]
    assert inst["ownership"] == "adopted"
    assert inst["backup_path"] and Path(inst["backup_path"]).is_dir()
    assert "CANONICAL V2 CONTENT" in (unmanaged_dir / "SKILL.md").read_text(encoding="utf-8")

    # Rollback restores the original unmanaged content from backup!
    rb = svc.rollback_installation(inst["installation_id"])
    assert rb["ok"] is True
    assert "USER ORIGINAL CONTENT" in (unmanaged_dir / "SKILL.md").read_text(encoding="utf-8")


def test_managed_install_verify_drift_update_rollback_and_sync(tmp_path: Path) -> None:
    svc, roots = _make_service(tmp_path)

    # Ingest v1 and approve
    src = _make_clean_skill(tmp_path / "src", "fastapi-pro", "1.0.0", "FastAPI v1 guidance")
    r1 = svc.import_local_directory(src)
    sha1 = r1["version"]["sha256"]

    # Attempting to apply while unreviewed is blocked unless allow_unreviewed=True
    unrev = svc.apply_install(skill_id="fastapi-pro", agent_ids=["claude", "antigravity"])
    assert all(r["status"] == "blocked" and r["conflict"] == "review_required" for r in unrev["results"])

    svc.set_trust_decision(skill_id="fastapi-pro", version_sha256=sha1, decision="reviewed")
    res = svc.apply_install(skill_id="fastapi-pro", agent_ids=["claude", "antigravity"])
    assert all(r["status"] == "applied" for r in res["results"])
    claude_inst_id = res["results"][0]["installation"]["installation_id"]

    # Verification passes
    ver = svc.verify_installations()
    assert len(ver) == 2
    assert all(v["verified"] is True for v in ver)

    # Introduce drift in claude copy -> verification detects drift!
    claude_md = roots["claude"] / "fastapi-pro" / "SKILL.md"
    claude_md.write_text("tampered", encoding="utf-8")
    ver_drift = svc.verify_installations(agent_id="claude")
    assert ver_drift[0]["verified"] is False
    assert "drift" in ver_drift[0]["message"].lower()

    # Ingest v2, review it, dry-run sync, then apply sync
    (src / "SKILL.md").write_text(
        "---\nname: fastapi-pro\ndescription: FastAPI v2\nversion: 2.0.0\nlicense: MIT\n---\nFastAPI v2 guidance\n",
        encoding="utf-8",
    )
    r2 = svc.import_local_directory(src)
    sha2 = r2["version"]["sha256"]
    svc.set_trust_decision(skill_id="fastapi-pro", version_sha256=sha2, decision="reviewed")

    dry = svc.sync_agents(dry_run=True)
    assert len(dry["plans"]) == 2
    assert all(p["action"] == "update" for p in dry["plans"])

    synced = svc.sync_agents(dry_run=False)
    assert all(a["status"] == "applied" for a in synced["applied"])
    assert "FastAPI v2 guidance" in claude_md.read_text(encoding="utf-8")

    # Rollback fresh install on a third agent removes cleanly without affecting siblings
    _make_clean_skill(roots["codex"], "sibling-skill", "1.0", "keep me")
    codex_apply = svc.apply_install(skill_id="fastapi-pro", agent_ids=["codex"])
    codex_inst_id = codex_apply["results"][0]["installation"]["installation_id"]
    rb_codex = svc.rollback_installation(codex_inst_id)
    assert rb_codex["ok"] is True
    assert not (roots["codex"] / "fastapi-pro").exists()
    assert (roots["codex"] / "sibling-skill" / "SKILL.md").is_file()

    # Rollback updated claude installation restores pre-update backup
    rb_claude = svc.rollback_installation(claude_inst_id)
    assert rb_claude["ok"] is True


def test_duplicate_and_divergence_detection(tmp_path: Path) -> None:
    svc, roots = _make_service(tmp_path)
    _make_clean_skill(roots["claude"], "shared-skill", "1.0", "Version A")
    _make_clean_skill(roots["antigravity"], "shared-skill", "1.1", "Version B DIFFERENT")
    _make_clean_skill(roots["claude"], "same-skill", "1.0", "Identical")
    _make_clean_skill(roots["antigravity"], "same-skill", "1.0", "Identical")

    svc.discover_local()
    dup = svc.repo.detect_duplicates_and_divergence()
    assert dup["duplicated_count"] == 2
    assert dup["divergent_count"] == 1
    assert dup["divergent"][0]["skill_id"] == "shared-skill"
