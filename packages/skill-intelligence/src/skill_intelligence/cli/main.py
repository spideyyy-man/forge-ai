"""Standalone `forge-skills` command-line interface."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, List, Optional, Sequence

from skill_intelligence.adapters.agents import list_adapter_ids
from skill_intelligence.service import SkillIntelligenceService


def _emit(payload: Any, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, default=str))
        return
    if isinstance(payload, dict):
        for k, v in payload.items():
            if isinstance(v, (dict, list)):
                print(f"{k}: {json.dumps(v, default=str)}")
            else:
                print(f"{k}: {v}")
    elif isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                summary = " | ".join(
                    f"{k}={item[k]}"
                    for k in ("skill_id", "name", "agent_id", "trust_status", "ownership", "outcome", "status", "severity")
                    if k in item and item[k] is not None
                )
                print(summary or json.dumps(item, default=str))
            else:
                print(item)
    else:
        print(payload)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="forge-skills",
        description="Global Skill Intelligence Ecosystem CLI for Claude Code, Antigravity, Gemini CLI, Codex, and Forge AI.",
    )
    parser.add_argument("--home", type=str, default=None, help="Override Skill Intelligence home directory.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit machine-readable JSON output.")

    sub = parser.add_subparsers(dest="command", required=True)

    # init
    sub.add_parser("init", help="Initialize ~/.forge/skill-intelligence storage, database, and curated collections.")

    # overview
    sub.add_parser("overview", help="Show registry health, agent detection, trust, and installation counts.")

    # discover
    p_disc = sub.add_parser("discover", help="Discover skills from local agent environments and extra directories.")
    p_disc.add_argument("--extra-root", action="append", default=[], help="Additional local skill root directory.")
    p_disc.add_argument("--materialize", action="store_true", help="Copy discovered skills into immutable version vault.")
    p_disc.add_argument("--scan", action="store_true", help="Run static security scans during discovery.")

    # search
    p_search = sub.add_parser("search", help="Search local registry and remote skills.sh directory.")
    p_search.add_argument("query", help="Search keywords.")
    p_search.add_argument("--source", choices=["local", "skills_sh", "all"], default="all")
    p_search.add_argument("--no-cache", action="store_true")

    # list
    p_list = sub.add_parser("list", help="List skills in the canonical registry.")
    p_list.add_argument("--search", default=None)
    p_list.add_argument("--category", default=None)
    p_list.add_argument("--trust", default=None)
    p_list.add_argument("--agent", default=None)
    p_list.add_argument("--installed-only", action="store_true")
    p_list.add_argument("--limit", type=int, default=200)

    # inspect
    p_insp = sub.add_parser("inspect", help="Inspect skill versions, security reviews, installations, and evaluations.")
    p_insp.add_argument("skill_id")

    # import
    p_imp = sub.add_parser("import", help="Import a skill from a local directory, ZIP file, or Git repository.")
    p_imp.add_argument("source", help="Local skill directory, .zip archive, or Git repo path/URL.")
    p_imp.add_argument("--skill-id", default=None)

    # security
    p_sec = sub.add_parser("security", help="Static security inspection and hash-bound trust review.")
    sec_sub = p_sec.add_subparsers(dest="security_cmd", required=True)
    p_sscan = sec_sub.add_parser("scan", help="Run static security scan on a skill ID or local directory.")
    p_sscan.add_argument("target", help="Registered skill_id or filesystem directory path.")
    p_srep = sec_sub.add_parser("report", help="Show latest security review report(s).")
    p_srep.add_argument("skill_id", nargs="?", default=None)
    p_srev = sec_sub.add_parser("review", help="Record a hash-bound trust decision for a skill version.")
    p_srev.add_argument("skill_id")
    p_srev.add_argument("--sha", required=True, help="Exact version SHA-256 hash.")
    p_srev.add_argument("--decision", required=True, choices=["reviewed", "rejected", "blocked", "unreviewed"])
    p_srev.add_argument("--reviewer", default="owner")
    p_srev.add_argument("--notes", default="")

    # agents & installations
    sub.add_parser("agents", help="Detect and display supported AI-agent environments and capabilities.")
    p_insts = sub.add_parser("installations", help="List tracked installations across agents.")
    p_insts.add_argument("--agent", default=None)
    p_insts.add_argument("--skill", default=None)
    p_insts.add_argument("--ownership", default=None)

    # install
    p_inst = sub.add_parser("install", help="Plan or install a skill into one or more agent environments.")
    p_inst.add_argument("skill_id")
    p_inst.add_argument("--agent", action="append", required=True, choices=list_adapter_ids())
    p_inst.add_argument("--sha", default=None, help="Specific immutable version SHA-256.")
    p_inst.add_argument("--plan-only", action="store_true", help="Dry-run plan without modifying files.")
    p_inst.add_argument("--adopt", action="store_true", help="Explicitly adopt an existing unmanaged copy.")
    p_inst.add_argument("--allow-unreviewed", action="store_true", help="Explicitly install an unreviewed skill.")

    # rollback
    p_rb = sub.add_parser("rollback", help="Roll back a managed/adopted installation using its backup snapshot.")
    p_rb.add_argument("installation_id")

    # sync
    p_sync = sub.add_parser("sync", help="Plan or apply updates across managed agent installations.")
    p_sync.add_argument("--agent", action="append", default=None, choices=list_adapter_ids())
    p_sync.add_argument("--apply", action="store_true", help="Apply planned updates (default is dry-run).")
    p_sync.add_argument("--allow-unreviewed", action="store_true")

    # updates
    p_uc = sub.add_parser("update-check", help="Check installed skills against latest canonical/source versions.")
    p_uc.add_argument("--skill", action="append", default=None)
    p_ul = sub.add_parser("updates", help="List available updates from the latest check.")
    p_ul.add_argument("--all", action="store_true", dest="include_uptodate")

    # recommend
    p_rec = sub.add_parser("recommend", help="Generate explainable skill recommendations for a project/task.")
    p_rec.add_argument("--project-id", default=None)
    p_rec.add_argument("--task", default="")
    p_rec.add_argument("--lang", action="append", default=[])
    p_rec.add_argument("--framework", action="append", default=[])
    p_rec.add_argument("--dep", action="append", default=[])
    p_rec.add_argument("--agent", default=None, choices=list_adapter_ids())
    p_rec.add_argument("--limit", type=int, default=12)

    # evaluate
    p_ev = sub.add_parser("evaluate", help="Run repeatable isolated A/B evaluation for a skill.")
    p_ev.add_argument("skill_id")
    p_ev.add_argument("--sha", default=None)
    p_ev.add_argument("--fixture", default=None)
    p_ev.add_argument("--alternative", default=None)
    p_ev.add_argument("--prompt", action="append", default=[])
    p_ev.add_argument("--mode", choices=["deterministic_static", "live_ollama"], default="deterministic_static")
    p_ev.add_argument("--model", default="deterministic-local-harness")
    p_ev.add_argument("--ollama-url", default="http://127.0.0.1:11434")

    # divergence
    sub.add_parser("divergence", help="Show unified divergence breakdown across agents, source roots, and immutable versions.")

    # collections
    p_col = sub.add_parser("collections", help="List, export, or import curated skill collections.")
    col_sub = p_col.add_subparsers(dest="collections_cmd", required=True)
    col_sub.add_parser("list", help="List collections.")
    p_cexp = col_sub.add_parser("export", help="Export a collection as JSON.")
    p_cexp.add_argument("collection_id")
    p_cimp = col_sub.add_parser("import", help="Import a collection from a JSON file.")
    p_cimp.add_argument("file_path")

    # verify
    p_ver = sub.add_parser("verify", help="Verify installation integrity hashes and managed markers.")
    p_ver.add_argument("--agent", default=None, choices=list_adapter_ids())

    # backup & restore
    p_bak = sub.add_parser("backup", help="Create a verified ZIP backup of the Skill Intelligence registry and vault.")
    p_bak.add_argument("--label", default="manual")
    p_res = sub.add_parser("restore", help="Restore Skill Intelligence state from a backup ZIP archive.")
    p_res.add_argument("backup_zip")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    svc = SkillIntelligenceService(home=args.home)

    try:
        cmd = args.command
        if cmd == "init":
            _emit(svc.initialize(), as_json=args.as_json)
            return 0

        if cmd == "overview":
            _emit(svc.get_overview(), as_json=args.as_json)
            return 0

        if cmd == "discover":
            extra = [Path(p) for p in args.extra_root]
            res = svc.discover_local(
                extra_roots=extra,
                materialize_vault=args.materialize,
                run_security_scan=args.scan,
                actor="cli",
            )
            _emit(res, as_json=args.as_json)
            return 0

        if cmd == "search":
            sources = ("local", "skills_sh") if args.source == "all" else (args.source,)
            res = svc.search(args.query, sources=sources, use_cache=not args.no_cache)
            _emit(res, as_json=args.as_json)
            return 0

        if cmd == "list":
            rows = svc.list_skills(
                search=args.search,
                category=args.category,
                trust_status=args.trust,
                agent_id=args.agent,
                installed_only=args.installed_only,
                limit=args.limit,
            )
            _emit([r.to_dict() for r in rows], as_json=args.as_json)
            return 0

        if cmd == "inspect":
            detail = svc.inspect_skill(args.skill_id)
            if not detail:
                print(f"Skill not found: {args.skill_id}", file=sys.stderr)
                return 2
            _emit(detail, as_json=args.as_json)
            return 0

        if cmd == "import":
            src = args.source
            p = Path(src).expanduser()
            if p.is_file() and p.suffix.lower() == ".zip":
                res = svc.import_zip(p.read_bytes(), filename=p.name, skill_id=args.skill_id, actor="cli")
            elif p.is_dir() and (p / "SKILL.md").is_file():
                res = svc.import_local_directory(p, skill_id=args.skill_id, actor="cli")
            else:
                res = svc.discover_git(src, materialize=True, run_security_scan=True, actor="cli")
            _emit(res, as_json=args.as_json)
            return 0

        if cmd == "security":
            if args.security_cmd == "scan":
                target_path = Path(args.target).expanduser()
                if target_path.is_dir():
                    res = svc.scan_skill(package_path=target_path, actor="cli")
                else:
                    res = svc.scan_skill(skill_id=args.target, actor="cli")
                _emit(res, as_json=args.as_json)
                return 0
            if args.security_cmd == "report":
                reports = svc.repo.list_security_reviews(skill_id=args.skill_id, limit=50)
                _emit([r.to_dict() for r in reports], as_json=args.as_json)
                return 0
            if args.security_cmd == "review":
                rec = svc.set_trust_decision(
                    skill_id=args.skill_id,
                    version_sha256=args.sha,
                    decision=args.decision,
                    reviewer=args.reviewer,
                    notes=args.notes,
                )
                _emit(rec.to_dict(), as_json=args.as_json)
                return 0

        if cmd == "agents":
            agents = svc.refresh_agents()
            _emit([a.to_dict() for a in agents], as_json=args.as_json)
            return 0

        if cmd == "installations":
            insts = svc.repo.list_installations(
                agent_id=args.agent, skill_id=args.skill, ownership=args.ownership
            )
            _emit([i.to_dict() for i in insts], as_json=args.as_json)
            return 0

        if cmd == "install":
            if args.plan_only:
                plans = svc.plan_install(
                    skill_id=args.skill_id,
                    agent_ids=args.agent,
                    version_sha256=args.sha,
                    adopt_existing=args.adopt,
                )
                _emit([p.to_dict() for p in plans], as_json=args.as_json)
                return 0
            res = svc.apply_install(
                skill_id=args.skill_id,
                agent_ids=args.agent,
                version_sha256=args.sha,
                adopt_existing=args.adopt,
                allow_unreviewed=args.allow_unreviewed,
                actor="cli",
            )
            _emit(res, as_json=args.as_json)
            return 0

        if cmd == "rollback":
            res = svc.rollback_installation(args.installation_id, actor="cli")
            _emit(res, as_json=args.as_json)
            return 0 if res.get("ok") else 1

        if cmd == "sync":
            res = svc.sync_agents(
                agent_ids=args.agent,
                dry_run=not args.apply,
                allow_unreviewed=args.allow_unreviewed,
                actor="cli",
            )
            _emit(res, as_json=args.as_json)
            return 0

        if cmd == "update-check":
            checks = svc.check_updates(skill_ids=args.skill, actor="cli")
            _emit([c.to_dict() for c in checks], as_json=args.as_json)
            return 0

        if cmd == "updates":
            checks = svc.repo.list_update_checks(only_available=not args.include_uptodate)
            _emit([c.to_dict() for c in checks], as_json=args.as_json)
            return 0

        if cmd == "recommend":
            res = svc.recommend(
                project_id=args.project_id,
                languages=args.lang,
                frameworks=args.framework,
                dependencies=args.dep,
                task_text=args.task,
                target_agent=args.agent,
                limit=args.limit,
            )
            _emit(res, as_json=args.as_json)
            return 0

        if cmd == "evaluate":
            ev = svc.run_evaluation(
                skill_id=args.skill_id,
                version_sha256=args.sha,
                alternative_skill_id=args.alternative,
                fixture_name=args.fixture,
                custom_prompts=args.prompt,
                mode=args.mode,
                model=args.model,
                ollama_url=args.ollama_url,
                actor="cli",
            )
            _emit(ev.to_dict(), as_json=args.as_json)
            return 0

        if cmd == "divergence":
            _emit(svc.repo.detect_duplicates_and_divergence(), as_json=args.as_json)
            return 0

        if cmd == "collections":
            if args.collections_cmd == "list":
                _emit([c.to_dict() for c in svc.repo.list_collections()], as_json=args.as_json)
                return 0
            if args.collections_cmd == "export":
                _emit(svc.updates.export_collection(args.collection_id), as_json=args.as_json)
                return 0
            if args.collections_cmd == "import":
                payload = json.loads(Path(args.file_path).read_text(encoding="utf-8"))
                rec = svc.updates.import_collection(payload, actor="cli")
                _emit(rec.to_dict(), as_json=args.as_json)
                return 0

        if cmd == "verify":
            _emit(svc.verify_installations(agent_id=args.agent), as_json=args.as_json)
            return 0

        if cmd == "backup":
            _emit(svc.create_backup(label=args.label, actor="cli"), as_json=args.as_json)
            return 0

        if cmd == "restore":
            _emit(svc.restore_backup(args.backup_zip, actor="cli"), as_json=args.as_json)
            return 0

        return 1
    except Exception as exc:
        if args.as_json:
            print(json.dumps({"error": str(exc)}))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
