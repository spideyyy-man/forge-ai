"""Development startup migrations must work on fresh and older SQLite databases."""

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from app.core.config import settings
from app.main import _run_dev_migrations


def _migration_config():
    from pathlib import Path

    return Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))


def _assert_head_schema(database_path):
    engine = create_engine(f"sqlite:///{database_path}")
    try:
        inspector = inspect(engine)
        assert "execution_mode" in {
            column["name"] for column in inspector.get_columns("conversations")
        }
        assert "conversation_contexts" in inspector.get_table_names()
        device_columns = {column["name"] for column in inspector.get_columns("devices")}
        assert {"pairing_failed_attempts", "pairing_locked_until"} <= device_columns

        assert "login_attempt_buckets" in inspector.get_table_names()
        assert "device_transport_messages" in inspector.get_table_names()
        transport_columns = {
            column["name"] for column in inspector.get_columns("device_transport_messages")
        }
        assert {
            "device_id", "direction", "message_id", "payload_hash",
            "encrypted_payload", "status", "replay_safe", "attempts", "resolution", "resolved_at",
        } <= transport_columns
        transport_indexes = {
            index["name"] for index in inspector.get_indexes("device_transport_messages")
        }
        assert "ix_device_transport_pending" in transport_indexes
        assert "ix_device_transport_reconciliation" in transport_indexes
        login_columns = {
            column["name"] for column in inspector.get_columns("login_attempt_buckets")
        }
        required_login_columns = {
            "bucket_key",
            "failed_attempts",
            "window_started_at",
            "locked_until",
        }
        assert required_login_columns <= login_columns
        login_indexes = {index["name"] for index in inspector.get_indexes("login_attempt_buckets")}
        assert "ix_login_attempt_buckets_window_started_at" in login_indexes

        with engine.connect() as connection:
            revision = connection.exec_driver_sql(
                "SELECT version_num FROM alembic_version"
            ).scalar_one()
        assert revision == "20261224_01"
        assert "model_usage" in inspector.get_table_names()
    finally:
        engine.dispose()


def test_dev_migrations_upgrade_a_fresh_database(tmp_path, monkeypatch):
    database_path = tmp_path / "fresh.sqlite3"
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{database_path}")

    _run_dev_migrations()
    _assert_head_schema(database_path)

    # Startup may run repeatedly; applying the same head must be idempotent.
    _run_dev_migrations()
    _assert_head_schema(database_path)


def test_dev_migrations_upgrade_a_pre_execution_mode_database(tmp_path, monkeypatch):
    database_path = tmp_path / "legacy.sqlite3"
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{database_path}")
    command.upgrade(_migration_config(), "20261204_01")

    engine = create_engine(f"sqlite:///{database_path}")
    try:
        assert "execution_mode" not in {
            column["name"] for column in inspect(engine).get_columns("conversations")
        }
    finally:
        engine.dispose()

    _run_dev_migrations()
    _assert_head_schema(database_path)
