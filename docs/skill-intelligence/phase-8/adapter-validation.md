# Phase 8B — Five-Adapter Distribution Stress Testing

**Validation Date:** 2026-12-02  
**Test Suite:** `packages/skill-intelligence/tests/test_phase8_adversarial.py` & `test_adapters_and_distribution.py`  
**Isolation:** 100% isolated temporary roots via `agent_root_overrides`; zero real global agent directories modified.

---

## 1. Adapter Root Conventions Verified

| Adapter ID | Display Name | Canonical Root Convention | Verified Distinct? | Notes |
|---|---|---|---|---|
| `claude` | Claude Code | `~/.claude/skills` | Yes | Standard Claude Code user skill mirror (`SKILL.md`). |
| `antigravity` | Antigravity | `~/.gemini/config/skills` | Yes | Distinct from native Gemini CLI (`~/.gemini/skills`). |
| `gemini_cli` | Gemini CLI | `~/.gemini/skills` | Yes | Verified `antigravity.default_root_path() != gemini_cli.default_root_path()`. |
| `codex` | Codex | `~/.codex/skills` | Yes | Skips internal `.system` utility folder cleanly. |
| `forge` | Forge Runtime | `~/.forge/skill-intelligence/library` | Yes | Canonical library root; Forge runtime also discovers `.agents/skills`. |

> **Honesty note:** Filesystem installation passing across all 5 adapters proves convention alignment and atomic filesystem durability, **not** live execution inside external proprietary CLIs (see `agent-compatibility.md` for Phase 8D runtime validation).

---

## 2. Stress Test Matrix Results (All 5 Adapters)

| Scenario | Test Case(s) | Observed Behaviour | Status |
|---|---|---|---|
| **Fresh installation** | `test_8b_all_five_adapters_full_lifecycle[claude\|antigravity\|gemini_cli\|codex\|forge]` | Stages copy, writes `.forge-skill-managed.json`, verifies SHA-256, swaps into `<root>/<skill_id>`. | **PASS** (5/5 adapters) |
| **Repeated installation** | `test_8b_all_five_adapters_full_lifecycle` | Returns idempotent `InstallPlan(action="skip", conflict="already_up_to_date")` without unnecessary writes. | **PASS** (5/5 adapters) |
| **Version update** | `test_8b_all_five_adapters_full_lifecycle` | Ingesting v2 creates immutable rev 2, invalidates prior review (`stale_review`), updates managed copy after re-approval, creates backup. | **PASS** (5/5 adapters) |
| **Local modification (drift)** | `test_8b_all_five_adapters_full_lifecycle` | Mutating installed `SKILL.md` causes `verify_installations()` to return `verified=False`, `status="drift_detected"`. | **PASS** (5/5 adapters) |
| **Hash mismatch (vault tampering)** | `test_8b_interrupted_install_and_vault_hash_tampering_and_multi_agent_sync` | Tampering with canonical vault file raises `RuntimeError("Staged package hash mismatch")` BEFORE touching live destination. | **PASS** |
| **Rollback** | `test_8b_all_five_adapters_full_lifecycle`, `test_unmanaged_skill_never_overwritten_without_explicit_adoption` | Restores pre-update/pre-adoption backup snapshot or cleanly removes fresh managed install without affecting sibling skills. | **PASS** (5/5 adapters) |
| **Interrupted installation** | `test_8b_interrupted_install_and_vault_hash_tampering_and_multi_agent_sync` | Simulated `OSError` on `os.replace(stage_dir, dest)` after moving `dest -> old_dir`: restores live V1 directory atomically with zero leftover `.forge-*` staging dirs. | **PASS** |
| **Existing unmanaged skill** | `test_unmanaged_skill_never_overwritten_without_explicit_adoption` | `plan_install` returns `action="blocked"`, `conflict="unmanaged_exists"`; `apply_install` refuses and leaves original bytes untouched unless `adopt_existing=True`. | **PASS** |
| **Duplicate destination (Windows case collision)** | `test_8b_large_package_hash_invariance_and_duplicate_destination_conflict` | Existing unmanaged `DupTarget` blocks canonical `duptarget` install on case-insensitive NTFS with `conflict="unmanaged_exists"`. | **PASS** |
| **Large package (>250 files) hash invariance** | `test_8b_large_package_hash_invariance_and_duplicate_destination_conflict` | 260-file package produces identical SHA-256 across `ingest_directory`, `scan_package`, `list_installations`, and `verify_installations`. | **PASS** |
| **Multi-agent synchronization** | `test_8b_interrupted_install_and_vault_hash_tampering_and_multi_agent_sync` | `sync_agents(dry_run=True)` and `sync_agents(dry_run=False)` update managed `claude` + `antigravity` while leaving unmanaged `gemini_cli` byte-for-byte untouched. | **PASS** |

---

## 3. Defects Found & Fixed During Phase 8B

1. **P1 Crash-Window Hardening (`adapters/base.py`):** Previously `install()` deleted `dest` before `os.replace(stage_dir, dest)`, relying on a slower copy-back from `backup_path` on exception. Hardened to move `dest -> .forge-old-*` first, perform `os.replace(stage_dir, dest)`, and atomically restore `.forge-old-* -> dest` if interrupted before final cleanup.
2. **P1 Large-Package Hash Invariance (`core/hashing.py`):** Fixed mismatched `max_files` caps across callers (see Phase 8A) and verified with a 260-file regression test.

## Verdict for Phase 8B
**PASS.**
