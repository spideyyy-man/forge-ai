"""Lease lifecycle for assigning durable executions to authenticated local runtimes."""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.execution import AgentExecution, ExecutionStatus


PROTOCOL_VERSION = 1
DEFAULT_LEASE_SECONDS = 90
MIN_LEASE_SECONDS = 30
MAX_LEASE_SECONDS = 300


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def assign_execution(
    db: AsyncSession,
    *,
    execution: AgentExecution,
    device_id: uuid.UUID,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> dict[str, Any] | None:
    """Atomically claim an unassigned/expired execution lease and return its one-time token."""
    seconds = max(MIN_LEASE_SECONDS, min(int(lease_seconds), MAX_LEASE_SECONDS))
    now = _utcnow()
    token = secrets.token_urlsafe(32)
    message_id = str(uuid.uuid4())
    expires_at = now + timedelta(seconds=seconds)

    result = await db.execute(
        update(AgentExecution)
        .where(
            AgentExecution.id == execution.id,
            AgentExecution.user_id == execution.user_id,
            AgentExecution.status == ExecutionStatus.RUNNING,
            or_(
                AgentExecution.lease_expires_at.is_(None),
                AgentExecution.lease_expires_at <= now,
            ),
        )
        .values(
            assigned_device_id=device_id,
            lease_token_hash=_token_hash(token),
            lease_expires_at=expires_at,
            lease_attempt=AgentExecution.lease_attempt + 1,
            protocol_version=PROTOCOL_VERSION,
            assignment_message_id=message_id,
            accepted_at=None,
            last_heartbeat_at=now,
        )
        .returning(AgentExecution.id)
        .execution_options(synchronize_session=False)
    )
    claimed = result.scalar_one_or_none()
    if claimed is None:
        await db.rollback()
        return None
    await db.commit()
    await db.refresh(execution)
    return {
        "protocol_version": PROTOCOL_VERSION,
        "message_id": message_id,
        "execution_id": str(execution.id),
        "assignment_message_id": message_id,
        "lease_token": token,
        "lease_seconds": seconds,
        "lease_expires_at": expires_at.isoformat(),
        "attempt": execution.lease_attempt,
    }


async def accept_execution_lease(
    db: AsyncSession, *, execution_id: uuid.UUID, device_id: uuid.UUID, lease_token: str
) -> bool:
    """Record runtime acceptance only for the device holding the current unexpired lease."""
    now = _utcnow()
    result = await db.execute(
        update(AgentExecution)
        .where(
            AgentExecution.id == execution_id,
            AgentExecution.assigned_device_id == device_id,
            AgentExecution.lease_token_hash == _token_hash(lease_token),
            AgentExecution.lease_expires_at > now,
            AgentExecution.status == ExecutionStatus.RUNNING,
        )
        .values(accepted_at=now, last_heartbeat_at=now)
        .returning(AgentExecution.id)
        .execution_options(synchronize_session=False)
    )
    accepted = result.scalar_one_or_none() is not None
    if accepted:
        await db.commit()
    else:
        await db.rollback()
    return accepted


async def renew_execution_lease(
    db: AsyncSession,
    *,
    execution_id: uuid.UUID,
    device_id: uuid.UUID,
    lease_token: str,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> datetime | None:
    """Renew a lease only when the authenticated device and secret both match."""
    seconds = max(MIN_LEASE_SECONDS, min(int(lease_seconds), MAX_LEASE_SECONDS))
    now = _utcnow()
    expires_at = now + timedelta(seconds=seconds)
    result = await db.execute(
        update(AgentExecution)
        .where(
            AgentExecution.id == execution_id,
            AgentExecution.assigned_device_id == device_id,
            AgentExecution.lease_token_hash == _token_hash(lease_token),
            AgentExecution.lease_expires_at > now,
            AgentExecution.status == ExecutionStatus.RUNNING,
        )
        .values(lease_expires_at=expires_at, last_heartbeat_at=now)
        .returning(AgentExecution.id)
        .execution_options(synchronize_session=False)
    )
    renewed = result.scalar_one_or_none() is not None
    if renewed:
        await db.commit()
        return expires_at
    await db.rollback()
    return None


async def clear_execution_lease(db: AsyncSession, execution_id: uuid.UUID) -> uuid.UUID | None:
    """Clear assignment credentials when an execution reaches a terminal state."""
    result = await db.execute(
        update(AgentExecution)
        .where(AgentExecution.id == execution_id)
        .values(
            assigned_device_id=None,
            lease_token_hash=None,
            lease_expires_at=None,
            assignment_message_id=None,
            accepted_at=None,
            last_heartbeat_at=None,
        )
        .returning(AgentExecution.id)
        .execution_options(synchronize_session=False)
    )
    cleared = result.scalar_one_or_none()
    if cleared is not None:
        await db.commit()
    return cleared
