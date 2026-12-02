# FORGE AI — Global Skill Intelligence Changelog

## v0.1.0 — Initial Autonomous Delivery (2026-12-02)

### Added
- **Standalone Python Package (`packages/skill-intelligence/`)**:
  - `core/`: platform-aware storage config (`~/.forge/skill-intelligence` / `FORGE_SKILL_INTEL_HOME`), 12 normalized domain dataclasses, deterministic SHA-256 package hashing, zero-dependency YAML frontmatter parser, category inference.
  - `storage/`: WAL-mode SQLite database with repeatable `schema_migrations`.
  - `registry/`: full repository CRUD for all 12 tables, immutable revision tracking, automatic `stale_review` invalidation on hash change, duplicate/divergence analyzer, and 8 default curated skill collections.
  - `security/`: deterministic static security scanner (traversal, symlink escape, reserved filenames, scripts, binaries, dependencies, URLs, prompt-injection rules, secret-leak rules, license check, JSON reports; never executes scripts).
  - `adapters/`: `SkillAdapter` ABC + 5 concrete adapters (`ClaudeAdapter`, `AntigravityAdapter`, `GeminiCliAdapter`, `CodexAdapter`, `ForgeRuntimeAdapter`) with explicit unmanaged copy preservation, staged atomic swap, backup creation, verification, and rollback.
  - `distribution/`: immutable version vault (`versions/<skill_id>/<sha[:16]>/`), safe ZIP importer, dry-run install planning, explicit adoption, multi-agent sync, verification, and rollback.
  - `discovery/`: read-only local agent & root discovery, shallow/hooks-disabled Git repository discovery with commit SHA provenance, cached/bounded `skills.sh` CLI discovery.
  - `recommendations/`: deterministic Project Map + task context recommender with 7 honest outcome labels and zero auto-install behavior.
  - `evaluation/`: repeatable isolated local A/B benchmark runner (`baseline` vs `with_skill` vs `alternative`) recording full multi-metric deltas, sample size, and explicit limitations without executing skill scripts.
  - `updates/`: update check diffing (`+`/`~`/`-`), compatibility drift & review invalidation detection, ecosystem health reporting, collection export/import, and verified ZIP backup/restore.
  - `cli/`: standalone `forge-skills` CLI with `--json` and `--home` support across all workflows.
- **Forge API Integration (`apps/api/app/api/skill_intelligence.py`)**:
  - Versioned `/v1/*` and `/api/v1/*` REST router preserving 100% compatibility with legacy `/api/skills/*`.
  - Authenticated Project Map enrichment for recommendations with ownership checks.
- **Forge Web Control Center (`apps/web/src/app/skills/page.tsx`, `apps/web/src/components/skills/*`)**:
  - Integrated `/skills` route and sidebar navigation item in Forge's dark/ember design system.
  - 7 live backend-backed views: Overview, Discover, Global Library (+ slide-over Skill Inspector), Agent Distribution, Security Center, Updates, and Evaluations.
- **Documentation (`docs/skill-intelligence/`)**:
  - Complete 12-document architecture, data model, adapter contract, security model, inventory, migration plan, implementation plan, CLI reference, API reference, operations runbook, testing strategy, and changelog.
