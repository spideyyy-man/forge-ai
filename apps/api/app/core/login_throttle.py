"""Database-backed login throttling shared across API workers."""

import hashlib
import hmac
import ipaddress
import time
from dataclasses import dataclass

from sqlalchemy import case, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.login_attempt import LoginAttemptBucket

WINDOW_SECONDS = 15 * 60
LOCK_SECONDS = 15 * 60
ACCOUNT_FAILURE_LIMIT = 5
IP_FAILURE_LIMIT = 30
_CLEANUP_INTERVAL = 100
_cleanup_counter = 0


@dataclass(frozen=True)
class LoginBucket:
    key: str
    limit: int


def _bucket_key(scope: str, value: str) -> str:
    """HMAC identifiers so raw emails and IP addresses are never persisted."""
    message = f"{scope}:{value}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def login_buckets(email: str, client_ip: str) -> tuple[LoginBucket, LoginBucket]:
    normalized_email = email.strip().casefold()
    raw_ip = (client_ip or "unknown").strip()
    try:
        normalized_ip = str(ipaddress.ip_address(raw_ip))
    except ValueError:
        normalized_ip = raw_ip.casefold() or "unknown"
    return (
        LoginBucket(_bucket_key("account", normalized_email), ACCOUNT_FAILURE_LIMIT),
        LoginBucket(_bucket_key("ip", normalized_ip), IP_FAILURE_LIMIT),
    )


async def get_active_lock(db: AsyncSession, buckets: tuple[LoginBucket, ...]) -> int | None:
    """Return remaining lock seconds if either account or source IP is locked."""
    now = int(time.time())
    result = await db.execute(
        select(LoginAttemptBucket.locked_until).where(
            LoginAttemptBucket.bucket_key.in_([bucket.key for bucket in buckets]),
            LoginAttemptBucket.locked_until > now,
        )
    )
    expiries = [expiry for expiry in result.scalars().all() if expiry is not None]
    return max(expiries) - now if expiries else None


async def _prune_expired_buckets(db: AsyncSession, now: int) -> None:
    """Bound table growth without putting cleanup on every authentication request."""
    global _cleanup_counter
    _cleanup_counter += 1
    if _cleanup_counter < _CLEANUP_INTERVAL:
        return
    _cleanup_counter = 0
    await db.execute(
        delete(LoginAttemptBucket).where(
            LoginAttemptBucket.window_started_at < now - WINDOW_SECONDS - LOCK_SECONDS,
            (LoginAttemptBucket.locked_until.is_(None)) | (LoginAttemptBucket.locked_until <= now),
        )
    )


async def record_login_failure(
    db: AsyncSession,
    bucket: LoginBucket,
    *,
    now: int | None = None,
) -> bool:
    """Atomically record a failure and return whether this attempt triggered a lock."""
    now = int(time.time()) if now is None else now
    table = LoginAttemptBucket.__table__
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        insert_stmt = pg_insert(table)
    elif dialect == "sqlite":
        insert_stmt = sqlite_insert(table)
    else:
        raise RuntimeError(f"Login throttling is unsupported for database dialect: {dialect}")

    locked = table.c.locked_until.is_not(None) & (table.c.locked_until > now)
    reset = (table.c.window_started_at <= now - WINDOW_SECONDS) | (
        table.c.locked_until.is_not(None) & (table.c.locked_until <= now)
    )
    next_count = case(
        (locked, table.c.failed_attempts),
        (reset, 1),
        else_=table.c.failed_attempts + 1,
    )
    next_window = case(
        (locked, table.c.window_started_at),
        (reset, now),
        else_=table.c.window_started_at,
    )
    next_lock = case(
        (locked, table.c.locked_until),
        (reset, None),
        (table.c.failed_attempts + 1 >= bucket.limit, now + LOCK_SECONDS),
        else_=None,
    )
    statement = (
        insert_stmt.values(
            bucket_key=bucket.key,
            failed_attempts=1,
            window_started_at=now,
            locked_until=None,
        )
        .on_conflict_do_update(
            index_elements=[table.c.bucket_key],
            set_={
                "failed_attempts": next_count,
                "window_started_at": next_window,
                "locked_until": next_lock,
            },
        )
        .returning(table.c.locked_until)
    )
    result = await db.execute(statement)
    locked_until = result.scalar_one_or_none()
    await _prune_expired_buckets(db, now)
    await db.flush()
    return locked_until is not None and locked_until > now


async def clear_account_failures(db: AsyncSession, account_bucket: LoginBucket) -> None:
    """Clear only the successfully authenticated account bucket, not the shared IP bucket."""
    await db.execute(
        delete(LoginAttemptBucket).where(LoginAttemptBucket.bucket_key == account_bucket.key)
    )
