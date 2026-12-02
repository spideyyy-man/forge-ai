# Migration & Preservation Plan

**Status:** Active (Non-Destructive Additive Integration)

## Preservation Guarantees

1. **Zero destructive moves:** All 447 pre-existing skills across `~/.agents/skills`, `~/.claude/skills`, `~/.gemini/config/skills`, `~/.codex/skills`, `~/.forge/skills`, and repo-local `.agents/skills` / `.claude/skills` remain untouched in place.
2. **Ownership classification:** All existing directories without `.forge-skill-managed.json` are registered as `unmanaged` during `forge-skills init` / local discovery.
3. **Explicit adoption:** Users can opt in to adopt an existing skill into canonical immutable storage (`versions/<skill_id>/<sha256[:16]>/`) without losing the original copy; divergent copies across agents are surfaced as distinct versions rather than silently collapsed.
4. **Forge API backward compatibility:**
   - Existing `/api/skills/*` routes in `apps/api/app/api/skills.py` and `apps/api/app/skills/runtime.py` remain unchanged and tested.
   - New Global Skill Intelligence endpoints mount under `/v1/*` (`apps/api/app/api/skill_intelligence.py`) so both legacy Project Details skill toggles and the new Skill Intelligence Center (`/skills`) work harmoniously.
   - Existing `user.settings.skill_preferences` and `project.settings.skill_runtime` continue working without breaking migrations.

## Storage Isolation

- New canonical registry lives exclusively under `~/.forge/skill-intelligence/` (overridable via `FORGE_SKILL_INTEL_HOME` for isolated tests and CI).
- Test suites always use `tmp_path` + `FORGE_SKILL_INTEL_HOME` and never write to the owner's real global agent folders.
