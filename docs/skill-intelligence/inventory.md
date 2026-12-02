# Phase 0 Baseline Inventory (HYATT-ADMIN Workstation)

**Audit Date:** 2026-12-02  
**Mode:** Strictly read-only (zero files moved, modified, or deleted; HYATT paths excluded)

## Observed Skill Roots

| Root Label | Path | Exists | Is Symlink/Junction | Entries |
|---|---|---:|---:|---:|
| `agents-shared` | `C:\Users\GOD\.agents\skills` | Yes | No | 446 |
| `claude-global` | `C:\Users\GOD\.claude\skills` | Yes | No | 397 |
| `antigravity-global` | `C:\Users\GOD\.gemini\config\skills` | Yes | No | 155 |
| `gemini-cli-global` | `C:\Users\GOD\.gemini\skills` | No | No | 0 |
| `codex-global` | `C:\Users\GOD\.codex\skills` | Yes | No | 1 |
| `forge-user-imports` | `C:\Users\GOD\.forge\skills` | Yes | No | 42 |
| `repo-agents` | `D:\HAAROON_FILES\PROGRAMMING\VIBE-CODING\forge-ai\.agents\skills` | Yes | No | 6 |
| `repo-claude` | `D:\HAAROON_FILES\PROGRAMMING\VIBE-CODING\forge-ai\.claude\skills` | Yes | No | 6 |

## Key Audit Findings

- **Unique skill names:** 447
- **Skills duplicated across 2+ roots:** 446
- **Divergent copies (same name, DIFFERENT content SHA-256):** 76 (including `claude-api`, `claude-drawing`, and `gsd-*` variants between `agents-shared` and `antigravity-global`) — proves directory name matching is unsafe and content hashing is mandatory.
- **Non-skill/utility folders missing `SKILL.md`:** 5 (`agents-shared:.trash`, `claude-global:.trash`, `agents-shared:synced`, `claude-global:synced`, `codex-global:.system`) — ignored safely by discovery.
- **Symlinks / Junctions:** Present extensively across `claude-global`, `antigravity-global`, and `forge-user-imports` (e.g. `21st-*` packages). All pre-existing entries are classified as `unmanaged` and preserved intact.
- **Script-bearing packages:** Present across multiple community/creative packs (e.g. `aframe-webxr`, `animejs`, `babylonjs-engine`, `blender-*`). Scripts are inventoried by the security scanner and never auto-executed.

## Existing Forge Runtime Baseline

- Existing tests: `apps/api/tests/test_skills_api.py` + `apps/api/tests/test_skills_runtime.py` → **19 passed, 2 skipped** (symlink tests skipped on Windows non-admin).
- Existing endpoints preserved: `GET /api/skills/`, `PUT /api/skills/projects/{project_id}`, `GET/PUT /api/skills/preferences`, `PUT /api/skills/trust/{skill_id}`, `POST /api/skills/imports`.
