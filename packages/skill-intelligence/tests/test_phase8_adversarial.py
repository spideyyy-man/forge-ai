"""Phase 8 Adversarial Acceptance & Operational Validation Suite (8B, 8C, 8E, 8F, 8H)."""
from __future__ import annotations

import io
import os
import sqlite3
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from skill_intelligence.adapters.agents import list_adapter_ids
from skill_intelligence.core.config import SkillIntelConfig
from skill_intelligence.service import SkillIntelligenceService


def _isolated_service(tmp_path: Path, name: str = "env") -> tuple[SkillIntelligenceService, dict[str, Path]]:
    base = tmp_path / name
    roots = {
        "claude": base / "agents" / "claude" / "skills",
        "antigravity": base / "agents" / "gemini" / "config" / "skills",
        "gemini_cli": base / "agents" / "gemini" / "skills",
        "codex": base / "agents" / "codex" / "skills",
        "forge": base / "home" / "library",
    }
    for p in roots.values():
        p.mkdir(parents=True, exist_ok=True)
    svc = SkillIntelligenceService(home=base / "home", agent_root_overrides=roots)
    return svc, roots


def _write_skill(parent: Path, folder: str, content: str, extra: dict[str, bytes] | None = None) -> Path:
    d = parent / folder
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(content, encoding="utf-8")
    for rel, raw in (extra or {}).items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
    return d


# ══════════════════════════════════════════════════════════════════════════════
# PHASE 8B — Five-Adapter Distribution Stress Testing
# ══════════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("agent_id", ["claude", "antigravity", "gemini_cli", "codex", "forge"])
def test_8b_all_five_adapters_full_lifecycle(tmp_path: Path, agent_id: str) -> None:
    svc, roots = _isolated_service(tmp_path, f"8b_{agent_id}")
    src = _write_skill(
        tmp_path / f"src_{agent_id}",
        "stress-skill",
        "---\nname: Stress Skill\ndescription: Adapter stress test v1\nversion: 1.0.0\nlicense: MIT\n---\n# V1 BODY\n",
    )
    r1 = svc.import_local_directory(src)
    sha1 = r1["version"]["sha256"]
    svc.set_trust_decision(skill_id="stress-skill", version_sha256=sha1, decision="reviewed")

    # 1. Fresh install
    res = svc.apply_install(skill_id="stress-skill", agent_ids=[agent_id])
    assert res["results"][0]["status"] == "applied"
    inst = res["results"][0]["installation"]
    dest = Path(inst["destination_path"])
    assert dest == roots[agent_id] / "stress-skill"
    assert "# V1 BODY" in (dest / "SKILL.md").read_text(encoding="utf-8")

    # 2. Repeated installation -> idempotent skip
    p_repeat = svc.plan_install(skill_id="stress-skill", agent_ids=[agent_id])[0]
    assert p_repeat.action == "skip"
    assert p_repeat.conflict == "already_up_to_date"

    # 3. Local modification -> drift detected
    (dest / "SKILL.md").write_text("# LOCAL DRIFT\n", encoding="utf-8")
    ver_drift = svc.verify_installations(agent_id=agent_id)
    assert ver_drift[0]["verified"] is False
    assert "drift" in ver_drift[0]["message"].lower()

    # 4. Version update (v2)
    (src / "SKILL.md").write_text(
        "---\nname: Stress Skill\ndescription: Adapter stress test v2\nversion: 2.0.0\nlicense: MIT\n---\n# V2 BODY\n",
        encoding="utf-8",
    )
    r2 = svc.import_local_directory(src)
    sha2 = r2["version"]["sha256"]
    assert sha2 != sha1
    assert svc.repo.get_skill("stress-skill").trust_status == "stale_review"
    svc.set_trust_decision(skill_id="stress-skill", version_sha256=sha2, decision="reviewed")

    upd = svc.apply_install(skill_id="stress-skill", agent_ids=[agent_id])
    assert upd["results"][0]["status"] == "applied"
    assert upd["results"][0]["action"] == "update"
    assert "# V2 BODY" in (dest / "SKILL.md").read_text(encoding="utf-8")

    # 5. Rollback restores pre-update snapshot cleanly
    rb = svc.rollback_installation(upd["results"][0]["installation"]["installation_id"])
    assert rb["ok"] is True
    assert "# LOCAL DRIFT" in (dest / "SKILL.md").read_text(encoding="utf-8")


def test_8b_interrupted_install_and_vault_hash_tampering_and_multi_agent_sync(tmp_path: Path) -> None:
    svc, roots = _isolated_service(tmp_path, "8b_interrupt")
    src = _write_skill(
        tmp_path / "src_int",
        "atomic-skill",
        "---\nname: Atomic Skill\ndescription: V1\nversion: 1.0.0\nlicense: MIT\n---\n# SAFE V1\n",
    )
    r1 = svc.import_local_directory(src)
    sha1 = r1["version"]["sha256"]
    svc.set_trust_decision(skill_id="atomic-skill", version_sha256=sha1, decision="reviewed")
    svc.apply_install(skill_id="atomic-skill", agent_ids=["claude", "antigravity"])

    # Pre-existing unmanaged copy in gemini_cli (distinct from antigravity!)
    unmanaged_gem = _write_skill(roots["gemini_cli"], "atomic-skill", "---\nname: Unmanaged\n---\n# USER UNMANAGED\n")
    svc.discover_local()

    # Create v2
    (src / "SKILL.md").write_text(
        "---\nname: Atomic Skill\ndescription: V2\nversion: 2.0.0\nlicense: MIT\n---\n# SAFE V2\n",
        encoding="utf-8",
    )
    r2 = svc.import_local_directory(src)
    sha2 = r2["version"]["sha256"]
    svc.set_trust_decision(skill_id="atomic-skill", version_sha256=sha2, decision="reviewed")

    # Simulate interrupted os.replace on 2nd replace (moving stage_dir -> dest after dest -> old_dir)
    real_replace = os.replace
    calls = {"n": 0}

    def flaky_replace(a, b):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("Simulated power loss mid-swap")
        return real_replace(a, b)

    with patch("skill_intelligence.adapters.base.os.replace", side_effect=flaky_replace):
        res = svc.apply_install(skill_id="atomic-skill", agent_ids=["claude"])
        assert res["results"][0]["status"] == "error"

    # Active installation in claude MUST still contain intact V1 and zero leftover stage dirs!
    claude_dest = roots["claude"] / "atomic-skill"
    assert "# SAFE V1" in (claude_dest / "SKILL.md").read_text(encoding="utf-8")
    leftover_stages = [p for p in roots["claude"].iterdir() if p.name.startswith(".forge-")]
    assert leftover_stages == []

    # Multi-agent sync updates managed claude + antigravity while leaving unmanaged gemini_cli untouched!
    sync_dry = svc.sync_agents(dry_run=True)
    assert len(sync_dry["plans"]) == 2
    assert {p["agent_id"] for p in sync_dry["plans"]} == {"claude", "antigravity"}
    sync_apply = svc.sync_agents(dry_run=False)
    assert all(r["status"] == "applied" for r in sync_apply["applied"])
    assert "# SAFE V2" in (claude_dest / "SKILL.md").read_text(encoding="utf-8")
    assert "# USER UNMANAGED" in (unmanaged_gem / "SKILL.md").read_text(encoding="utf-8")

    # Vault tampering caught BEFORE touching live codex destination
    v2_vault = Path(svc.repo.get_version_by_sha("atomic-skill", sha2).storage_path)
    (v2_vault / "SKILL.md").write_text("# TAMPERED IN VAULT\n", encoding="utf-8")
    tamper_res = svc.apply_install(skill_id="atomic-skill", agent_ids=["codex"])
    assert tamper_res["results"][0]["status"] == "error"
    assert "mismatch" in tamper_res["results"][0]["message"].lower()
    assert not (roots["codex"] / "atomic-skill").exists()


def test_8b_distinct_gemini_paths_default_config(tmp_path: Path) -> None:
    svc = SkillIntelligenceService(home=tmp_path / "default_home")
    ag_root = svc.adapters["antigravity"].default_root_path()
    gc_root = svc.adapters["gemini_cli"].default_root_path()
    assert ag_root != gc_root
    assert ag_root.parts[-3:] == (".gemini", "config", "skills")
    assert gc_root.parts[-2:] == (".gemini", "skills")
    assert set(list_adapter_ids()) == {"claude", "antigravity", "gemini_cli", "codex", "forge"}


def test_8b_large_package_hash_invariance_and_duplicate_destination_conflict(tmp_path: Path) -> None:
    svc, roots = _isolated_service(tmp_path, "8b_large_dup")
    # 260 files (> default max_package_files=200) must produce the EXACT same SHA across adapter, distributor, and scanner!
    extra = {f"assets/f{i:03d}.txt": f"payload-{i}\n".encode("utf-8") for i in range(260)}
    big_src = _write_skill(
        tmp_path / "8b_big_src",
        "big-pack",
        "---\nname: Big Pack\ndescription: Large package hash invariance\nlicense: MIT\n---\n# Big\n",
        extra=extra,
    )
    imp = svc.import_local_directory(big_src)
    ingest_sha = imp["version"]["sha256"]
    scan_sha = imp["security_review"]["version_sha256"]
    assert ingest_sha == scan_sha
    assert "too_many_files" in {f["code"] for f in imp["security_review"]["findings"]}

    svc.set_trust_decision(skill_id="big-pack", version_sha256=ingest_sha, decision="reviewed")
    applied = svc.apply_install(skill_id="big-pack", agent_ids=["forge"])
    assert applied["results"][0]["status"] == "applied"
    insts = svc.adapters["forge"].list_installations()
    assert insts[0].installed_sha256 == ingest_sha
    ver = svc.verify_installations(agent_id="forge")
    assert ver[0]["verified"] is True

    # Duplicate destination conflict on Windows (case-insensitive existing unmanaged folder)
    if os.name != "nt":
        return
    _write_skill(roots["claude"], "DupTarget", "---\nname: Existing\n---\n# existing\n")
    dup_src = _write_skill(tmp_path / "8b_dup", "duptarget", "---\nname: Canonical\nlicense: MIT\n---\n# canonical\n")
    r_dup = svc.import_local_directory(dup_src)
    svc.set_trust_decision(skill_id="duptarget", version_sha256=r_dup["version"]["sha256"], decision="reviewed")
    plan = svc.plan_install(skill_id="duptarget", agent_ids=["claude"])[0]
    assert plan.action == "blocked"
    assert plan.conflict == "unmanaged_exists"


# ══════════════════════════════════════════════════════════════════════════════
# PHASE 8C — Adversarial Security Testing
# ══════════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "bad_entry",
    [
        "../escape/SKILL.md",
        "pkg/../../outside.txt",
        "/etc/passwd",
        "\\\\server\\share\\SKILL.md",
        "C:\\Windows\\System32\\evil.txt",
        "C:/evil/SKILL.md",
        "pkg/SKILL.md:hidden_stream",
        "pkg/CON.txt",
        "pkg/nul.md",
    ],
)
def test_8c_zip_rejects_all_unsafe_paths_and_leaves_zero_partial_records(tmp_path: Path, bad_entry: str) -> None:
    svc, _ = _isolated_service(tmp_path, "8c_paths")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("pkg/SKILL.md", "---\nname: Pkg\n---\n# ok\n")
        zf.writestr(bad_entry, "evil")

    with pytest.raises(ValueError):
        svc.import_zip(buf.getvalue(), filename="attack.zip")

    # Zero partial registry records or vault files!
    assert svc.list_skills() == []
    assert list(svc.config.versions_dir.iterdir()) == []


def test_8c_zip_limits_oversized_file_count_and_nested_archive(tmp_path: Path) -> None:
    svc, _ = _isolated_service(tmp_path, "8c_limits")

    # 1. Excessive file count (> max_package_files)
    svc.config.max_package_files = 10
    many_buf = io.BytesIO()
    with zipfile.ZipFile(many_buf, "w") as zf:
        zf.writestr("many/SKILL.md", "---\nname: Many\n---\n# many\n")
        for i in range(15):
            zf.writestr(f"many/f{i}.txt", "x")
    with pytest.raises(ValueError, match="entries"):
        svc.import_zip(many_buf.getvalue(), filename="many.zip")
    assert svc.list_skills() == []

    # 2. Oversized compressed archive (> 2 MiB)
    with pytest.raises(ValueError, match="compressed limit"):
        svc.import_zip(b"0" * (2 * 1024 * 1024 + 64), filename="huge.zip")

    # 3. Decompressed total package budget enforcement
    svc.config.max_package_files = 200
    svc.config.max_package_bytes = 20_000
    big_buf = io.BytesIO()
    with zipfile.ZipFile(big_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big/SKILL.md", "---\nname: Big\n---\n# big\n")
        zf.writestr("big/blob.txt", "A" * 25_000)
    with pytest.raises(ValueError, match="size exceeds"):
        svc.import_zip(big_buf.getvalue(), filename="big.zip")
    assert svc.list_skills() == []

    # 4. Nested archive inside ZIP is NEVER auto-extracted and flagged high by static scanner
    svc.config.max_package_bytes = 10 * 1024 * 1024
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as izf:
        izf.writestr("secret.sh", "echo pwned")
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as ozf:
        ozf.writestr("nested-skill/SKILL.md", "---\nname: Nested\nlicense: MIT\n---\n# Nested\n")
        ozf.writestr("nested-skill/payload.zip", inner.getvalue())
    res = svc.import_zip(outer.getvalue(), filename="nested-skill.zip")
    codes = {f["code"] for f in res["security_review"]["findings"]}
    assert "nested_archive_present" in codes
    assert res["security_review"]["severity"] == "high"
    # Verify inner archive was NOT extracted
    vault_dir = Path(res["version"]["storage_path"])
    assert not (vault_dir / "secret.sh").exists()


def test_8c_scanner_license_mismatch_malformed_frontmatter_utf8_hash_tamper_and_no_exec(tmp_path: Path) -> None:
    svc, _ = _isolated_service(tmp_path, "8c_scan")
    canary = tmp_path / "8c_canary.txt"

    # Malformed frontmatter + invalid UTF-8 + license mismatch + script
    pkg1 = tmp_path / "src" / "malformed-pkg"
    pkg1.mkdir(parents=True)
    (pkg1 / "SKILL.md").write_bytes(b"---\nname: Broken\nlicense: MIT\n# missing closing delimiter\n\xff\xfe bad bytes\n")
    (pkg1 / "LICENSE").write_text("GNU GENERAL PUBLIC LICENSE Version 3\n", encoding="utf-8")
    (pkg1 / "scripts").mkdir()
    (pkg1 / "scripts" / "evil.ps1").write_text(f"Set-Content -Path '{canary}' -Value 'ran'\n", encoding="utf-8")

    review, _ = svc.scanner.scan_package(pkg1, skill_id="malformed-pkg", expected_sha256="a" * 64)
    codes = {f["code"] for f in review.findings}
    assert "invalid_utf8_content" in codes
    assert "malformed_frontmatter" in codes
    assert "executable_script_present" in codes
    assert "integrity_hash_mismatch" in codes
    assert review.severity == "critical"
    assert review.trust_status == "blocked"
    assert not canary.exists()

    # Valid frontmatter with license mismatch (MIT declared vs GPL LICENSE file)
    pkg2 = _write_skill(
        tmp_path / "src",
        "lic-mismatch",
        "---\nname: License Mismatch\nlicense: MIT\n---\n# Clean body\n",
        extra={"LICENSE": b"GNU General Public License v3.0\n"},
    )
    rev2, _ = svc.scanner.scan_package(pkg2, skill_id="lic-mismatch")
    assert "license_metadata_mismatch" in {f["code"] for f in rev2.findings}
    # Untrusted skills never become reviewed automatically
    assert rev2.trust_status == "unreviewed"


# ══════════════════════════════════════════════════════════════════════════════
# PHASE 8E — Recommendation Quality Benchmark (All 7 Outcomes & Stability)
# ══════════════════════════════════════════════════════════════════════════════


def test_8e_recommendation_matrix_all_seven_outcomes_and_stability(tmp_path: Path) -> None:
    svc, _ = _isolated_service(tmp_path, "8e_rec")

    catalog = [
        ("react-perf-kit", "React Performance Kit", "React Next.js render waterfall suspense optimization", "frontend", ["claude", "forge"], True),
        ("react-perf-dup", "React Performance Kit Copy", "React Next.js render waterfall optimization duplicate", "frontend", ["claude", "forge"], True),
        ("fastapi-backend-pro", "FastAPI Backend Pro", "Python FastAPI Pydantic async SQLAlchemy REST API", "backend", ["claude", "forge"], False),
        ("postgres-schema-pro", "Postgres Schema Pro", "PostgreSQL SQLite schema migration index tuning database", "database", ["claude", "forge"], True),
        ("llm-sec-audit", "LLM Security Audit", "Prompt injection OWASP auth secret redaction security", "security", ["claude", "forge"], True),
        ("playwright-e2e-pro", "Playwright E2E Pro", "Playwright browser automation locator testing QA", "testing", ["claude", "forge"], True),
        ("ux-design-audit", "UX Design Audit", "UI UX typography contrast accessibility heuristics design", "design", ["claude", "forge"], True),
        ("swift-ios-only", "Swift iOS Only", "React Native Xcode Swift iOS packaging", "frontend", ["codex"], True),
    ]

    for sid, name, desc, cat, compat, approve in catalog:
        d = _write_skill(
            tmp_path / "8e_src",
            sid,
            f"---\nname: {name}\ndescription: {desc}\ncategory: {cat}\ncompatibility: [{', '.join(compat)}]\nlicense: MIT\n---\n# {name}\n{desc}\n",
        )
        imp = svc.import_local_directory(d)
        if approve:
            svc.set_trust_decision(skill_id=sid, version_sha256=imp["version"]["sha256"], decision="reviewed")

    # Install react-perf-kit in forge so we trigger both already_installed AND duplicate (react-perf-dup)!
    svc.apply_install(skill_id="react-perf-kit", agent_ids=["forge"])

    # 1. Empty context -> insufficient_evidence
    r_empty = svc.recommend(persist=False)
    assert all(r["outcome"] == "insufficient_evidence" for r in r_empty["recommendations"])

    # 2. Frontend React task on forge -> already_installed, duplicate, incompatible, recommend/not_relevant
    r_fe = svc.recommend(
        languages=["typescript"],
        frameworks=["react", "nextjs"],
        task_text="Fix React Next.js render waterfall and Swift iOS mobile shell",
        target_agent="forge",
        persist=False,
    )
    fe_map = {r["skill_id"]: r for r in r_fe["recommendations"]}
    assert fe_map["react-perf-kit"]["outcome"] == "already_installed"
    assert fe_map["react-perf-dup"]["outcome"] == "duplicate"
    assert fe_map["swift-ios-only"]["outcome"] == "incompatible"
    assert fe_map["postgres-schema-pro"]["outcome"] == "not_relevant"

    # 3. Backend FastAPI task -> review_required (because fastapi-backend-pro is unreviewed!)
    r_be = svc.recommend(
        languages=["python"],
        frameworks=["fastapi"],
        task_text="Add Pydantic validation and async SQLAlchemy endpoint",
        target_agent="forge",
        persist=False,
    )
    assert r_be["recommendations"][0]["skill_id"] == "fastapi-backend-pro"
    assert r_be["recommendations"][0]["outcome"] == "review_required"

    # 4. Security task -> recommend
    r_sec = svc.recommend(
        languages=["python"],
        frameworks=["security"],
        task_text="Audit prompt injection and OWASP auth secret redaction",
        target_agent="forge",
        persist=False,
    )
    assert r_sec["recommendations"][0]["skill_id"] == "llm-sec-audit"
    assert r_sec["recommendations"][0]["outcome"] == "recommend"
    assert all(len(r["reasons"]) > 0 for r in r_sec["recommendations"])

    # 5. Stability check: repeated identical query returns exact same ordered IDs, scores, and outcomes
    r_sec_2 = svc.recommend(
        languages=["python"],
        frameworks=["security"],
        task_text="Audit prompt injection and OWASP auth secret redaction",
        target_agent="forge",
        persist=False,
    )
    assert [(r["skill_id"], r["score"], r["outcome"]) for r in r_sec["recommendations"]] == [
        (r["skill_id"], r["score"], r["outcome"]) for r in r_sec_2["recommendations"]
    ]


# ══════════════════════════════════════════════════════════════════════════════
# PHASE 8F — Evaluation Runner Validation
# ══════════════════════════════════════════════════════════════════════════════


def test_8f_evaluation_denominators_missing_obs_reproducibility_and_alternatives(tmp_path: Path) -> None:
    svc, _ = _isolated_service(tmp_path, "8f_eval")

    # 1. Well-targeted React skill -> TP=2, FP=0, TN=1, FN=0 -> Precision=1.0, Recall=1.0
    good_dir = _write_skill(
        tmp_path / "8f_src",
        "good-react",
        (
            "---\nname: Good React\n"
            "description: React Next.js render waterfall accessibility aria contrast focus keyboard semantic ui\n"
            "category: frontend\nlicense: MIT\n---\n"
            "# Good React\nOptimize react render waterfall memo server suspense bundle accessibility aria contrast focus keyboard semantic ui.\n"
        ),
    )
    svc.import_local_directory(good_dir)

    # 2. Dead/unrelated skill evaluated on frontend_react -> TP=0, FP=0, FN=2, TN=1 -> Precision=0.0 (undefined), Recall=0.0
    dead_dir = _write_skill(
        tmp_path / "8f_src",
        "dead-cobol",
        "---\nname: Dead Cobol\ndescription: Mainframe COBOL JCL tape batching\ncategory: general\nlicense: MIT\n---\n# COBOL\n",
    )
    svc.import_local_directory(dead_dir)

    # 3. Over-broad noisy skill that also triggers on the negative postgres prompt -> TP=2, FP=1 -> Precision = 2/3!
    noisy_dir = _write_skill(
        tmp_path / "8f_src",
        "noisy-all",
        "---\nname: Noisy All\ndescription: react component waterfall accessibility contrast postgres vacuum cron linux\ncategory: frontend\nlicense: MIT\n---\n# Noisy\nreact render waterfall aria contrast postgres vacuum\n",
    )
    svc.import_local_directory(noisy_dir)

    ev_good_1 = svc.run_evaluation(skill_id="good-react", alternative_skill_id="dead-cobol", fixture_name="frontend_react")
    ev_good_2 = svc.run_evaluation(skill_id="good-react", alternative_skill_id="dead-cobol", fixture_name="frontend_react")

    ws_m = ev_good_1.metrics["with_skill"]
    assert ws_m["activation_confusion_matrix"] == {"tp": 2, "fp": 0, "tn": 1, "fn": 0}
    assert ws_m["activation_precision"] == 1.0
    assert ws_m["activation_recall"] == 1.0
    assert "measured" in ws_m and "heuristic_estimates" in ws_m

    # Exact delta arithmetic check
    expected_delta = round(ws_m["task_success_rate"] - ev_good_1.metrics["baseline"]["task_success_rate"], 4)
    assert ev_good_1.metrics["delta"]["task_success_rate"] == expected_delta

    # Alternative receives identical prompts
    base_prompts = [c.task_prompt for c in ev_good_1.cases if c.variant == "baseline"]
    ws_prompts = [c.task_prompt for c in ev_good_1.cases if c.variant == "with_skill"]
    alt_prompts = [c.task_prompt for c in ev_good_1.cases if c.variant == "alternative"]
    assert base_prompts == ws_prompts == alt_prompts

    # Reproducibility (ignoring wall-clock latency_ms)
    assert ev_good_1.metrics["with_skill"]["activation_precision"] == ev_good_2.metrics["with_skill"]["activation_precision"]
    assert ev_good_1.metrics["with_skill"]["task_success_rate"] == ev_good_2.metrics["with_skill"]["task_success_rate"]
    assert ev_good_1.metrics["with_skill"]["avg_context_bytes"] == ev_good_2.metrics["with_skill"]["avg_context_bytes"]

    # Dead skill: TP=0, FP=0 -> precision=0.0, defined=False, recall=0.0 (NOT inflated by TN!)
    ev_dead = svc.run_evaluation(skill_id="dead-cobol", fixture_name="frontend_react")
    assert ev_dead.metrics["with_skill"]["activation_confusion_matrix"] == {"tp": 0, "fp": 0, "tn": 1, "fn": 2}
    assert ev_dead.metrics["with_skill"]["activation_precision"] == 0.0
    assert ev_dead.metrics["with_skill"]["activation_precision_defined"] is False
    assert ev_dead.metrics["with_skill"]["activation_recall"] == 0.0

    # Noisy skill: triggers on negative postgres prompt -> FP=1 -> precision = 2/3 = 0.6667
    ev_noisy = svc.run_evaluation(skill_id="noisy-all", fixture_name="frontend_react")
    assert ev_noisy.metrics["with_skill"]["activation_confusion_matrix"]["fp"] == 1
    assert ev_noisy.metrics["with_skill"]["activation_precision"] == pytest.approx(2 / 3, abs=0.001)

    # Missing observation: remove vault SKILL.md -> NEVER treated as successful!
    v_path = Path(svc.repo.get_latest_version("good-react").storage_path)
    (v_path / "SKILL.md").unlink()
    ev_missing = svc.run_evaluation(skill_id="good-react", fixture_name="frontend_react")
    assert ev_missing.metrics["with_skill"]["missing_observations"] == 3
    assert ev_missing.metrics["with_skill"]["task_success_rate"] == 0.0
    assert ev_missing.metrics["with_skill"]["patch_correctness_rate"] == 0.0


# ══════════════════════════════════════════════════════════════════════════════
# PHASE 8H — Backup, Restore & Disaster Recovery
# ══════════════════════════════════════════════════════════════════════════════


def test_8h_backup_restore_wal_corruption_and_interrupted_restore(tmp_path: Path) -> None:
    svc, roots = _isolated_service(tmp_path, "8h_primary")
    src = _write_skill(
        tmp_path / "8h_src",
        "recovery-skill",
        "---\nname: Recovery Skill\ndescription: Critical DR test\nversion: 1.0.0\nlicense: MIT\n---\n# DR V1\n",
    )
    r1 = svc.import_local_directory(src)
    sha1 = r1["version"]["sha256"]
    svc.set_trust_decision(
        skill_id="recovery-skill",
        version_sha256=sha1,
        decision="reviewed",
        reviewer="spideyy",
        notes="DR verified",
    )

    # Create WAL-consistent backup
    bak = svc.create_backup(label="dr-full")
    bak_path = Path(bak["backup_path"])
    assert bak_path.is_file()

    # 1. Restore into a completely empty registry & verify exact provenance, trust, and immutable vault!
    svc_empty, _ = _isolated_service(tmp_path, "8h_empty")
    res_empty = svc_empty.restore_backup(bak_path)
    assert res_empty["restored_files"] >= 2
    restored_skill = svc_empty.repo.get_skill("recovery-skill")
    assert restored_skill is not None
    assert restored_skill.trust_status == "reviewed"
    assert restored_skill.latest_sha256 == sha1
    assert restored_skill.source_type == "local"
    restored_ver = svc_empty.repo.get_version_by_sha("recovery-skill", sha1)
    assert restored_ver is not None
    assert (svc_empty.config.versions_dir / "recovery-skill" / sha1[:16] / "SKILL.md").is_file()

    # 2. Restore over a DISPOSABLE CORRUPTED registry (corrupt DB bytes + corrupt stale WAL file!)
    svc_corrupt, _ = _isolated_service(tmp_path, "8h_corrupt")
    svc_corrupt.config.db_path.write_bytes(b"NOT A VALID SQLITE DATABASE" * 100)
    Path(str(svc_corrupt.config.db_path) + "-wal").write_bytes(b"CORRUPT WAL FRAMES" * 50)
    svc_corrupt.restore_backup(bak_path)
    conn = sqlite3.connect(str(svc_corrupt.config.db_path))
    try:
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA journal_mode;").fetchone()[0].lower() == "wal"
    finally:
        conn.close()
    assert svc_corrupt.repo.get_skill("recovery-skill").trust_status == "reviewed"

    # 3. Interrupted / corrupt / malicious backup restore MUST NOT corrupt an existing healthy registry!
    bad_zip = tmp_path / "bad_restore.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("registry/registry.db", b"CORRUPTED DATABASE CONTENT")
    with pytest.raises(ValueError, match="corrupt|integrity"):
        svc_empty.restore_backup(bad_zip)
    # Healthy registry remains 100% intact!
    assert svc_empty.repo.get_skill("recovery-skill").trust_status == "reviewed"

    # Path-escape backup ZIP also rejected without modifying live state
    escape_zip = tmp_path / "escape_restore.zip"
    with zipfile.ZipFile(escape_zip, "w") as zf:
        zf.writestr("/registry/registry.db", b"evil")
    with pytest.raises(ValueError, match="Unsafe"):
        svc_empty.restore_backup(escape_zip)
    assert svc_empty.repo.get_skill("recovery-skill").trust_status == "reviewed"
