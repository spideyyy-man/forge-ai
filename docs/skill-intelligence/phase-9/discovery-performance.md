# Phase 9 / v1.1 — Bulk Local Discovery Performance & Incremental Caching (B2)

**Date:** 2026-12-02  
**Target Modules:**
- `packages/skill-intelligence/src/skill_intelligence/core/hashing.py`
- `packages/skill-intelligence/src/skill_intelligence/storage/database.py`
- `packages/skill-intelligence/src/skill_intelligence/registry/repository.py`
- `packages/skill-intelligence/src/skill_intelligence/distribution/manager.py`
- `packages/skill-intelligence/src/skill_intelligence/discovery/sources.py`

**Regression Tests:** `packages/skill-intelligence/tests/test_phase9_v11.py` (`test_b2_incremental_discovery_cache_add_modify_delete`)

---

## 1. Profiling Findings (BEFORE)

Phase 8A measured **258.43s** to scan all 8 local workstation roots (`1,048` physical skill directories). Before modifying any code, we built a reproducible synthetic benchmark (`200` skills × `3` roots = `600` physical directories, `30` divergent) and profiled it with Python `cProfile`:

| Bottleneck Identified via `cProfile` | BEFORE Measurement | Root Cause |
| --- | ---: | --- |
| Per-operation SQLite transactions (`database.py:transaction`) | **50.289s / 75.367s (66.7%)** | `3,038` separate SQLite `connect() -> commit() -> close()` cycles during a single scan |
| Redundant SHA-256 package hashing (`compute_package_digest`) | **16.406s (1,000 calls for 600 dirs)** | Agent directories (`400`) were hashed once during `discover_local` and a second time inside `ingest_directory` |
| Full file reads on unchanged skills (`_io.open`) | **18.676s (4,600 file opens)** | No incremental stat-fingerprint cache; warm re-scans re-read and re-hashed every file from scratch (`54.842s`) |

---

## 2. Implemented Optimizations

1. **Reentrant Batched Transactions (`SkillDatabase.batch_transaction()`):**
   - Added thread-local connection reuse so an entire `discover_local()` scan shares one SQLite connection and commits atomically at completion instead of opening/committing/closing thousands of times.
2. **Single-Pass Hashing (`precomputed_digest`):**
   - `LocalRootDiscovery.scan_agents_and_roots()` computes `compute_package_digest()` at most once on cache miss and passes `precomputed_digest` directly into `DistributionManager.ingest_directory()`.
3. **Stat-Fingerprint Incremental Scan Cache (SQLite Migration v2 — `discovery_scan_cache`):**
   - Added `compute_directory_fingerprint()` using recursive `os.scandir` over relative paths, file sizes, and `st_mtime_ns` (no file content reads when unchanged).
   - On cache hit (directory fingerprint matches cached entry AND version exists in registry), discovery skips file reads and SHA-256 recomputation while still verifying active presence and recording installations/source copies.
   - Any file addition, modification, size change, or mtime change invalidates the fingerprint and triggers full SHA-256 verification and `SKILL.md` re-parse.
4. **Accurate Deletion & Stale-Entry Cleanup:**
   - Added `mark_missing_installations_removed()`, `mark_missing_source_copies_removed()`, and `evict_scan_cache_for_root()` so deleted skill directories are immediately marked `removed` and evicted from cache.

---

## 3. Before / After Benchmark Results

### A. Controlled 600-Directory Synthetic Fixture (`200` skills × `3` roots, `30` divergent)

| Metric | BEFORE | AFTER | Speedup / Change |
| --- | ---: | ---: | --- |
| Cold scan wall-clock time | `75.367s` | **`19.765s`** | **3.81× faster** |
| Warm re-scan wall-clock time | `54.842s` | **`0.575s`** | **95.4× faster** |
| `compute_package_digest` calls (cold) | `1,000` | **`600`** | −40% (1× per dir) |
| `_io.open` calls (cold) | `4,600` | **`2,760`** | −40% |
| Skills / versions / installations indexed | `200 / 230 / 400` | **`200 / 230 / 400`** | **100% identical accuracy** |
| Scan errors | `0` | **`0`** | Clean |

### B. Real Workstation 8-Root Read-Only Benchmark (`1,048` physical directories, isolated temp registry)

Scanned all 8 real workstation roots in read-only mode into an isolated temporary home (`scratch/phase9_real8_after.json`), leaving real global roots untouched:

| Metric | Phase 8A Baseline (BEFORE) | Phase 9 Optimized (AFTER) | Speedup |
| --- | ---: | ---: | --- |
| Cold scan (`1,048` cache misses) | `258.43s` | **`165.58s`** | **1.56× faster** (Windows Defender AV still scans cold file reads) |
| Warm re-scan (`1,048` cache hits, `0` misses) | `~258s` (no cache) | **`0.86s`** | **~300× faster** |
| Logical skills / immutable versions | `444 / 518` | **`444 / 518`** | Exact parity |
| Agent-installed / cross-root divergent | `23 / 74` | **`23 / 74`** | Exact parity |
| Errors | `0` | **`0`** | Clean |

---

## 4. Correctness & Edge-Case Verification

Verified in `test_b2_incremental_discovery_cache_add_modify_delete`:
- Cold scan records `cache_misses=3, cache_hits=0`.
- Immediate warm scan records `cache_hits=3, cache_misses=0`.
- Editing `SKILL.md`, adding a brand-new skill in another agent root, and deleting an existing skill triggers exact incremental refresh (`cache_hits=1, cache_misses=2, removed_installations=1, removed_source_copies=1`), updates the edited skill's SHA-256 digest, adds the new skill, and removes the deleted skill from active installations.
- Note: On Windows, cold file opens remain partially bound by OS/antivirus on-access scanning; warm re-scans drop from minutes to `< 1 second`.
