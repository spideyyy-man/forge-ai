# FORGE AI — Skill Intelligence Testing & Verification Strategy

**Status:** Implemented and verified

## Safety Isolation Guarantee
Every automated test runs exclusively inside `pytest` `tmp_path` directories with explicit `home=tmp_path/...` and `agent_root_overrides={...}`. Automated tests **never** read or modify real user global skill directories (`~/.agents/skills`, `~/.claude/skills`, `~/.gemini/config/skills`, `~/.gemini/skills`, `~/.codex/skills`).

## Test Suites

### 1. Standalone Core Suite (`packages/skill-intelligence/tests/`)
- `test_core_and_security.py` (4 tests):
  - Idempotent SQLite WAL migrations and 8 seeded curated collections.
  - Immutable version vault creation, hash preservation, and automatic `reviewed` -> `stale_review` transition on content change.
  - Static security scanner detection of prompt injection, secret leaks, shell pipe-to-interpreter, binary artifacts, executable scripts, and canary proof that scripts are never executed.
  - ZIP import validation: valid archives accepted; path traversal and POSIX symlink entries rejected.
- `test_adapters_and_distribution.py` (4 tests):
  - Distinct agent adapter roots (`antigravity` vs `gemini_cli`), exclusion of `.system`, `.trash`, and `hyatt-*`.
  - Unmanaged skill protection: refused without `--adopt`, original bytes untouched; explicit adoption creates backup; rollback restores original unmanaged content.
  - Managed install, hash-bound review enforcement, SHA-256 verification, drift detection, v2 update, dry-run & applied sync, and clean rollback without affecting sibling skills.
  - Duplicate and divergent SHA-256 copy detection across agents.
- `test_discovery_recommend_eval_cli.py` (6 tests):
  - Throwaway local Git repository discovery capturing full 40-char commit SHA.
  - `skills.sh` CLI output ANSI stripping and parsing.
  - Explainable recommendations covering `insufficient_evidence`, `recommend`, `review_required`, and `incompatible` without auto-installing.
  - Repeatable isolated A/B evaluation (`baseline` vs `with_skill`), persisted JSON report, explicit limitations, and script non-execution canary.
  - Update check diffing (`+`, `~`), review invalidation, collection JSON export/import, and full ZIP backup/restore into a clean home.
  - End-to-end `forge-skills --json` CLI workflow.

### 2. Forge API Integration Suite (`apps/api/tests/`)
- `test_skill_intelligence_v1.py`:
  - Unauthenticated rejection (401 on `/v1/*` and `/api/v1/*`).
  - Full authenticated lifecycle across overview, agents, ZIP import (allow & reject), security scan, hash-bound trust review, install plan/apply/unmanaged protection/verify/rollback, owned Project Map recommendations + cross-user 404 ownership enforcement, evaluations, updates, collections, backups, and discovery search.
- Legacy backward-compatibility suites (`test_skills_api.py`, `test_skills_runtime.py`):
  - Verified unmodified and passing alongside `/v1/*`.

### 3. Forge Web Verification (`apps/web/`)
- `npm run lint` (ESLint 9 — 0 errors)
- `npx tsc --noEmit` (TypeScript strict check — 0 errors)
- `npm run build` (`next build --webpack` including `/skills` route)
- Live browser verification of `/skills` against running Forge API + Forge Web using isolated `FORGE_SKILL_INTEL_HOME`.
