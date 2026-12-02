# Phase 8A — Baseline & Inventory Reconciliation

**Audit Date:** 2026-12-02  
**Mode:** Strictly read-only on all 8 real workstation/repository roots; `SkillIntelligenceService.discover_local()` executed into an isolated temporary home (`tempfile.TemporaryDirectory()`). Zero files on the workstation were moved, edited, or deleted.

---

## 1. Per-Root Ground-Truth vs Phase 0 Baseline

| Root Label | Path | Exists | Raw Dirs | Valid Skills (`SKILL.md`) | Excluded Utility Dirs | Symlinks / Junctions |
|---|---|---:|---:|---:|---:|---:|
| `agents-shared` | `C:\Users\GOD\.agents\skills` | Yes | 446 | 444 | 2 (`.trash`, `synced`) | 84 |
| `claude-global` | `C:\Users\GOD\.claude\skills` | Yes | 397 | 395 | 2 (`.trash`, `synced`) | 148 |
| `antigravity-global` | `C:\Users\GOD\.gemini\config\skills` | Yes | 155 | 155 | 0 | 64 |
| `gemini-cli-global` | `C:\Users\GOD\.gemini\skills` | No | 0 | 0 | 0 | 0 |
| `codex-global` | `C:\Users\GOD\.codex\skills` | Yes | 1 | 0 | 1 (`.system`) | 0 |
| `forge-user-imports` | `C:\Users\GOD\.forge\skills` | Yes | 42 | 42 | 0 | 42 |
| `repo-agents` | `D:\HAAROON_FILES\PROGRAMMING\VIBE-CODING\forge-ai\.agents\skills` | Yes | 6 | 6 | 0 | 0 |
| `repo-claude` | `D:\HAAROON_FILES\PROGRAMMING\VIBE-CODING\forge-ai\.claude\skills` | Yes | 6 | 6 | 0 | 0 |

- **Inaccessible directories:** 0
- **Directories missing `SKILL.md` (outside excluded utility folders):** 0
- **Case / slug collisions:** 0 (`unique_skill_names == unique_slugs == 444`)
- **Total symlinks/junctions detected across roots:** 338 (all classified as `unmanaged` and left intact)

---

## 2. Exact Reconciliation Against Phase 0 Reported Baseline

| Metric | Phase 0 Reported | Phase 8A Ground Truth | `SkillIntelligenceService` Registry | Explanation of Discrepancy |
|---|---:|---:|---:|---|
| Unique skills | 447 | **444** | **444** | Legitimate: Phase 0 counted the 3 distinct excluded utility folder names (`.trash`, `synced`, `.system`) inside the raw directory-name set (`444 + 3 = 447`). Phase 8A and `SkillIntelligenceService` properly exclude all 5 utility directory instances. |
| Duplicated skill names (2+ roots) | 446 | **444** | 106 (agent-installations only) | Legitimate: Ground truth counts across all 8 roots (including `~/.agents/skills`, `~/.forge/skills`, repo roots). `detect_duplicates_and_divergence()` inspects only the `installations` table (the 5 registered agent adapters: `claude` 395 + `antigravity` 155 = 550 installations), where 106 skills appear in both Claude and Antigravity. |
| Divergent skills (different SHA-256) | 76 | **74** | **74** multi-version skills (`518` total `skill_versions`); 23 divergent across agent installations | Legitimate: Phase 0 counted `.trash` and `synced` as 2 extra divergent folders between `agents-shared` and `claude-global` (`74 + 2 = 76`). In the registry, all **74** divergent valid skills are preserved as distinct immutable `skill_versions` (`444 + 74 = 518` versions). The remaining 51 of 74 divergences exist between `antigravity-global` and `agents-shared` (an `extra_root`, not an `installation`). |
| Discovery errors | — | 0 | **0** | Clean discovery across all 1,048 valid physical copies (`550` agent installations + `498` extra-root entries). |
| Logical skill split errors | — | 0 | **0** | Multiple physical copies map cleanly to a single logical `SkillRecord` (`444 == 444`). |
| Missing provenance (`source_location`) | — | 0 | **0** | All 6 existing roots recorded in `sources`; all 550 installations tracked with exact `destination_path` and `ownership = unmanaged`. |

---

## 3. Defects Found During Phase 8A & Remediation

1. **P1 Defect Found & Fixed — Hash Truncation Inconsistency for Packages > 250 Files (`claude-drawing`):**
   - **Evidence:** Ground truth hashed `claude-drawing` with `max_files=500` (`b39d7805a97f` / `7a2a23c53c0f`), while `DistributionManager.ingest_directory()` and `StaticSecurityScanner.scan_package()` passed `max_files=max_package_files + 50` (`250`), yielding completely different digests (`1f09e3f44a30` / `d22bc2806445`) than `SkillAdapter.list_installations()`. Any verification of a > 250-file package would falsely report SHA-256 drift.
   - **Fix Applied:** Unified `DEFAULT_HASH_MAX_FILES = 2000` in `core/hashing.py` and removed the mismatched `max_files` overrides from `distribution/manager.py` and `security/scanner.py` (while `scanner.py` continues to emit `too_many_files` at `max_package_files = 200`). Covered by regression test `test_8b_large_package_hash_invariance_and_duplicate_destination_conflict`.
2. **P2 Finding — Discovery Performance on Large Workstations (Fixed partially; residual tracked):**
   - Running `PRAGMA journal_mode=WAL;` on every SQLite `_connect()` call caused severe NTFS flush overhead during bulk discovery; fixed in `storage/database.py` by initializing WAL once (`_init_wal()`) and setting `PRAGMA synchronous=NORMAL;`.
   - Remaining P2: full uncached scan of 1,048 physical directories across 8 roots took `63.13s` (single-pass ground truth) and `258.43s` (service discovery) because `list_installations()` and `ingest_directory()` hash agent directories twice and commit per skill. Safe for correctness, but large-workstation UX would benefit from passing precomputed digests and batching discovery transactions in v1.1.
3. **P2 Finding — Cross-Root Divergence Visibility:**
   - `repo.detect_duplicates_and_divergence()` reports only divergences among the 5 agent adapter `installations` (`23`), whereas `skill_versions` captures all `74` cross-root divergences including `~/.agents/skills`. Operators should be shown both counts in the UI in v1.1.

## Verdict for Phase 8A
**PASS (with P1 hash-invariance defect fixed and P2 performance/visibility items documented).**
