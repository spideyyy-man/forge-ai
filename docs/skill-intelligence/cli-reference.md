# FORGE AI — Global Skill Intelligence CLI Reference (`forge-skills`)

**Status:** Implemented and verified  
**Entrypoint:** `forge-skills` (installed from `packages/skill-intelligence/pyproject.toml`) or `python -m skill_intelligence`

Every subcommand supports two global flags:
- `--home <PATH>`: Override `~/.forge/skill-intelligence` (also configurable via `FORGE_SKILL_INTEL_HOME`).
- `--json`: Emit structured machine-readable JSON output.

---

## Core Commands

| Command | Purpose |
|---|---|
| `forge-skills init` | Create `~/.forge/skill-intelligence` directories, apply SQLite WAL migrations, detect agents, seed 8 curated collections. |
| `forge-skills overview` | Show registry counts, detected agents, trust breakdown, ownership breakdown, divergent count, and recent audit logs. |
| `forge-skills discover [--extra-root DIR] [--materialize] [--scan]` | Read-only discovery across all 5 agent adapters + extra roots. Never modifies unmanaged copies. |
| `forge-skills search <query> [--source local\|skills_sh\|all] [--no-cache]` | Search canonical registry and/or remote `skills.sh` (cached, bounded timeout, never auto-installs). |
| `forge-skills list [--search Q] [--category C] [--trust T] [--agent A] [--installed-only] [--limit N]` | Filter and list canonical skills. |
| `forge-skills inspect <skill_id>` | Inspect immutable versions, security reviews, active installations, evaluations, and `SKILL.md` preview. |
| `forge-skills import <dir\|zip\|git-url> [--skill-id ID]` | Import a skill from local directory, ZIP archive (2 MiB limit, traversal/symlink checks), or Git repository into the immutable vault and run static security scanning. |

## Security & Trust Governance

| Command | Purpose |
|---|---|
| `forge-skills security scan <skill_id\|path>` | Run deterministic static security analysis (scripts, binaries, secrets, prompt injection, traversal, URLs, license). Never executes scripts. |
| `forge-skills security report [skill_id]` | List persisted security review reports. |
| `forge-skills security review <skill_id> --sha <SHA256> --decision <reviewed\|rejected\|blocked\|unreviewed> [--reviewer NAME] [--notes TEXT]` | Record a hash-bound trust decision for an exact immutable version. |

## Multi-Agent Distribution & Verification

| Command | Purpose |
|---|---|
| `forge-skills agents` | Detect Claude Code, Antigravity, Gemini CLI, Codex, and Forge Runtime with root paths and capability flags. |
| `forge-skills installations [--agent A] [--skill S] [--ownership O]` | List tracked installations and ownership (`managed`, `adopted`, `unmanaged`). |
| `forge-skills install <skill_id> --agent <A> [--agent <B>] [--sha SHA] [--plan-only] [--adopt] [--allow-unreviewed]` | Dry-run (`--plan-only`) or apply staged atomic installation. Refuses unmanaged overwrites unless `--adopt` is explicitly set. |
| `forge-skills rollback <installation_id>` | Restore previous backup snapshot or cleanly remove newly installed managed copy. Refuses unmanaged copies. |
| `forge-skills sync [--agent A] [--apply] [--allow-unreviewed]` | Default is dry-run; `--apply` updates managed/adopted installations to latest canonical version without touching unmanaged copies. |
| `forge-skills verify [--agent A]` | Recompute SHA-256 hashes and validate `.forge-skill-managed.json` markers to detect drift. |

## Intelligence, Updates, Collections & Backups

| Command | Purpose |
|---|---|
| `forge-skills recommend [--project-id ID] [--task TEXT] [--lang L] [--framework F] [--dep D] [--agent A] [--limit N]` | Explainable recommendations with explicit outcomes (`recommend`, `review_required`, `already_installed`, `duplicate`, `incompatible`, `not_relevant`, `insufficient_evidence`). Never auto-installs. |
| `forge-skills evaluate <skill_id> [--sha SHA] [--fixture NAME] [--alternative SKILL] [--prompt TEXT]` | Run repeatable isolated A/B benchmark (`baseline` vs `with_skill` vs optional `alternative`). Never executes scripts. |
| `forge-skills update-check [--skill ID]` | Check installed skills against latest canonical/source versions, computing file diffs and review invalidation. |
| `forge-skills updates [--all]` | List latest update check records. |
| `forge-skills collections list \| export <id> \| import <json_file>` | Manage curated and custom skill bundles. |
| `forge-skills backup [--label NAME]` | Create a verified ZIP backup of SQLite registry, config, immutable versions, security reports, and evaluations. |
| `forge-skills restore <backup_zip>` | Validate and restore state from a backup ZIP archive. |
