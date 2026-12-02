# Phase 8H — Backup, Restore & Disaster Recovery Validation

**Validation Date:** 2026-12-02  
**Test Suite:** `packages/skill-intelligence/tests/test_phase8_adversarial.py::test_8h_backup_restore_wal_corruption_and_interrupted_restore` & `test_8b_interrupted_install_and_vault_hash_tampering_and_multi_agent_sync`  
**Isolation:** 100% isolated temporary homes; real registry never touched or corrupted.

---

## 1. Critical Defects Uncovered & Fixed During Adversarial Audit

Auditing `packages/skill-intelligence/src/skill_intelligence/updates/manager.py` uncovered **two genuine P0 data-integrity defects**, both fixed and verified:

1. **P0 Defect Found & Fixed — WAL-Unsafe Backup (`create_backup`):**
   - **Previous bug:** `create_backup()` copied `registry/registry.db` directly via `zf.write()` while skipping `-wal` / `-shm`. In SQLite WAL mode, recently committed transactions sitting only in `registry.db-wal` (prior to auto-checkpoint) would be silently omitted from backups!
   - **Fix applied:** `create_backup()` now creates a consistent snapshot using SQLite's online backup API (`src_conn.backup(dst_conn)`) into a temporary file before writing `registry/registry.db` into the ZIP archive.

2. **P0 Defect Found & Fixed — Non-Atomic Restore & Stale WAL Corruption (`restore_backup`):**
   - **Previous bug:** `restore_backup()` extracted entries directly over the live `self.config.home` one file at a time (so a mid-archive failure or corrupt DB left the live home half-overwritten), stripped leading `/` via `.lstrip("/")` instead of rejecting absolute paths, and did NOT remove stale `registry.db-wal`/`registry.db-shm` files before replacing `registry.db` (allowing a corrupted old WAL to replay over a clean restored DB!).
   - **Fix applied:**
     - Strictly reject symlinks, leading `/` or `\`, drive letters (`:`), null bytes, `.` / `..`, and disallowed roots.
     - Extract the entire archive into a temporary staging directory first.
     - Run SQLite `PRAGMA integrity_check;` on the staged `registry/registry.db` BEFORE modifying a single live file.
     - Delete stale `registry.db-wal` and `registry.db-shm`, atomically replace files via temp-file + `os.replace`, re-initialize WAL mode (`_init_wal()`), and re-run `migrate()`.

---

## 2. Ten-Point Disaster Recovery Matrix

| Recovery Scenario | Verified Result | Status |
|---|---|---|
| 1. Create backup under active WAL | `create_backup()` snapshots SQLite via `conn.backup()` + `config`, `versions`, `security-reports`, `evaluations`. | **PASS** |
| 2. Verify backup integrity | ZIP structure valid; `registry/registry.db` passes `PRAGMA integrity_check == ok`. | **PASS** |
| 3. Restore into empty registry | Fresh `SkillIntelligenceService` restores cleanly with all records and vault files. | **PASS** |
| 4. Record & hash parity | Restored `recovery-skill` matches exact `latest_sha256`, `revision`, and vault `SKILL.md` bytes. | **PASS** |
| 5. Restore over corrupted disposable registry | Overwrote disposable `registry.db` AND `registry.db-wal` with garbage bytes -> `restore_backup()` removed stale WAL, restored clean DB, verified `PRAGMA integrity_check == ok` and `journal_mode == wal`. | **PASS** |
| 6. Interrupted / corrupt / path-escaping restore | Corrupt SQLite ZIP & `/registry/registry.db` path-escape ZIP rejected during staging; existing healthy live registry remained 100% intact. | **PASS** |
| 7. Immutable versions intact | Vault directory `versions/recovery-skill/<sha16>/SKILL.md` survived backup/restore untouched. | **PASS** |
| 8. Provenance & trust decisions survive | `trust_status == "reviewed"`, reviewer `"spideyy"`, and `source_type == "local"` preserved accurately. | **PASS** |
| 9. Rollback after failed distribution | Verified in Phase 8B: simulated `OSError` mid-swap restored previous live directory cleanly with zero partial files. | **PASS** |
| 10. SQLite WAL handling & consistency | WAL initialized once in `_init_wal()` with `synchronous=NORMAL`, `foreign_keys=ON`, `busy_timeout=10000`; consistent after backup and restore. | **PASS** |

## Verdict for Phase 8H
**PASS (after P0 WAL-safe backup and atomic staged restore fixes).**
