"""SQLite storage backend with WAL concurrency and repeatable migrations."""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List, Tuple

from skill_intelligence.core.models import utc_now_iso


MIGRATIONS: List[Tuple[int, str, str]] = [
    (
        1,
        "initial_skill_intelligence_schema",
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sources (
            source_id TEXT PRIMARY KEY,
            source_type TEXT NOT NULL,
            name TEXT NOT NULL,
            location TEXT NOT NULL,
            last_synced_at TEXT,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_sources_type_location
            ON sources (source_type, location);

        CREATE TABLE IF NOT EXISTS skills (
            skill_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT 'general',
            latest_version TEXT,
            latest_sha256 TEXT,
            trust_status TEXT NOT NULL DEFAULT 'unreviewed',
            source_type TEXT NOT NULL DEFAULT 'local',
            source_location TEXT NOT NULL DEFAULT '',
            license TEXT NOT NULL DEFAULT 'unknown',
            compatibility_json TEXT NOT NULL DEFAULT '[]',
            required_tools_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS skill_versions (
            version_id TEXT PRIMARY KEY,
            skill_id TEXT NOT NULL,
            declared_version TEXT,
            revision INTEGER NOT NULL DEFAULT 1,
            sha256 TEXT NOT NULL,
            source_commit TEXT,
            source_id TEXT,
            storage_path TEXT,
            file_count INTEGER NOT NULL DEFAULT 0,
            total_bytes INTEGER NOT NULL DEFAULT 0,
            has_scripts INTEGER NOT NULL DEFAULT 0,
            license TEXT NOT NULL DEFAULT 'unknown',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY (skill_id) REFERENCES skills (skill_id) ON DELETE CASCADE,
            FOREIGN KEY (source_id) REFERENCES sources (source_id) ON DELETE SET NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_skill_versions_skill_sha
            ON skill_versions (skill_id, sha256);

        CREATE TABLE IF NOT EXISTS security_reviews (
            review_id TEXT PRIMARY KEY,
            skill_id TEXT NOT NULL,
            version_sha256 TEXT NOT NULL,
            trust_status TEXT NOT NULL DEFAULT 'unreviewed',
            severity TEXT NOT NULL DEFAULT 'clean',
            findings_json TEXT NOT NULL DEFAULT '[]',
            script_inventory_json TEXT NOT NULL DEFAULT '[]',
            dependencies_json TEXT NOT NULL DEFAULT '[]',
            network_references_json TEXT NOT NULL DEFAULT '[]',
            report_path TEXT,
            reviewer TEXT NOT NULL DEFAULT 'static-scanner',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (skill_id) REFERENCES skills (skill_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_security_reviews_skill_sha
            ON security_reviews (skill_id, version_sha256);

        CREATE TABLE IF NOT EXISTS agents (
            agent_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            detected INTEGER NOT NULL DEFAULT 0,
            root_path TEXT NOT NULL,
            capabilities_json TEXT NOT NULL DEFAULT '{}',
            last_checked_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS installations (
            installation_id TEXT PRIMARY KEY,
            skill_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            destination_path TEXT NOT NULL,
            ownership TEXT NOT NULL DEFAULT 'unmanaged',
            installed_version TEXT,
            installed_sha256 TEXT,
            is_symlink INTEGER NOT NULL DEFAULT 0,
            backup_path TEXT,
            verified INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'installed',
            installed_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (skill_id) REFERENCES skills (skill_id) ON DELETE CASCADE
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_installations_agent_dest
            ON installations (agent_id, destination_path);
        CREATE INDEX IF NOT EXISTS idx_installations_skill
            ON installations (skill_id);

        CREATE TABLE IF NOT EXISTS collections (
            collection_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            scope TEXT NOT NULL DEFAULT 'global',
            skill_ids_json TEXT NOT NULL DEFAULT '[]',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS recommendations (
            recommendation_id TEXT PRIMARY KEY,
            project_id TEXT,
            task_text TEXT,
            skill_id TEXT NOT NULL,
            outcome TEXT NOT NULL,
            score REAL NOT NULL DEFAULT 0.0,
            reasons_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_recommendations_project
            ON recommendations (project_id, created_at);

        CREATE TABLE IF NOT EXISTS evaluations (
            evaluation_id TEXT PRIMARY KEY,
            skill_id TEXT NOT NULL,
            version_sha256 TEXT NOT NULL,
            model TEXT NOT NULL,
            provider TEXT NOT NULL,
            fixture_name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'completed',
            sample_size INTEGER NOT NULL DEFAULT 0,
            metrics_json TEXT NOT NULL DEFAULT '{}',
            limitations_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            completed_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_evaluations_skill
            ON evaluations (skill_id, created_at);

        CREATE TABLE IF NOT EXISTS evaluation_cases (
            case_id TEXT PRIMARY KEY,
            evaluation_id TEXT NOT NULL,
            variant TEXT NOT NULL,
            task_prompt TEXT NOT NULL,
            success INTEGER NOT NULL DEFAULT 0,
            patch_correct INTEGER NOT NULL DEFAULT 0,
            regression INTEGER NOT NULL DEFAULT 0,
            tool_calls_valid INTEGER NOT NULL DEFAULT 1,
            activation_precision REAL NOT NULL DEFAULT 0.0,
            activation_recall REAL NOT NULL DEFAULT 0.0,
            context_bytes INTEGER NOT NULL DEFAULT 0,
            latency_ms REAL NOT NULL DEFAULT 0.0,
            token_count INTEGER NOT NULL DEFAULT 0,
            human_interventions INTEGER NOT NULL DEFAULT 0,
            details_json TEXT NOT NULL DEFAULT '{}',
            FOREIGN KEY (evaluation_id) REFERENCES evaluations (evaluation_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS update_checks (
            check_id TEXT PRIMARY KEY,
            skill_id TEXT NOT NULL,
            installed_sha256 TEXT,
            latest_sha256 TEXT,
            installed_version TEXT,
            latest_version TEXT,
            update_available INTEGER NOT NULL DEFAULT 0,
            changed_files_json TEXT NOT NULL DEFAULT '[]',
            compatibility_changed INTEGER NOT NULL DEFAULT 0,
            review_invalidated INTEGER NOT NULL DEFAULT 0,
            checked_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_update_checks_skill
            ON update_checks (skill_id, checked_at);

        CREATE TABLE IF NOT EXISTS operation_logs (
            log_id TEXT PRIMARY KEY,
            operation TEXT NOT NULL,
            actor TEXT NOT NULL DEFAULT 'system',
            skill_id TEXT,
            agent_id TEXT,
            status TEXT NOT NULL,
            summary TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_operation_logs_created
            ON operation_logs (created_at DESC);
        """,
    ),
    (
        2,
        "discovery_scan_cache_and_source_copies",
        """
        CREATE TABLE IF NOT EXISTS discovery_scan_cache (
            path_key TEXT PRIMARY KEY,
            root_location TEXT NOT NULL,
            agent_id TEXT,
            skill_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            file_count INTEGER NOT NULL DEFAULT 0,
            total_bytes INTEGER NOT NULL DEFAULT 0,
            has_scripts INTEGER NOT NULL DEFAULT 0,
            declared_version TEXT,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_discovery_cache_root
            ON discovery_scan_cache (root_location);

        CREATE TABLE IF NOT EXISTS source_copies (
            copy_id TEXT PRIMARY KEY,
            skill_id TEXT NOT NULL,
            source_location TEXT NOT NULL,
            copy_path TEXT NOT NULL,
            agent_id TEXT,
            ownership TEXT NOT NULL DEFAULT 'unmanaged',
            sha256 TEXT NOT NULL,
            is_symlink INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active',
            updated_at TEXT NOT NULL,
            FOREIGN KEY (skill_id) REFERENCES skills (skill_id) ON DELETE CASCADE
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_source_copies_path
            ON source_copies (copy_path);
        CREATE INDEX IF NOT EXISTS idx_source_copies_skill
            ON source_copies (skill_id, status);
        """,
    ),
]


class SkillDatabase:
    """Thread-safe, WAL-enabled SQLite wrapper with repeatable migrations and batch transactions."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._init_wal()
        self.migrate()

    def _init_wal(self) -> None:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.commit()
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=10000;")
        return conn

    @contextmanager
    def batch_transaction(self) -> Iterator[sqlite3.Connection]:
        """Reuse one connection & single commit across nested repository calls on this thread."""
        existing = getattr(self._local, "conn", None)
        if existing is not None:
            yield existing
            return
        conn = self._connect()
        self._local.conn = conn
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            self._local.conn = None
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        existing = getattr(self._local, "conn", None)
        if existing is not None:
            yield existing
            return
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def migrate(self) -> List[int]:
        applied_now: List[int] = []
        with self.transaction() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                );
                """
            )
            existing = {
                int(row["version"])
                for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
            }
            for version, name, sql in MIGRATIONS:
                if version in existing:
                    continue
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (version, name, utc_now_iso()),
                )
                applied_now.append(version)
        return applied_now

    def get_applied_migrations(self) -> List[dict]:
        with self.transaction() as conn:
            rows = conn.execute(
                "SELECT version, name, applied_at FROM schema_migrations ORDER BY version ASC"
            ).fetchall()
            return [dict(r) for r in rows]
