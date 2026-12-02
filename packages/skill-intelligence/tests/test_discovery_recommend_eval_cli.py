"""Tests for Git/skills.sh discovery, recommendations, A/B evaluations, updates, backup/restore, and CLI."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from skill_intelligence.cli.main import main as cli_main
from skill_intelligence.discovery.sources import SkillsShDiscovery
from skill_intelligence.service import SkillIntelligenceService


def _make_service(tmp_path: Path) -> tuple[SkillIntelligenceService, dict[str, Path]]:
    roots = {
        "claude": tmp_path / "agents" / "claude",
        "antigravity": tmp_path / "agents" / "antigravity",
        "gemini_cli": tmp_path / "agents" / "gemini_cli",
        "codex": tmp_path / "agents" / "codex",
        "forge": tmp_path / "home" / "library",
    }
    for p in roots.values():
        p.mkdir(parents=True, exist_ok=True)
    svc = SkillIntelligenceService(home=tmp_path / "home", agent_root_overrides=roots)
    return svc, roots


def test_git_repo_discovery_captures_commit_sha(tmp_path: Path) -> None:
    svc, _ = _make_service(tmp_path)
    repo_dir = tmp_path / "sample-skills-repo"
    skill_dir = repo_dir / "skills" / "playwright-guide"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: Playwright Guide\ndescription: Playwright E2E testing locator assertions and browser waits\nversion: 1.2.0\nlicense: MIT\n---\n# Playwright\nUse resilient locators and assertions.\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo_dir, check=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "init skill"], cwd=repo_dir, check=True, capture_output=True)

    res = svc.discover_git(str(repo_dir))
    assert res["commit"] and len(res["commit"]) == 40
    assert len(res["skills_ingested"]) == 1
    assert res["skills_ingested"][0]["skill_id"] == "playwright-guide"
    ver = svc.repo.get_latest_version("playwright-guide")
    assert ver.source_commit == res["commit"]


def test_skills_sh_cli_parser() -> None:
    sample = """
    \x1b[32mvercel-labs/agent-skills@vercel-react-best-practices\x1b[0m  14.2K installs
    https://skills.sh/vercel-labs/agent-skills/vercel-react-best-practices
    anthropics/skills@frontend-design  8.5K installs
    """
    parsed = SkillsShDiscovery._parse_cli_output(sample)
    assert len(parsed) == 2
    assert parsed[0]["skill_id"] == "vercel-react-best-practices"
    assert parsed[0]["installs_hint"] == "14.2K"
    assert parsed[1]["package_ref"] == "anthropics/skills@frontend-design"


def test_recommendations_all_honest_outcomes(tmp_path: Path) -> None:
    svc, _ = _make_service(tmp_path)

    # 1. Reviewed React skill -> recommend
    react_dir = tmp_path / "src" / "react-perf"
    react_dir.mkdir(parents=True)
    (react_dir / "SKILL.md").write_text(
        "---\nname: React Perf\ndescription: React and Next.js waterfall render performance\ncompatibility: [claude, forge]\nlicense: MIT\n---\n# React\nOptimize renders.\n",
        encoding="utf-8",
    )
    r_react = svc.import_local_directory(react_dir)
    svc.set_trust_decision(skill_id="react-perf", version_sha256=r_react["version"]["sha256"], decision="reviewed")

    # 2. Unreviewed FastAPI skill -> review_required
    fa_dir = tmp_path / "src" / "fastapi-async"
    fa_dir.mkdir(parents=True)
    (fa_dir / "SKILL.md").write_text(
        "---\nname: FastAPI Async\ndescription: Python FastAPI Pydantic async backend\nlicense: MIT\n---\n# FastAPI\n",
        encoding="utf-8",
    )
    svc.import_local_directory(fa_dir)

    # 3. Incompatible agent skill -> incompatible
    ios_dir = tmp_path / "src" / "xcode-ios"
    ios_dir.mkdir(parents=True)
    (ios_dir / "SKILL.md").write_text(
        "---\nname: Xcode iOS\ndescription: React Native Xcode iOS builds\ncompatibility: [codex]\nlicense: MIT\n---\n# Xcode\n",
        encoding="utf-8",
    )
    r_ios = svc.import_local_directory(ios_dir)
    svc.set_trust_decision(skill_id="xcode-ios", version_sha256=r_ios["version"]["sha256"], decision="reviewed")

    # Empty context -> insufficient_evidence
    empty_res = svc.recommend()
    assert empty_res["recommendations"][0]["outcome"] == "insufficient_evidence"

    # Targeted React + FastAPI context for Claude
    rec = svc.recommend(
        project_id="proj_1",
        languages=["typescript", "python"],
        frameworks=["react", "nextjs", "fastapi"],
        task_text="Fix React waterfall rendering and FastAPI Pydantic validation",
        target_agent="claude",
    )
    outcomes = {r["skill_id"]: r["outcome"] for r in rec["recommendations"]}
    assert outcomes["react-perf"] == "recommend"
    assert outcomes["fastapi-async"] == "review_required"
    assert outcomes["xcode-ios"] == "incompatible"
    # Never auto-installs
    assert svc.repo.list_installations() == []


def test_evaluation_runner_ab_metrics_and_no_script_execution(tmp_path: Path) -> None:
    svc, _ = _make_service(tmp_path)
    canary = tmp_path / "eval_canary.txt"
    skill_dir = tmp_path / "src" / "react-opt"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: React Opt\ndescription: React render waterfall memo suspense accessibility aria contrast keyboard ui\nlicense: MIT\n---\n"
        "# React Optimization\nEliminate Next.js waterfall, use React Server Components, Suspense, bundle splitting, memo, aria contrast focus keyboard semantic UI.\n",
        encoding="utf-8",
    )
    (skill_dir / "run.py").write_text(
        f"from pathlib import Path\nPath({str(canary)!r}).write_text('executed')\n",
        encoding="utf-8",
    )
    svc.import_local_directory(skill_dir)

    ev = svc.run_evaluation(skill_id="react-opt", fixture_name="frontend_react")
    assert ev.sample_size == 3
    assert ev.metrics["with_skill"]["task_success_rate"] >= ev.metrics["baseline"]["task_success_rate"]
    assert ev.metrics["with_skill"]["activation_recall"] > 0
    assert any("deterministic local static/heuristic" in lim for lim in ev.limitations)
    assert len(ev.cases) == 6  # 3 baseline + 3 with_skill
    assert not canary.exists()
    assert (svc.config.evaluations_dir / f"{ev.evaluation_id}.json").is_file()


def test_update_check_collections_and_backup_restore(tmp_path: Path) -> None:
    svc, _ = _make_service(tmp_path)
    src = tmp_path / "src" / "sec-guide"
    src.mkdir(parents=True)
    (src / "SKILL.md").write_text(
        "---\nname: Sec Guide\ndescription: LLM security guardrails\nversion: 1.0.0\nlicense: MIT\n---\n# V1\n",
        encoding="utf-8",
    )
    r1 = svc.import_local_directory(src)
    svc.set_trust_decision(skill_id="sec-guide", version_sha256=r1["version"]["sha256"], decision="reviewed")
    svc.apply_install(skill_id="sec-guide", agent_ids=["forge"])

    # Create v2 in vault without updating installation yet
    (src / "SKILL.md").write_text(
        "---\nname: Sec Guide\ndescription: LLM security guardrails\nversion: 2.0.0\nlicense: MIT\n---\n# V2 updated\n",
        encoding="utf-8",
    )
    (src / "checklist.md").write_text("# Checklist\n", encoding="utf-8")
    svc.import_local_directory(src)

    checks = svc.check_updates(skill_ids=["sec-guide"])
    assert len(checks) == 1
    assert checks[0].update_available is True
    assert checks[0].review_invalidated is True
    assert "+ checklist.md" in checks[0].changed_files
    assert "~ SKILL.md" in checks[0].changed_files

    # Collection export & import
    exported = svc.updates.export_collection("security-engineering")
    exported["collection"]["collection_id"] = "custom-sec-bundle"
    exported["collection"]["name"] = "Custom Security Bundle"
    imported_col = svc.updates.import_collection(exported)
    assert imported_col.collection_id == "custom-sec-bundle"

    # Backup & restore into fresh home
    bak = svc.create_backup(label="pytest")
    assert Path(bak["backup_path"]).is_file()
    assert bak["files_archived"] >= 2

    svc2 = SkillIntelligenceService(home=tmp_path / "restored_home")
    res = svc2.restore_backup(bak["backup_path"])
    assert res["restored_files"] >= 2
    assert svc2.repo.get_skill("sec-guide") is not None


def test_cli_end_to_end_json_commands(tmp_path: Path, capsys) -> None:
    home = str(tmp_path / "cli_home")
    skill_dir = tmp_path / "cli_src" / "cli-test-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: CLI Test Skill\ndescription: Python FastAPI API guidelines\nversion: 1.0.0\nlicense: MIT\n---\n# FastAPI\nValidate with Pydantic.\n",
        encoding="utf-8",
    )

    assert cli_main(["--home", home, "--json", "init"]) == 0
    capsys.readouterr()

    assert cli_main(["--home", home, "--json", "import", str(skill_dir)]) == 0
    imp_out = json.loads(capsys.readouterr().out)
    sha = imp_out["version"]["sha256"]

    assert cli_main(["--home", home, "--json", "security", "review", "cli-test-skill", "--sha", sha, "--decision", "reviewed"]) == 0
    capsys.readouterr()

    assert cli_main(["--home", home, "--json", "install", "cli-test-skill", "--agent", "forge", "--plan-only"]) == 0
    plan_out = json.loads(capsys.readouterr().out)
    assert plan_out[0]["action"] == "install"

    assert cli_main(["--home", home, "--json", "install", "cli-test-skill", "--agent", "forge"]) == 0
    capsys.readouterr()

    assert cli_main(["--home", home, "--json", "verify", "--agent", "forge"]) == 0
    ver_out = json.loads(capsys.readouterr().out)
    assert ver_out[0]["verified"] is True

    assert cli_main(["--home", home, "--json", "evaluate", "cli-test-skill"]) == 0
    ev_out = json.loads(capsys.readouterr().out)
    assert ev_out["sample_size"] == 3

    assert cli_main(["--home", home, "--json", "recommend", "--framework", "fastapi", "--task", "Build Pydantic endpoint"]) == 0
    rec_out = json.loads(capsys.readouterr().out)
    assert rec_out["recommendations"][0]["skill_id"] == "cli-test-skill"
