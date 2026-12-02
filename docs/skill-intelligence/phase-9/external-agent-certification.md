# Phase 9 / v1.1 — External Agent Certification Audit (B5)

**Date:** 2026-12-02  
**Scope:** Re-check live runtime and CLI certification status for the 4 external agents (`claude`, `antigravity`, `gemini_cli`, `codex`) alongside `forge` without modifying unmanaged global skill installations or incurring paid cloud inference.

---

## 1. Certification Ladder (Honest Evidence Policy)

1. **Live runtime verified** — actual agent runtime discovers an installed skill, loads its instructions, and demonstrably changes execution behavior (plus rollback stops activation).
2. **CLI verified** — actual external agent CLI inspects or registers skills in an isolated test environment.
3. **Distribution verified** — filesystem adapter install, SHA-256 verification, conflict refusal, drift detection, update, sync, and clean rollback verified in isolated test suites.
4. **Convention verified** — directory path and manifest convention verified on disk, without runtime/distribution lifecycle testing.
5. **Unverified** — insufficient evidence.

---

## 2. Workstation Probe Results (2026-12-02)

All probes were strictly read-only against real global roots and used disposable temporary directories for test markers:

| Agent | CLI / App Presence | Probe Executed | Observed Result | Blockers Preventing Promotion |
| --- | --- | --- | --- | --- |
| **Forge Runtime (`forge`)** | Installed in repo (`apps/api/app/skills/runtime.py`) | Phase 8D live Ollama (`qwen3:4b-instruct-2507-q4_K_M`) A/B + Phase 9 API cache invalidation test | Skill discovered, enabled, injected, altered live output; rollback immediately cleared legacy discovery cache and stopped injection | None — already **Live runtime verified** |
| **Claude Code (`claude`)** | Installed: `C:\Users\GOD\.local\bin\claude.exe` (`2.1.332`) | Read-only `claude --help` + `claude doctor` in isolated temp project containing `.claude/skills/forge-marker-8472/SKILL.md` | `claude doctor` exited `0`; confirmed custom `ANTHROPIC_BASE_URL` returning HTTP `404` and no active `claude.ai` subscription session. `claude --help` confirms **no offline `skills list` / `skills inspect` subcommand** exists — skill loading occurs only inside a live inference session. | Cannot exercise live skill loading without paid API/subscription inference or valid auth credentials (prohibited by zero-spend rule). |
| **Antigravity (`antigravity`)** | Installed: `C:\Users\GOD\AppData\Local\Programs\Antigravity` | Verified app presence and `~/.gemini/config/skills` root read-only; full 5-adapter distribution suite passed in isolated temp root | Adapter path distinct from native Gemini CLI (`~/.gemini/config/skills` vs `~/.gemini/skills`); full lifecycle verified in isolation | No standalone offline CLI skill-inspection command; modifying real `~/.gemini/config/skills` is prohibited by unmanaged-installation preservation rules. |
| **Gemini CLI (`gemini_cli`)** | **Not installed** (`gemini` missing on PATH and system locations) | `Get-Command gemini` + filesystem check | Binary absent; `~/.gemini/skills` directory not present on host | External CLI not installed on this workstation; isolated filesystem adapter lifecycle verified. |
| **Codex (`codex`)** | **Not installed** (`codex` missing on PATH and system locations; `~/.codex/skills` exists from shared setup) | `Get-Command codex` + filesystem check | Binary absent; `.system` exclusion and isolated adapter lifecycle verified | External CLI not installed on this workstation; isolated filesystem adapter lifecycle verified. |

---

## 3. Resulting Honest Certification Matrix (Unchanged — Zero Inflation)

| Agent Adapter | Root Path Convention | Certified Level | Verified Evidence |
| --- | --- | --- | --- |
| **Forge Runtime (`forge`)** | `~/.forge/skill-intelligence/library` + project `.agents/skills` | **Live runtime verified** | Phase 8D live Ollama A/B + Phase 9 `_DISCOVERY_CACHE` invalidation + `test_phase8_adversarial.py` |
| **Claude Code (`claude`)** | `~/.claude/skills` | **Distribution verified** | `test_8b_all_five_adapters_full_lifecycle[claude]` + real read-only root audit + `claude doctor` probe |
| **Antigravity (`antigravity`)** | `~/.gemini/config/skills` | **Distribution verified** | `test_8b_all_five_adapters_full_lifecycle[antigravity]` + distinct-path test vs `gemini_cli` + real read-only root audit |
| **Gemini CLI (`gemini_cli`)** | `~/.gemini/skills` | **Distribution verified** | `test_8b_all_five_adapters_full_lifecycle[gemini_cli]` + distinct-path test vs `antigravity` |
| **Codex (`codex`)** | `~/.codex/skills` (excluding `.system`) | **Distribution verified** | `test_8b_all_five_adapters_full_lifecycle[codex]` + `.system` exclusion test + real read-only root audit |

---

## 4. Concrete Steps Required to Promote External Agents in a Future Release

- **Claude Code:** Run an isolated project-scoped session (`--project` / temp working dir) with an owner-authorized Claude Code subscription or BYOK API key and verify a sentinel skill in `.claude/skills/` changes runtime behavior and stops after rollback.
- **Gemini CLI / Codex:** Install the respective official CLIs on a test machine, run isolated skill discovery/loading tests with a temporary home directory (`HOME` / `USERPROFILE` override), and record live transcripts.
- **Antigravity:** Run an isolated workspace session using a disposable project `.agents/skills/` marker and confirm runtime skill selection without touching global `~/.gemini/config/skills`.
