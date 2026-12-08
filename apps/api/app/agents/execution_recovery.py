"""Safe recovery of expired runtime leases; never restarts workflow execution."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.execution import AgentExecution, ExecutionStatus
from app.models.run import AgentRun, AgentRunStatus


async def recover_expired_execution_leases(
    db: AsyncSession, *, limit: int = 100, execution_id: UUID | None = None, user_id: UUID | None = None
) -> list[dict]:
    """Invalidate expired RUNNING leases in a bounded, concurrency-safe sweep.

    The conditional UPDATE is the claim: concurrent sweepers can only recover a row
    once because the winner clears lease_expires_at. No workflow is restarted.
    """
    now = datetime.now(timezone.utc)
    safe_limit = max(1, min(int(limit), 500))
    stmt = (
        select(AgentExecution.id, AgentExecution.assigned_device_id)
        .where(
            AgentExecution.status == ExecutionStatus.RUNNING,
            AgentExecution.lease_expires_at.is_not(None),
            AgentExecution.lease_expires_at <= now,
        )
        .order_by(AgentExecution.lease_expires_at.asc())
        .limit(safe_limit)
    )
    if execution_id is not None:
        stmt = stmt.where(AgentExecution.id == execution_id)
    if user_id is not None:
        stmt = stmt.where(AgentExecution.user_id == user_id)

    candidates = (await db.execute(stmt)).all()
    recovered = []
    for candidate_id, previous_device_id in candidates:
        result = await db.execute(
            update(AgentExecution)
            .where(
                AgentExecution.id == candidate_id,
                AgentExecution.status == ExecutionStatus.RUNNING,
                AgentExecution.lease_expires_at.is_not(None),
                AgentExecution.lease_expires_at <= now,
            )
            .values(
                assigned_device_id=None,
                lease_token_hash=None,
                lease_expires_at=None,
                assignment_message_id=None,
                accepted_at=None,
                last_heartbeat_at=None,
                recovery_count=AgentExecution.recovery_count + 1,
                last_recovered_at=now,
                last_recovery_reason="lease_expired",
            )
            .returning(AgentExecution.id)
            .execution_options(synchronize_session=False)
        )
        if result.scalar_one_or_none() is not None:
            recovered.append({
                "execution_id": str(candidate_id),
                "previous_device_id": str(previous_device_id) if previous_device_id else None,
                "reason": "lease_expired",
                "recovery_count_incremented": True,
                "ready_for_reassignment": True,
            })
    if recovered:
        await db.commit()
    else:
        await db.rollback()
    return recovered


async def interrupt_stale_workflows(db: AsyncSession, *, stale_after_seconds: int = 90, limit: int = 100, execution_id: UUID | None = None, user_id: UUID | None = None) -> list[dict]:
    """Mark workflows abandoned by a dead API worker; never replay their graph."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=max(30, int(stale_after_seconds)))
    safe_limit = max(1, min(int(limit), 500))
    candidate_stmt = (
        select(AgentExecution.id, AgentExecution.conversation_id, AgentExecution.in_flight_tool_call_id,
               AgentExecution.last_checkpoint_id)
        .where(
            AgentExecution.status == ExecutionStatus.RUNNING,
            or_(
                AgentExecution.workflow_heartbeat_at <= cutoff,
                (AgentExecution.workflow_heartbeat_at.is_(None) & (AgentExecution.started_at <= cutoff)),
            ),
        )
        .order_by(AgentExecution.started_at.asc())
        .limit(safe_limit)
    )
    if execution_id is not None:
        candidate_stmt = candidate_stmt.where(AgentExecution.id == execution_id)
    if user_id is not None:
        candidate_stmt = candidate_stmt.where(AgentExecution.user_id == user_id)
    candidates = (await db.execute(candidate_stmt)).all()
    interrupted = []
    for execution_id, conversation_id, in_flight_call_id, checkpoint_id in candidates:
        safety = "REVIEW_REQUIRED" if in_flight_call_id else (
            "CHECKPOINT_INSPECTION_REQUIRED" if checkpoint_id else "INSPECTION_ONLY"
        )
        result = await db.execute(
            update(AgentExecution)
            .where(
                AgentExecution.id == execution_id,
                AgentExecution.status == ExecutionStatus.RUNNING,
                or_(
                    AgentExecution.workflow_heartbeat_at <= cutoff,
                    (AgentExecution.workflow_heartbeat_at.is_(None) & (AgentExecution.started_at <= cutoff)),
                ),
            )
            .values(
                status=ExecutionStatus.INTERRUPTED,
                completed_at=now,
                workflow_interrupted_at=now,
                workflow_phase="INTERRUPTED",
                resume_safety=safety,
                recovery_count=AgentExecution.recovery_count + 1,
                last_recovered_at=now,
                last_recovery_reason="workflow_heartbeat_expired",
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
        if result.scalar_one_or_none() is None:
            continue
        await db.execute(
            update(AgentRun)
            .where(AgentRun.conversation_id == conversation_id, AgentRun.status == AgentRunStatus.RUNNING)
            .values(
                status=AgentRunStatus.FAILED,
                completed_at=now,
                error=("Workflow worker heartbeat expired. Manual inspection is required before resuming. "
                       f"Resume safety: {safety}."),
            )
        )
        interrupted.append({
            "execution_id": str(execution_id),
            "conversation_id": str(conversation_id),
            "resume_safety": safety,
            "last_checkpoint_id": checkpoint_id,
            "ambiguous_tool_call": bool(in_flight_call_id),
        })
    if interrupted:
        await db.commit()
    else:
        await db.rollback()
    return interrupted
