# FORGE AI — Global Skill Intelligence API Reference (`/v1/*` and `/api/v1/*`)

**Status:** Implemented and verified  
**Mount points:** Both `/v1` (standalone specification) and `/api/v1` (Forge Web `NEXT_PUBLIC_API_URL` prefix) in `apps/api/app/main.py`.  
**Legacy compatibility:** Existing `/api/skills/*` runtime endpoints remain intact and backward-compatible.  
**Authentication:** Every endpoint requires a valid Bearer JWT (`get_current_user`). Requests with `project_id` enforce `Project.user_id == current_user.id`.

---

## Endpoints

### Overview & Audit
- `GET /v1/overview` — Live registry counts, detected agents, trust/ownership breakdowns, divergent skills, updates available, and recent operations.
- `GET /v1/operations?limit=50` — Operation audit log.

### Canonical Library & Import
- `GET /v1/skills` — List skills with filters (`search`, `category`, `trust_status`, `source_type`, `agent_id`, `installed_only`, `limit`, `offset`) and active installation summaries.
- `GET /v1/skills/{skill_id}` — Full inspection: skill record, immutable versions, security reviews, installations, evaluations, latest update check, and read-only `SKILL.md` preview.
- `POST /v1/skills/import` — JSON body `{source_type: "local"|"git", source_location, skill_id?}` to ingest into immutable vault with automatic static security scan.
- `POST /v1/skills/import/zip` — `multipart/form-data` (`file`, optional `skill_id`), enforces 2 MiB compressed limit, 10 MiB uncompressed limit, traversal/symlink rejection, and static security scan.

### Discovery
- `POST /v1/discovery/scan` — Read-only scan of all 5 agent roots + optional `extra_roots`. Preserves all `unmanaged` installations.
- `POST /v1/discovery/search` — Search across `local` registry and/or cached `skills_sh` remote index.

### Security Center
- `POST /v1/security/scan` — Run static security scan for `{skill_id}` or `{package_path}` without executing any scripts.
- `GET /v1/security/reports` — List persisted security reviews (filterable by `skill_id`, `severity`).
- `POST /v1/security/review` — Record hash-bound trust decision `{skill_id, version_sha256, decision, notes}`. Returns `422` if `version_sha256` is not registered for `skill_id`.

### Agent Distribution & Rollback
- `GET /v1/agents` — Detect Claude Code, Antigravity, Gemini CLI, Codex, and Forge Runtime with root paths, capabilities, and ownership counts.
- `GET /v1/installations` — List tracked installations (filterable by `agent_id`, `skill_id`, `ownership`) plus duplicate/divergence report.
- `POST /v1/installations/plan` — Dry-run install/update/adopt plan across target `agent_ids`. Returns `action="blocked"` with `conflict="unmanaged_exists"` when an unmanaged copy exists and `adopt_existing=false`.
- `POST /v1/installations/apply` — Execute staged atomic installation with backup creation and SHA-256 verification.
- `POST /v1/installations/rollback` — Restore backup or cleanly remove managed installation (`{installation_id}`). Refuses unmanaged installations.
- `POST /v1/installations/verify` — Verify SHA-256 digests and managed markers across installations.
- `POST /v1/installations/sync` — Dry-run (`dry_run: true`) or apply updates across managed/adopted installations.

### Updates, Recommendations, Evaluations, Collections & Backups
- `POST /v1/updates/check` — Compare installed SHA-256 vs latest canonical/source versions, computing file diffs and `review_invalidated`.
- `GET /v1/updates` — Latest update checks + ecosystem health (`stale_reviews`, `blocked_or_rejected`, `duplicates`).
- `POST /v1/recommendations` — Context-aware, explainable recommendations; automatically enriches languages, frameworks, dependencies, and enabled skills when an owned `project_id` is supplied.
- `GET /v1/evaluations/fixtures` — List available isolated evaluation fixture suites.
- `POST /v1/evaluations` — Run repeatable isolated A/B evaluation (`baseline` vs `with_skill` vs optional `alternative_skill_id`).
- `GET /v1/evaluations` / `GET /v1/evaluations/{evaluation_id}` — List or inspect persisted evaluation reports with full case breakdown and limitations.
- `GET /v1/collections` / `POST /v1/collections` / `GET /v1/collections/{collection_id}/export` — Curated & custom skill collections.
- `POST /v1/backups` — Create verified ZIP backup in `~/.forge/skill-intelligence/backups/`.
