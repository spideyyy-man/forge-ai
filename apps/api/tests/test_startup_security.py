"""Tests for startup secret validation and dev-user seed logging safety."""

import logging
import pytest

from app.core.config import DEFAULT_DEV_SECRET_KEY, Settings
import app.main as main_mod


def test_development_allows_default_secret_key():
    cfg = Settings(
        _env_file=None,
        ENVIRONMENT="development",
        DEBUG=True,
        SECRET_KEY=DEFAULT_DEV_SECRET_KEY,
    )
    assert cfg.is_production is False
    assert cfg.requires_strong_secret is False
    cfg.validate_security_settings()


@pytest.mark.parametrize(
    "bad_secret",
    [
        DEFAULT_DEV_SECRET_KEY,
        "",
        "short-secret",
        "my-super-long-change-in-production-placeholder-key-12345",
        "changeme-please-replace-this-key-with-a-real-secret-value",
    ],
)
def test_production_rejects_insecure_secret_keys(bad_secret: str):
    with pytest.raises(ValueError, match="Insecure SECRET_KEY"):
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            DEBUG=False,
            SECRET_KEY=bad_secret,
        )


def test_non_dev_with_debug_false_rejects_default_secret():
    with pytest.raises(ValueError, match="Insecure SECRET_KEY"):
        Settings(
            _env_file=None,
            ENVIRONMENT="staging",
            DEBUG=False,
            SECRET_KEY=DEFAULT_DEV_SECRET_KEY,
        )


def test_production_accepts_strong_secret_key():
    strong = "x9K2mP7vQ4wR8zT1nB5cL0jF3hG6yD9sA2eU4iO7pW"
    cfg = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        DEBUG=False,
        SECRET_KEY=strong,
    )
    assert cfg.is_production is True
    assert cfg.SECRET_KEY == strong


@pytest.mark.asyncio
async def test_seed_dev_user_never_logs_plaintext_password(caplog, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.core.database import Base
    import app.core.database as db_mod

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db_mod, "AsyncSessionLocal", session_factory)

    # Other tests may adjust named logger configuration; keep this assertion isolated.
    monkeypatch.setattr(main_mod.logger, "disabled", False)
    monkeypatch.setattr(main_mod.logger, "propagate", True)
    monkeypatch.setattr(logging.root.manager, "disable", logging.NOTSET)
    with caplog.at_level(logging.DEBUG, logger=main_mod.__name__):
        await main_mod.seed_dev_user()

    full_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert main_mod.DEV_USER_EMAIL in full_logs
    assert main_mod.DEV_USER_PASSWORD not in full_logs
    await engine.dispose()
