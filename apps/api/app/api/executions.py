"""User-scoped durable execution assignment endpoints."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.execution_leases import assign_execution
from app.agents.execution_recovery import recover_expired_execution_leases
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.device import Device, DeviceStatus
from app.models.execution import AgentExecution
from app.models.user import User
from app.schemas.execution import ExecutionAssignmentRequest, ExecutionAssignmentResponse
from app.websocket.manager import connection_manager

router = APIRouter()


@router.post("/{execution_id}/assign", response_model=ExecutionAssignmentResponse)
async def assign_execution_to_device(
    execution_id: UUID,
    data: ExecutionAssignmentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lease a running execution to one of the caller's connected local devices."""
    execution = (await db.execute(
        select(AgentExecution).where(
            AgentExecution.id == execution_id,
            AgentExecution.user_id == current_user.id,
        )
    )).scalar_one_or_none()
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution not found")

    device = (await db.execute(
        select(Device).where(
            Device.id == data.device_id,
            Device.user_id == current_user.id,
        )
    )).scalar_one_or_none()
    if device is None or device.status == DeviceStatus.REVOKED:
        raise HTTPException(status_code=404, detail="Device not found")
    if device.status != DeviceStatus.ACTIVE or not connection_manager.is_device_connected(str(device.id)):
        raise HTTPException(status_code=409, detail="Device is not connected")

    assignment = await assign_execution(
        db,
        execution=execution,
        device_id=device.id,
        lease_seconds=data.lease_seconds,
    )
    if assignment is None:
        raise HTTPException(status_code=409, detail="Execution is not running or already has an active lease")

    try:
        await connection_manager.send_to_device(str(device.id), {
            "type": "execution_assignment",
            **assignment,
        })
    except ConnectionError as exc:
        # Release only this assignment. Never clear a lease that another request
        # may have acquired after this one expired.
        await db.execute(
            update(AgentExecution)
            .where(
                AgentExecution.id == execution.id,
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
        )
        await db.commit()
        raise HTTPException(status_code=503, detail="Device disconnected before assignment delivery") from exc

    return ExecutionAssignmentResponse(
        execution_id=execution.id,
        device_id=device.id,
        status=execution.status.value,
        protocol_version=assignment["protocol_version"],
        assignment_message_id=assignment["assignment_message_id"],
        lease_attempt=assignment["attempt"],
        lease_expires_at=assignment["lease_expires_at"],
        accepted_at=execution.accepted_at,
    )


@router.post("/{execution_id}/recover")
async def recover_execution(
    execution_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Clear an expired runtime lease; the workflow itself is never restarted."""
    execution = (await db.execute(
        select(AgentExecution.id).where(
            AgentExecution.id == execution_id, AgentExecution.user_id == current_user.id
        )
    )).scalar_one_or_none()
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution not found")

    recovered = await recover_expired_execution_leases(
        db, execution_id=execution_id, user_id=current_user.id, limit=1
    )
    if not recovered:
        raise HTTPException(
            status_code=409,
            detail="Execution has no expired runtime lease; active or terminal executions cannot be recovered",
        )
    return recovered[0]


@router.get("/{execution_id}/recovery-assessment")
async def get_execution_recovery_assessment(
    execution_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return owner-scoped recovery facts without exposing tool arguments or secrets."""
    execution = (await db.execute(
        select(AgentExecution).where(
            AgentExecution.id == execution_id,
            AgentExecution.user_id == current_user.id,
        )
    )).scalar_one_or_none()
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    return {
        "execution_id": str(execution.id),
        "status": execution.status.value,
        "workflow_phase": execution.workflow_phase,
        "workflow_heartbeat_at": execution.workflow_heartbeat_at,
        "interrupted_at": execution.workflow_interrupted_at,
        "resume_safety": execution.resume_safety,
        "last_checkpoint_id": execution.last_checkpoint_id,
        "ambiguous_in_flight_tool_call": bool(execution.in_flight_tool_call_id),
        "recovery_count": execution.recovery_count,
        "safe_to_auto_resume": False,
        "resume_mode": "fresh_inspection_with_approval",
    }
