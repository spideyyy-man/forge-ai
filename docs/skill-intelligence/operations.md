# FORGE AI — Skill Intelligence Operations & Recovery Runbook

**Status:** Implemented

## Storage Layout

Default home: `~/.forge/skill-intelligence` (override with `FORGE_SKILL_INTEL_HOME` or `--home`):

```text
~/.forge/skill-intelligence/
├── config/config.json          # Optional overrides (limits, extra roots, agent root overrides)
├── registry/registry.db        # SQLite WAL database (12 normalized tables + schema_migrations)
├── library/                    # Forge Runtime canonical skill library root
├── versions/<skill_id>/<sha16>/# Immutable content-addressed snapshots
├── installations/              # Reserved installation metadata area
├── security-reports/           # Persisted JSON static security reports
├── evaluations/                # Persisted JSON A/B benchmark reports
├── backups/                    # Registry/vault ZIP backups + pre-update installation backups
└── cache/                      # Bounded TTL cache for skills.sh and shallow Git clones
```

## Safe Operational Procedures

### 1. First-Time Initialization (Read-Only Inventory First)
```powershell
forge-skills init
forge-skills discover
forge-skills overview
```
This indexes all existing agent skill directories as `unmanaged` without modifying or overwriting a single user file.

### 2. Reviewing & Promoting a Skill to Managed Distribution
1. Inspect and statically scan the skill:
   `forge-skills security scan <skill_id>`
2. Review findings and approve the exact content hash:
   `forge-skills security review <skill_id> --sha <SHA256> --decision reviewed --notes "Reviewed clean"`
3. Preview the multi-agent distribution plan before writing anything:
   `forge-skills install <skill_id> --agent claude --agent antigravity --plan-only`
4. Apply the verified plan (add `--adopt` only if you intentionally want Skill Intelligence to take over an existing unmanaged copy after backing it up):
   `forge-skills install <skill_id> --agent claude --agent antigravity`

### 3. Detecting Drift & Rolling Back
```powershell
forge-skills verify
forge-skills rollback <installation_id>
```
Rollback restores the pre-update/pre-adoption snapshot from `backups/installations/` or removes a freshly installed managed folder. Unmanaged copies are always refused.

### 4. Full Backup & Disaster Recovery
```powershell
forge-skills backup --label pre-upgrade
forge-skills restore <path-to-backup.zip>
```
Restore validates every ZIP path against `allowed_roots` (`registry`, `config`, `versions`, `security-reports`, `evaluations`) and re-runs schema migrations.

## Known Operational Limitations
- Remote `skills.sh` discovery depends on `npx` being on `PATH` and network availability; when unavailable, search degrades gracefully to local registry results and returns a clear source error message.
- Evaluation runs execute a deterministic local static/heuristic benchmark harness without invoking paid live LLM inference APIs; sample size and harness methodology are always recorded in `limitations`.
- On Windows without Administrator privileges or Developer Mode, OS-level symlink creation tests in the legacy runtime suite are skipped; Skill Intelligence distribution uses safe directory copies (never symlinks) so Windows non-admin operation works reliably.
