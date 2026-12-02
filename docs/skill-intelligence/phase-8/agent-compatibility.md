# Phase 8D — Real Agent Compatibility Validation

**Validation Date:** 2026-12-02  
**Test Skill:** Harmless synthetic skill `forge-marker-8472` containing:
> *"When asked for the test marker, return exactly: FORGE_SKILL_TEST_8472."*

**Isolation & Cost Rules Honored:**
- Zero real global skill folders (`~/.claude/skills`, `~/.gemini/config/skills`, `~/.codex/skills`, `~/.agents/skills`) were modified.
- Zero paid cloud inference calls were invoked.
- Free local Ollama (`127.0.0.1:11434`, model `qwen3:4b-instruct-2507-q4_K_M`) was detected running locally and used to verify end-to-end live instruction-following through Forge's actual runtime.

---

## 1. Environment Probe Results

| Agent / Runtime | Local Binary / Service Detected | Verification Depth Achieved |
|---|---|---|
| **Forge Runtime (`apps/api/app/skills/runtime.py`) + Local Ollama** | Present + `ollama` running (`qwen3:4b-instruct-2507-q4_K_M`) | **Full End-to-End Runtime + Live Local LLM Inference** |
| **Claude Code** | `C:\Users\GOD\.local\bin\claude.EXE` (`2.1.332 (Claude Code)`) | **Isolated Filesystem + Convention + Rollback** (Live paid inference NOT invoked per policy) |
| **Antigravity** | Host session active; `~/.gemini/config/skills` exists | **Isolated Filesystem + Convention + Rollback** (Live host global folder NOT modified per preservation rule) |
| **Gemini CLI** | `gemini` CLI **not installed** on PATH; `~/.gemini/skills` absent | **Isolated Filesystem + Convention + Rollback** (External CLI unavailable — explicitly blocked for live CLI run) |
| **Codex** | `codex` CLI **not installed** on PATH; `~/.codex/skills/.system` present | **Isolated Filesystem + Convention + Rollback** (External CLI unavailable — explicitly blocked for live CLI run) |

---

## 2. Detailed Validation Results

### A. Forge Runtime + Live Local Ollama (`qwen3:4b-instruct-2507-q4_K_M`) — FULL PASS
1. **Install via `SkillIntelligenceService`:** Installed `forge-marker-8472` into isolated project `.agents/skills/forge-marker-8472` (`status="applied"`, verified SHA-256).
2. **Real Forge Runtime Discovery (`app/skills/runtime.py:discover_skills`):** Recognized `forge-marker-8472` (`discovered_count == 1`), parsed YAML frontmatter `name`, `description`, `version`, `license`, and SHA-256.
3. **Positive Task Activation (`load_project_skills`):** For `"What is the test marker for forge-marker-8472?"`, Forge activated `["forge-marker-8472"]` and injected the skill instruction containing `"FORGE_SKILL_TEST_8472"` as bounded guidance.
4. **Live Free Local LLM Instruction Following (`qwen3:4b-instruct-2507-q4_K_M`):** Prompted with Forge's generated skill prompt section + `"What is the test marker? Reply with ONLY the marker."` -> Model returned exact output: **`FORGE_SKILL_TEST_8472`** (`exact_marker_followed: true`).
5. **Negative Control (Unrelated Task):** For `"Configure PostgreSQL autovacuum thresholds on Ubuntu"` and `"Write a SQL SELECT query for users table"`, Forge activated **`[]`** (zero false activation!).
6. **Rollback & Clean Removal:** `svc.rollback_installation(...)` returned `ok: true`, removed `forge-marker-8472` completely from disk, and subsequent `discover_skills()` (after cache clear) returned `0` hits.

> **Subtle Cache Note (P3):** `apps/api/app/skills/runtime.py` caches `discover_skills()` in `_DISCOVERY_CACHE` (short TTL in-process cache). After a rollback or install through `/v1/installations/*`, callers querying `/api/skills/` immediately within the TTL window could briefly see stale discovery cache unless `/v1/installations/*` invalidates `_DISCOVERY_CACHE` — worth clearing `_DISCOVERY_CACHE` on install/rollback in a minor follow-up.

### B. External Agents (Claude Code, Antigravity, Gemini CLI, Codex)
- All 4 isolated adapter targets installed `forge-marker-8472/SKILL.md` into their exact respective directory conventions (`<proj>/.claude/skills`, `<home>/.gemini/config/skills`, `<home>/.gemini/skills`, `<home>/.codex/skills`) with valid YAML frontmatter (`name`, `description`), verified SHA-256 integrity, and cleanly removed every directory on rollback (`ok: true`, `removed_from_disk: true` for all 5/5 adapters).
- **Honest Limitations (Not Claimed as Live CLI Execution):**
  - **Claude Code:** Binary `2.1.332` verified present, but live `claude -p` inference was intentionally skipped to avoid consuming paid user quota.
  - **Antigravity:** Real `~/.gemini/config/skills` intentionally untouched per preservation rules.
  - **Gemini CLI & Codex:** External CLI binaries are not installed on this workstation (`MISSING` on `PATH`), so live execution inside `gemini` or `codex` CLIs is **BLOCKED / Not Verified** externally.

## Verdict for Phase 8D
**CONDITIONALLY PASSED:** **Full PASS** for Forge Runtime + live free local Ollama instruction following; **Filesystem/Convention/Rollback PASS** for all 5 adapters; live execution inside external CLIs (`claude`, `antigravity`, `gemini`, `codex`) remains **Blocked/Not Executed** due to zero-spend policy, preservation rules, and missing external `gemini`/`codex` binaries.
