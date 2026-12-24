"""Durable persistence for agent execution lifecycle and replayable activity events.

AgentRun remains the compact UI-facing snapshot. AgentExecution + AgentExecutionEvent
provide immutable run generations and an append-only, monotonically sequenced event history.
"""
import asyncio
import logging
import uuid as _uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Union

from sqlalchemy import case, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.run import AgentRun, AgentRunStatus
from app.models.execution import AgentExecution, AgentExecutionEvent, ExecutionStatus
from app.models.device import Device, DeviceStatus

logger = logging.getLogger(__name__)
MAX_EVENTS = 500


def _coerce(value) -> Optional[_uuid.UUID]:
    try:
        return _uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None


def slim_event(event: Dict[str, Any]) -> Dict[str, Any]:
    """Keep only replay-relevant fields; drop large tool arguments."""
    out: Dict[str, Any] = {"type": event.get("event_type") or event.get("type") or "activity"}
    if "tool" in event:
        out["tool"] = event["tool"]
    if "ok" in event:
        out["ok"] = event["ok"]
    if event.get("tool_call_id"):
        out["tool_call_id"] = str(event["tool_call_id"])[:200]
    if event.get("checkpoint_id"):
        out["checkpoint_id"] = str(event["checkpoint_id"])
    if out["type"] == "skills_activated":
        skill_ids = event.get("skill_ids")
        if isinstance(skill_ids, list):
            out["skill_ids"] = [str(value)[:80] for value in skill_ids[:4] if isinstance(value, str)]
        sources = event.get("sources")
        if isinstance(sources, list):
            out["sources"] = [str(value)[:40] for value in sources[:4] if isinstance(value, str)]
    if out["type"] == "audit_result":
        out["verdict"] = str(event.get("verdict"))[:40]
        out["summary"] = str(event.get("summary") or "")[:400]
        out["findings"] = (event.get("findings") or [])[:8]
        out["model"] = event.get("model")
        out["will_fix"] = bool(event.get("will_fix"))
    args = event.get("arguments")
    if isinstance(args, dict):
        out["target"] = (
            args.get("path") or args.get("command") or args.get("query")
            or args.get("project_path") or args.get("repo_path") or ""
        )
    return out


def _execution_status(status: Union[str, AgentRunStatus]) -> ExecutionStatus:
    value = status.value if isinstance(status, AgentRunStatus) else str(status)
    return ExecutionStatus(value)


async def _latest_execution(db: AsyncSession, conversation_id, user_id):
    return (await db.execute(
        select(AgentExecution)
        .where(
            AgentExecution.conversation_id == conversation_id,
            AgentExecution.user_id == user_id,
        )
        .order_by(AgentExecution.started_at.desc(), AgentExecution.created_at.desc(), AgentExecution.id.desc())
        .limit(1)
    )).scalar_one_or_none()


async def start_run(conversation_id, user_id, description: str = "") -> Optional[str]:
    """Start a new execution generation with a stable ID across transient DB retries."""
    cid, uid = _coerce(conversation_id), _coerce(user_id)
    if cid is None or uid is None:
        return None
    now = datetime.now(timezone.utc)
    execution_id = _uuid.uuid4()
    for attempt in range(7):
        try:
            async with AsyncSessionLocal() as db:
                existing = await db.get(AgentExecution, execution_id)
                if existing is not None:
                    return str(existing.id)
                execution = AgentExecution(
                    id=execution_id,
                    conversation_id=cid,
                    user_id=uid,
                    status=ExecutionStatus.RUNNING,
                    description=(description or "")[:4000],
                    last_event_sequence=0,
                    started_at=now,
                    workflow_heartbeat_at=now,
                    workflow_phase="STARTING",
                    workflow_instance_id=str(_uuid.uuid4()),
                )
                db.add(execution)

                row = (await db.execute(
                    select(AgentRun).where(AgentRun.conversation_id == cid)
                )).scalar_one_or_none()
                if row is None:
                    row = AgentRun(conversation_id=cid, user_id=uid)
                    db.add(row)
                row.user_id = uid
                row.status = AgentRunStatus.RUNNING
                row.description = (description or "")[:4000]
                row.events = []
                row.modified_files = []
                row.executed_commands = []
                row.verification_passed = None
                row.error = None
                row.final_text = None
                row.started_at = now
                row.completed_at = None
                await db.commit()
                return str(execution_id)
        except OperationalError as exc:
            if "locked" not in str(exc).lower() or attempt == 6:
                logger.warning("start_run failed for %s: %s", conversation_id, exc)
                return None
            await asyncio.sleep(min(0.1 * (2 ** attempt), 1.0))
        except IntegrityError:
            # If a commit succeeded but its acknowledgement was lost, the stable ID
            # makes retry idempotent. Otherwise surface the conflict without duplicating.
            async with AsyncSessionLocal() as db:
                existing = await db.get(AgentExecution, execution_id)
                if existing is not None:
                    return str(existing.id)
            logger.warning("start_run hit an integrity conflict for %s", conversation_id)
            return None
        except Exception as exc:
            logger.warning("start_run failed for %s: %s", conversation_id, exc)
            return None
    return None


async def is_execution_active(execution_id) -> bool:
    """Return whether this exact execution generation is still allowed to act."""
    execution_uuid = _coerce(execution_id)
    if execution_uuid is None:
        return False
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(AgentExecution.id).where(
                AgentExecution.id == execution_uuid,
                AgentExecution.status == ExecutionStatus.RUNNING,
            )
        )
        return result.scalar_one_or_none() is not None


async def touch_workflow_heartbeat(execution_id, *, phase: str | None = None) -> bool:
    """Refresh the owning workflow worker heartbeat without persisting sensitive graph state."""
    execution_uuid = _coerce(execution_id)
    if execution_uuid is None:
        return False
    now = datetime.now(timezone.utc)
    values = {"workflow_heartbeat_at": now}
    if phase:
        values["workflow_phase"] = str(phase)[:80]
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            update(AgentExecution)
            .where(AgentExecution.id == execution_uuid, AgentExecution.status == ExecutionStatus.RUNNING)
            .values(**values)
            .returning(AgentExecution.id)
            .execution_options(synchronize_session=False)
        )
        touched = result.scalar_one_or_none() is not None
        if touched:
            await db.commit()
        else:
            await db.rollback()
        return touched


async def assign_to_device(execution_id, user_id, device_id, *, lease_seconds: int = 90) -> bool:
    """Bind a running execution to an owner's connected local device with a renewable lease."""
    execution_uuid = _coerce(execution_id)
    user_uuid = _coerce(user_id)
    device_uuid = _coerce(device_id)
    if execution_uuid is None or user_uuid is None or device_uuid is None:
        return False

    from app.agents.execution_leases import assign_execution
    from app.websocket.manager import connection_manager

    async with AsyncSessionLocal() as db:
        execution = (await db.execute(
            select(AgentExecution).where(
                AgentExecution.id == execution_uuid,
                AgentExecution.user_id == user_uuid,
                AgentExecution.status == ExecutionStatus.RUNNING,
            )
        )).scalar_one_or_none()
        device = (await db.execute(
            select(Device).where(
                Device.id == device_uuid,
                Device.user_id == user_uuid,
                Device.status == DeviceStatus.ACTIVE,
            )
        )).scalar_one_or_none()
        if execution is None or device is None or not connection_manager.is_device_connected(str(device_uuid)):
            return False

        assignment = await assign_execution(
            db, execution=execution, device_id=device_uuid, lease_seconds=lease_seconds
        )
        if assignment is None:
            return False
        try:
            await connection_manager.send_to_device(str(device_uuid), {
                "type": "execution_assignment",
                **assignment,
            })
            return True
        except ConnectionError:
            await db.execute(
                update(AgentExecution)
                .where(
                    AgentExecution.id == execution_uuid,
                    AgentExecution.assignment_message_id == assignment["assignment_message_id"],
                )
                .values(
                    assigned_device_id=None,
                    lease_token_hash=None,
                    lease_expires_at=None,
                    assignment_message_id=None,
                    accepted_at=None,
                    last_heartbeat_at=None,
                )
                .execution_options(synchronize_session=False)
            )
            await db.commit()
            logger.info("Execution %s was not assigned because device %s disconnected", execution_uuid, device_uuid)
            return False


async def append_event(conversation_id, event: Dict[str, Any], message_id: str | None = None, *, execution_id=None, strict: bool = False) -> Optional[int]:
    """Append an event atomically; retries with the same message_id are idempotent."""
    cid = _coerce(conversation_id)
    if cid is None:
        return None
    event_key = str(message_id or _uuid.uuid4())
    if len(event_key) > 64:
        logger.warning("append_event rejected oversized message_id")
        return None
    payload = slim_event(event)
    event_type = str(payload.pop("type", "activity"))[:80]
    try:
        async with AsyncSessionLocal() as db:
            row = (await db.execute(
                select(AgentRun).where(AgentRun.conversation_id == cid)
            )).scalar_one_or_none()
            if row is None:
                if strict:
                    raise RuntimeError("Run snapshot is unavailable; refusing an untracked side effect")
                return None

            expected_execution_id = _coerce(execution_id) if execution_id is not None else None
            if execution_id is not None and expected_execution_id is None:
                raise RuntimeError("Invalid execution generation ID")
            execution = (
                await db.get(AgentExecution, expected_execution_id)
                if expected_execution_id is not None
                else await _latest_execution(db, cid, row.user_id)
            )
            if expected_execution_id is not None and (
                execution is None
                or execution.conversation_id != cid
                or execution.user_id != row.user_id
                or execution.status != ExecutionStatus.RUNNING
            ):
                await db.rollback()
                if strict:
                    raise RuntimeError("Execution generation is no longer active; side effect fenced")
                return
            if execution is None:
                # Backfill legacy runs created before the execution-ledger migration.
                execution = AgentExecution(
                    conversation_id=cid,
                    user_id=row.user_id,
                    status=_execution_status(row.status),
                    description=(row.description or "")[:4000],
                    last_event_sequence=0,
                    started_at=row.started_at or datetime.now(timezone.utc),
                    completed_at=row.completed_at,
                )
                db.add(execution)
                await db.flush()

            existing = (await db.execute(
                select(AgentExecutionEvent).where(
                    AgentExecutionEvent.execution_id == execution.id,
                    AgentExecutionEvent.message_id == event_key,
                )
            )).scalar_one_or_none()
            if existing is not None:
                existing_sequence = int(existing.sequence)
                await db.rollback()
                return existing_sequence

            occurred_at = datetime.now(timezone.utc)
            execution_updates = {
                "last_event_sequence": AgentExecution.last_event_sequence + 1,
                "workflow_heartbeat_at": occurred_at,
            }
            if event_type in {"planner_started", "inspection_started", "coding_started", "verification_started", "repair_started"}:
                execution_updates["workflow_phase"] = event_type.removesuffix("_started").upper()
            elif event_type == "tool_call":
                execution_updates["workflow_phase"] = "TOOL_EXECUTION"
                execution_updates["in_flight_tool_call_id"] = str(payload.get("tool_call_id") or "unknown")[:200]
            elif event_type == "tool_result":
                call_id = str(payload.get("tool_call_id") or "")[:200]
                execution_updates["in_flight_tool_call_id"] = (
                    case(
                        (AgentExecution.in_flight_tool_call_id == call_id, None),
                        else_=AgentExecution.in_flight_tool_call_id,
                    ) if call_id else None
                )
                execution_updates["workflow_phase"] = "CODING"
            elif event_type == "checkpoint_created" and payload.get("checkpoint_id"):
                execution_updates["last_checkpoint_id"] = str(payload["checkpoint_id"])[:200]

            # This UPDATE is the event-generation fence. If interruption wins the
            # race after the earlier read, no event can be appended to the stopped run.
            next_sequence = (await db.execute(
                update(AgentExecution)
                .where(
                    AgentExecution.id == execution.id,
                    AgentExecution.status == ExecutionStatus.RUNNING,
                )
                .values(**execution_updates)
                .returning(AgentExecution.last_event_sequence)
                .execution_options(synchronize_session=False)
            )).scalar_one_or_none()
            if next_sequence is None:
                await db.rollback()
                if strict:
                    raise RuntimeError("Execution generation is no longer active; event fenced")
                return None

            db.add(AgentExecutionEvent(
                execution_id=execution.id,
                sequence=next_sequence,
                message_id=event_key,
                event_type=event_type,
                payload=payload,
                occurred_at=datetime.now(timezone.utc),
            ))
            # The fence UPDATE above serializes writers; re-read the snapshot under
            # that lock so another process's entries are not overwritten.
            await db.refresh(row, attribute_names=["events"])
            events = list(row.events or [])
            if len(events) < MAX_EVENTS:
                events.append({"seq": next_sequence - 1, "type": event_type, **payload})
                row.events = events
            await db.commit()
            return int(next_sequence)
    except IntegrityError:
        # A concurrent retry may win the unique message_id constraint. Recover its
        # committed sequence so the live notification remains deduplicable.
        logger.debug("append_event duplicate message_id ignored for %s", conversation_id)
        expected_id = _coerce(execution_id) if execution_id is not None else None
        async with AsyncSessionLocal() as db:
            if expected_id:
                execution = await db.get(AgentExecution, expected_id)
            else:
                run = (await db.execute(select(AgentRun).where(AgentRun.conversation_id == cid))).scalar_one_or_none()
                execution = await _latest_execution(db, cid, run.user_id) if run else None
            if execution is not None:
                existing = (await db.execute(select(AgentExecutionEvent.sequence).where(
                    AgentExecutionEvent.execution_id == execution.id,
                    AgentExecutionEvent.message_id == event_key,
                ))).scalar_one_or_none()
                if existing is not None:
                    return int(existing)
        if strict:
            raise
        return None
    except Exception as exc:
        logger.warning("append_event failed for %s: %s", conversation_id, exc)
        if strict:
            raise
        return None
    return None


async def get_execution_event_page(
    conversation_id,
    user_id,
    *,
    after_sequence: int = 0,
    limit: int = 100,
    execution_id=None,
) -> Optional[Dict[str, Any]]:
    """Return one immutable-generation page plus its cursor metadata.

    Supplying execution_id pins pagination to the same generation even if a newer
    execution starts while a client is fetching subsequent pages.
    """
    cid, uid = _coerce(conversation_id), _coerce(user_id)
    if cid is None or uid is None:
        return None
    safe_limit = max(1, min(int(limit), 500))
    safe_cursor = max(0, int(after_sequence))
    requested_execution_id = _coerce(execution_id) if execution_id is not None else None
    if execution_id is not None and requested_execution_id is None:
        return None

    async with AsyncSessionLocal() as db:
        if requested_execution_id is not None:
            execution = (await db.execute(
                select(AgentExecution).where(
                    AgentExecution.id == requested_execution_id,
                    AgentExecution.conversation_id == cid,
                    AgentExecution.user_id == uid,
                )
            )).scalar_one_or_none()
        else:
            execution = await _latest_execution(db, cid, uid)
        if execution is None:
            return None

        rows = (await db.execute(
            select(AgentExecutionEvent)
            .where(
                AgentExecutionEvent.execution_id == execution.id,
                AgentExecutionEvent.sequence > safe_cursor,
            )
            .order_by(AgentExecutionEvent.sequence.asc())
            .limit(safe_limit + 1)
        )).scalars().all()
        has_more = len(rows) > safe_limit
        rows = rows[:safe_limit]
        events = [
            {
                "sequence": item.sequence,
                "message_id": item.message_id,
                "type": item.event_type,
                **(item.payload or {}),
                "occurred_at": item.occurred_at.isoformat() if item.occurred_at else None,
            }
            for item in rows
        ]
        return {
            "execution_id": str(execution.id),
            "execution_status": execution.status.value,
            "last_sequence": int(execution.last_event_sequence or 0),
            "events": events,
            "next_after_sequence": events[-1]["sequence"] if events else safe_cursor,
            "has_more": has_more,
        }


async def list_execution_events(
    conversation_id, user_id, *, after_sequence: int = 0, limit: int = 100, execution_id=None
) -> List[Dict[str, Any]]:
    """Backward-compatible list helper; new clients should use get_execution_event_page."""
    page = await get_execution_event_page(
        conversation_id,
        user_id,
        after_sequence=after_sequence,
        limit=limit,
        execution_id=execution_id,
    )
    return page["events"] if page else []


async def finish_run(
    conversation_id,
    *,
    status: Union[str, AgentRunStatus],
    final_text: Optional[str] = None,
    modified_files: Optional[List[str]] = None,
    executed_commands: Optional[List[Dict[str, Any]]] = None,
    verification_passed: Optional[bool] = None,
    error: Optional[str] = None,
    execution_id=None,
) -> None:
    """Finish the UI snapshot only if this worker still owns the current generation."""
    cid = _coerce(conversation_id)
    if cid is None:
        return False
    try:
        run_status = status if isinstance(status, AgentRunStatus) else AgentRunStatus(status)
        now = datetime.now(timezone.utc)
        async with AsyncSessionLocal() as db:
            row = (await db.execute(
                select(AgentRun).where(AgentRun.conversation_id == cid)
            )).scalar_one_or_none()
            if row is None:
                return False
            execution = await _latest_execution(db, cid, row.user_id)
            expected_execution_id = _coerce(execution_id) if execution_id is not None else None
            if execution_id is not None and (
                expected_execution_id is None or execution is None or execution.id != expected_execution_id
                or execution.status != ExecutionStatus.RUNNING
            ):
                await db.rollback()
                logger.info("Ignoring finish from superseded execution generation %s", execution_id)
                return False
            release_device_id = None
            release_execution_id = None
            if execution:
                # Capture the currently assigned runtime for a best-effort release.
                # The status compare-and-set below remains the authoritative fence.
                release_device_id = str(execution.assigned_device_id) if execution.assigned_device_id else None
                # Compare-and-set terminal transition: a late worker cannot overwrite
                # INTERRUPTED (or another terminal state) after recovery has won.
                terminal_update = await db.execute(
                    update(AgentExecution)
                    .where(
                        AgentExecution.id == execution.id,
                        AgentExecution.status == ExecutionStatus.RUNNING,
                    )
                    .values(
                        status=_execution_status(run_status),
                        completed_at=now,
                        assigned_device_id=None,
                        lease_token_hash=None,
                        lease_expires_at=None,
                        assignment_message_id=None,
                        accepted_at=None,
                        last_heartbeat_at=None,
                        workflow_heartbeat_at=None,
                        workflow_instance_id=None,
                        workflow_phase="FINISHED",
                        in_flight_tool_call_id=None,
                    )
                    .returning(AgentExecution.id)
                    .execution_options(synchronize_session=False)
                )
                terminal_id = terminal_update.scalar_one_or_none()
                if terminal_id is None:
                    await db.rollback()
                    logger.info("Ignoring late terminal transition for non-running execution %s", execution.id)
                    return False
                if release_device_id:
                    release_execution_id = str(execution.id)
            row.status = run_status
            if final_text is not None:
                row.final_text = final_text[:8000]
            if modified_files is not None:
                row.modified_files = modified_files
            if executed_commands is not None:
                row.executed_commands = executed_commands
            if verification_passed is not None:
                row.verification_passed = verification_passed
            if error is not None:
                row.error = error[:4000]
            row.completed_at = now
            await db.commit()
        if release_device_id and release_execution_id:
            from app.websocket.manager import connection_manager
            try:
                await connection_manager.send_to_device(release_device_id, {
                    "type": "execution_release",
                    "protocol_version": 1,
                    "message_id": str(_uuid.uuid4()),
                    "execution_id": release_execution_id,
                    "reason": run_status.value.lower(),
                })
            except ConnectionError:
                logger.debug("Execution %s finished after its device disconnected", release_execution_id)
        return True
    except Exception as exc:
        logger.warning("finish_run failed for %s: %s", conversation_id, exc)
        return False


async def get_run(conversation_id) -> Optional[AgentRun]:
    """Load the UI snapshot and hydrate its event stream from the durable ledger."""
    cid = _coerce(conversation_id)
    if cid is None:
        return None
    async with AsyncSessionLocal() as db:
        row = (await db.execute(
            select(AgentRun).where(AgentRun.conversation_id == cid)
        )).scalar_one_or_none()
        if row is None:
            return None
        execution = await _latest_execution(db, cid, row.user_id)
        if execution:
            events = (await db.execute(
                select(AgentExecutionEvent)
                .where(AgentExecutionEvent.execution_id == execution.id)
                .order_by(AgentExecutionEvent.sequence.desc())
                .limit(MAX_EVENTS)
            )).scalars().all()
            if events:
                events.reverse()
                row.events = [
                    {"seq": item.sequence - 1, "type": item.event_type, **(item.payload or {})}
                    for item in events
                ]
        return row
