# Global Skill Intelligence — Architecture

**Status:** Implemented (Standalone Core + Forge API + Forge Web)

## System Boundaries

```text
packages/skill-intelligence/        Standalone Python package + `forge-skills` CLI
  └── src/skill_intelligence/
      ├── core/                     Config, platform paths, canonical IDs, hashing, errors
      ├── storage/                  SQLite connection, WAL concurrency, versioned migrations
      ├── registry/                 Normalized repositories for Skills, Versions, Sources, Collections, Logs
      ├── discovery/                Multi-source discovery (local roots, Git, skills.sh CLI, Forge ZIP)
      ├── security/                 Static scanner, traversal/symlink checks, secret/script detection, hash-bound trust
      ├── adapters/                 Common SkillAdapter interface + Claude, Antigravity, Gemini CLI, Codex, Forge Runtime
      ├── distribution/             Immutable version library, dry-run install plans, backup, atomic staging, rollback
      ├── recommendations/          Deterministic, explainable project- and task-aware recommendation engine
      ├── evaluation/               Repeatable local A/B benchmark runner (baseline vs skill) with honest metrics
      ├── updates/                  Upstream update monitor, content diffs, hash-invalidation, collections & bundles
      └── cli/                      Standalone `forge-skills` CLI (text + `--json` output)

apps/api/app/api/skill_intelligence.py   Authenticated `/v1/*` routes wrapping the standalone core + Forge Project Map
apps/api/app/api/skills.py               Preserved legacy `/api/skills/*` runtime endpoints (100% backward compatible)
apps/web/src/app/skills/                 Forge Skill Intelligence Center (Overview, Discover, Library, Agents, Security, Updates, Evaluations)
```

## Global Local-First Storage (`~/.forge/skill-intelligence/`)

```text
~/.forge/skill-intelligence/
├── config/               config.json (optional overrides; zero secrets)
├── registry/             registry.db (SQLite, WAL mode, schema_migrations table)
├── library/              Canonical skill metadata mirrors
├── versions/             Immutable content-addressed packages: <skill_id>/<sha256[:16]>/
├── installations/        Installation manifests and ownership markers (.forge-skill-managed.json)
├── security-reports/     Persisted static security scan JSON reports
├── evaluations/          Persisted benchmark evaluation run JSON records
├── backups/              Pre-install / pre-update timestamped rollback snapshots
└── cache/                Bounded TTL discovery/search caches
```

## Core Design Principles

1. **Local-first & Standalone:** Operates completely independently of Forge API, Forge Web, cloud DBs, or vector stores.
2. **Preserve Existing Work:** Unmanaged user installations and symlinks/junctions are detected and catalogued read-only; never overwritten automatically.
3. **Immutable Versions & Hash-Bound Trust:** Any file modification produces a new SHA-256 hash, a new immutable `SkillVersion`, and invalidates prior `reviewed` trust decisions (`stale_review`).
4. **Defense-in-Depth Security:** Untrusted skill instructions cannot elevate permissions; skill scripts are inventoried and flagged, never executed.
5. **Backward Compatibility:** Existing `/api/skills/*` endpoints and Forge's bounded `apps/api/app/skills/runtime.py` progressive loader remain intact.
