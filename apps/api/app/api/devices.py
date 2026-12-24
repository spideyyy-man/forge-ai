"""Device management routes."""
import asyncio
import ntpath
import posixpath
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import case, or_, select, update
from uuid import UUID

from app.agents.tool_dispatcher import execute_remote_tool
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import generate_device_token, generate_pairing_code, hash_device_token
from app.models.user import User
from app.models.device import Device, DeviceStatus
from app.models.device_transport import DeviceTransportMessage, TransportStatus
from app.schemas.device import (
    DeviceRegister,
    DevicePair,
    DeviceResponse,
    DeviceStatusUpdate,
    WorkspaceApprovalRequest,
)
from app.websocket.manager import connection_manager

router = APIRouter()


def _with_presence(device: Device) -> DeviceResponse:
    """Build a response and stamp the live connection state from the socket map."""
    resp = DeviceResponse.model_validate(device)
    resp.is_connected = connection_manager.is_device_connected(str(device.id))
    return resp


@router.post("/register", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
async def register_device(
    data: DeviceRegister,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Register a new device and generate a pairing code."""
    pairing_code = generate_pairing_code()

    device = Device(
        user_id=current_user.id,
        name=data.name,
        device_type=data.device_type,
        status=DeviceStatus.PENDING,
        pairing_code=pairing_code,
        pairing_code_expires_at=datetime.now(timezone.utc) + timedelta(minutes=settings.PAIRING_CODE_EXPIRE_MINUTES),
        os_info=data.os_info,
    )
    db.add(device)
    await db.commit()
    await db.refresh(device)
    return device


PAIRING_MAX_FAILED_ATTEMPTS = 5
PAIRING_LOCKOUT_DURATION = timedelta(minutes=10)


@router.post("/pair")
async def pair_device(
    data: DevicePair,
    db: AsyncSession = Depends(get_db),
):
    """Pair a device with a one-time code and persistent brute-force lockout."""
    now = datetime.now(timezone.utc)
    result = await db.execute(select(Device).where(Device.id == data.device_id))
    device = result.scalar_one_or_none()

    if device is None:
        raise HTTPException(status_code=404, detail="Invalid or expired pairing code.")

    device_status = str(getattr(device.status, "value", device.status)).upper()
    if device_status == "ACTIVE":
        raise HTTPException(
            status_code=409,
            detail="Device is already paired. Reconnect with the saved credentials (run the agent with no --pair).",
        )
    if device_status == "REVOKED":
        raise HTTPException(status_code=403, detail="Device has been revoked. Register a new device to pair.")
    if device_status != "PENDING":
        raise HTTPException(status_code=404, detail="Invalid or expired pairing code.")

    locked_until = device.pairing_locked_until
    if locked_until is not None and locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    if locked_until is not None and locked_until > now:
        retry_after = max(1, int((locked_until - now).total_seconds()))
        raise HTTPException(
            status_code=429,
            detail="Too many failed pairing attempts. Try again after the lockout expires.",
            headers={"Retry-After": str(retry_after)},
        )

    expires_at = device.pairing_code_expires_at
    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if now > expires_at:
            raise HTTPException(status_code=400, detail="Pairing code has expired")

    # A completed lockout resets only after its full duration has elapsed.
    if device.pairing_failed_attempts >= PAIRING_MAX_FAILED_ATTEMPTS:
        await db.execute(
            update(Device)
            .where(Device.id == device.id, Device.status == DeviceStatus.PENDING)
            .values(pairing_failed_attempts=0, pairing_locked_until=None)
        )
        await db.commit()
        device.pairing_failed_attempts = 0
        device.pairing_locked_until = None

    supplied_code = data.pairing_code.strip().upper()
    expected_code = device.pairing_code or ""
    if not secrets.compare_digest(expected_code.encode(), supplied_code.encode()):
        next_attempt_count = Device.pairing_failed_attempts + 1
        await db.execute(
            update(Device)
            .where(
                Device.id == device.id,
                Device.status == DeviceStatus.PENDING,
                Device.pairing_failed_attempts < PAIRING_MAX_FAILED_ATTEMPTS,
            )
            .values(
                pairing_failed_attempts=next_attempt_count,
                pairing_locked_until=case(
                    (next_attempt_count >= PAIRING_MAX_FAILED_ATTEMPTS, now + PAIRING_LOCKOUT_DURATION),
                    else_=Device.pairing_locked_until,
                ),
            )
        )
        await db.commit()
        refreshed = await db.execute(
            select(Device.pairing_failed_attempts, Device.pairing_locked_until)
            .where(Device.id == device.id)
        )
        attempts, current_lockout = refreshed.one()
        if attempts >= PAIRING_MAX_FAILED_ATTEMPTS:
            retry_after = PAIRING_LOCKOUT_DURATION.seconds
            if current_lockout is not None:
                lock_value = current_lockout
                if lock_value.tzinfo is None:
                    lock_value = lock_value.replace(tzinfo=timezone.utc)
                retry_after = max(1, int((lock_value - now).total_seconds()))
            raise HTTPException(
                status_code=429,
                detail="Too many failed pairing attempts. Pairing is temporarily locked.",
                headers={"Retry-After": str(retry_after)},
            )
        raise HTTPException(status_code=404, detail="Invalid or expired pairing code.")

    auth_token = generate_device_token()
    paired = await db.execute(
        update(Device)
        .execution_options(synchronize_session=False)
        .where(
            Device.id == device.id,
            Device.status == DeviceStatus.PENDING,
            Device.pairing_code == expected_code,
            Device.pairing_failed_attempts < PAIRING_MAX_FAILED_ATTEMPTS,
            or_(Device.pairing_locked_until.is_(None), Device.pairing_locked_until <= now),
            or_(Device.pairing_code_expires_at.is_(None), Device.pairing_code_expires_at > now),
        )
        .values(
            auth_token_hash=hash_device_token(auth_token),
            status=DeviceStatus.ACTIVE,
            pairing_code=None,
            pairing_code_expires_at=None,
            pairing_failed_attempts=0,
            pairing_locked_until=None,
        )
    )
    await db.commit()
    if paired.rowcount != 1:
        latest = await db.execute(select(Device.status).where(Device.id == device.id))
        latest_status = latest.scalar_one_or_none()
        if str(getattr(latest_status, "value", latest_status)).upper() == "ACTIVE":
            raise HTTPException(status_code=409, detail="Device is already paired.")
        raise HTTPException(status_code=429, detail="Pairing attempt could not be completed. Retry after the lockout expires.")

    return {"device_id": str(device.id), "auth_token": auth_token, "status": "paired"}


@router.get("/", response_model=list[DeviceResponse])
async def list_devices(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List user's devices."""
    result = await db.execute(select(Device).where(Device.user_id == current_user.id))
    return [_with_presence(d) for d in result.scalars().all()]


class TransportResolutionRequest(BaseModel):
    action: str = Field(..., pattern="^(confirm_processed|abandon)$")


@router.get("/transport/reconciliation")
async def list_transport_reconciliation(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List unresolved uncertain transport receipts belonging to the current user."""
    result = await db.execute(
        select(DeviceTransportMessage, Device.name)
        .join(Device, Device.id == DeviceTransportMessage.device_id)
        .where(
            Device.user_id == current_user.id,
            DeviceTransportMessage.status == TransportStatus.UNCERTAIN,
            DeviceTransportMessage.resolution.is_(None),
        )
        .order_by(DeviceTransportMessage.created_at.desc())
        .limit(250)
    )
    rows = result.all()
    items = [{
        "id": str(message.id),
        "device_id": str(message.device_id),
        "device_name": device_name,
        "message_id": message.message_id,
        "message_type": message.message_type,
        "direction": message.direction.value,
        "status": message.status.value,
        "replay_safe": message.replay_safe,
        "attempts": message.attempts,
        "last_sent_at": message.last_sent_at.isoformat() if message.last_sent_at else None,
        "created_at": message.created_at.isoformat(),
    } for message, device_name in rows]
    return {
        "total": len(items),
        "items": items,
        "policy": "Uncertain messages are never automatically retried. Resolve only after checking the real-world outcome.",
    }


@router.post("/{device_id}/transport/{message_id}/resolve")
async def resolve_transport_message(
    device_id: UUID,
    message_id: str,
    data: TransportResolutionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Record an explicit human decision; this endpoint never resends a message."""
    device = await _get_owned_device(device_id, current_user, db)
    now = datetime.now(timezone.utc)
    resolution = "confirmed_processed" if data.action == "confirm_processed" else "abandoned"
    values = {"resolution": resolution, "resolved_at": now}
    if data.action == "confirm_processed":
        values.update({
            "status": TransportStatus.ACKED,
            "acknowledged_at": now,
        })
    result = await db.execute(update(DeviceTransportMessage).where(
        DeviceTransportMessage.device_id == device.id,
        DeviceTransportMessage.message_id == message_id,
        DeviceTransportMessage.status == TransportStatus.UNCERTAIN,
        DeviceTransportMessage.resolution.is_(None),
    ).values(**values))
    await db.commit()
    if result.rowcount != 1:
        raise HTTPException(status_code=409, detail="Transport message was already resolved or is no longer available.")
    return {
        "message_id": message_id,
        "resolution": resolution,
        "resolved_at": now.isoformat(),
        "resent": False,
    }


@router.get("/{device_id}", response_model=DeviceResponse)
async def get_device(
    device_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get device details."""
    result = await db.execute(
        select(Device).where(Device.id == device_id, Device.user_id == current_user.id)
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    return _with_presence(device)


@router.patch("/{device_id}", response_model=DeviceResponse)
async def update_device(
    device_id: UUID,
    data: DeviceStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update device status."""
    result = await db.execute(
        select(Device).where(Device.id == device_id, Device.user_id == current_user.id)
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(device, field, value)

    await db.commit()
    await db.refresh(device)
    return device


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_device(
    device_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Revoke a device."""
    result = await db.execute(
        select(Device).where(Device.id == device_id, Device.user_id == current_user.id)
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    device.status = DeviceStatus.REVOKED
    device.auth_token_hash = None
    device.pairing_code = None
    device.pairing_code_expires_at = None
    await db.commit()
    await connection_manager.disconnect_and_close_device(str(device.id), reason="Device revoked")


async def _request_workspace_approval(device_id: str, user_id: str, action: str, path: str | None = None) -> dict:
    """Send a scoped workspace approval control request and await the paired agent."""
    if not connection_manager.is_device_connected(device_id):
        raise HTTPException(status_code=503, detail="Local agent is disconnected.")
    correlation_id = str(uuid.uuid4())
    future = asyncio.get_running_loop().create_future()
    connection_manager.pending_requests[correlation_id] = {
        "future": future,
        "device_id": device_id,
        "user_id": user_id,
        "request_type": "workspace_approval",
    }
    try:
        try:
            await connection_manager.send_to_device(device_id, {
                "type": "workspace_approval_request",
                "correlation_id": correlation_id,
                "action": action,
                "path": path,
            })
        except ConnectionError as exc:
            raise HTTPException(status_code=503, detail="Local agent disconnected before receiving the folder request.") from exc
        try:
            response = await asyncio.wait_for(future, timeout=25)
        except asyncio.TimeoutError as exc:
            raise HTTPException(status_code=504, detail="The local agent did not respond to the folder request.") from exc
        except ConnectionError as exc:
            raise HTTPException(status_code=503, detail="Local agent disconnected during the folder request.") from exc
    finally:
        connection_manager.pending_requests.pop(correlation_id, None)

    if not response.get("success"):
        raise HTTPException(status_code=400, detail=response.get("error") or "The local agent rejected this folder request.")
    return response


async def _get_owned_device(device_id: UUID, current_user: User, db: AsyncSession) -> Device:
    result = await db.execute(select(Device).where(
        Device.id == device_id,
        Device.user_id == current_user.id,
    ))
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    if device.status == DeviceStatus.REVOKED:
        raise HTTPException(status_code=403, detail="Device has been revoked")
    return device


@router.get("/{device_id}/workspace-approvals")
async def list_device_workspace_approvals(
    device_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the actual approved roots reported by the owner's connected local agent."""
    device = await _get_owned_device(device_id, current_user, db)
    result = await _request_workspace_approval(str(device.id), str(current_user.id), "list")
    return {
        "device_id": str(device.id),
        "approved_workspaces": result.get("approved_workspaces", []),
    }


@router.post("/{device_id}/workspace-approvals")
async def update_device_workspace_approval(
    device_id: UUID,
    data: WorkspaceApprovalRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Inspect, explicitly approve, or revoke one exact folder on an owned device."""
    if data.action in {"approve", "revoke"} and not data.confirmed:
        raise HTTPException(status_code=409, detail="Explicit confirmation is required for this access change.")
    device = await _get_owned_device(device_id, current_user, db)
    return await _request_workspace_approval(
        str(device.id),
        str(current_user.id),
        data.action,
        data.path,
    )


_SAFE_FOLDER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,119}$")


class DeviceFolderCreateRequest(BaseModel):
    parent_path: str = Field(..., min_length=1, max_length=1024)
    folder_name: str = Field(..., min_length=1, max_length=120)
    confirmed: bool = False
    children: List[str] = Field(default_factory=list)


def _join_device_path(parent: str, child: str) -> str:
    if "\\" in parent or re.match(r"^[A-Za-z]:", parent):
        return ntpath.normpath(ntpath.join(parent, child))
    return posixpath.normpath(posixpath.join(parent, child))


@router.get("/{device_id}/folders")
async def list_device_folders(
    device_id: UUID,
    path: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List approved folder roots or subdirectories inside an approved root on the connected local agent."""
    device = await _get_owned_device(device_id, current_user, db)
    dev_id = str(device.id)
    if not connection_manager.is_device_connected(dev_id):
        raise HTTPException(status_code=503, detail="Local agent is disconnected. Start the local agent and try again.")

    approvals = await _request_workspace_approval(dev_id, str(current_user.id), "list")
    approved_roots: List[str] = approvals.get("approved_workspaces", [])

    if not path or not path.strip():
        return {
            "device_id": dev_id,
            "current_path": None,
            "approved_workspaces": approved_roots,
            "folders": [
                {
                    "name": root.replace("\\", "/").rstrip("/").split("/")[-1] or root,
                    "path": root,
                }
                for root in approved_roots
            ],
        }

    target = path.strip()
    try:
        res = await execute_remote_tool(
            dev_id,
            "list_directory",
            {"path": target},
            user_id=str(current_user.id),
            timeout_seconds=30,
        )
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc

    if isinstance(res, dict) and not res.get("success", True):
        err = str(res.get("error") or "Could not list folder.")
        code = 403 if any(k in err.lower() for k in ("outside approved", "traversal", "symlink", "permission")) else 400
        raise HTTPException(status_code=code, detail=err)

    entries = res.get("entries", []) if isinstance(res, dict) else []
    folders = [
        {
            "name": e["name"],
            "path": _join_device_path(target, e["name"]),
        }
        for e in entries
        if e.get("type") == "directory" and not e.get("skipped")
    ]
    return {
        "device_id": dev_id,
        "current_path": target,
        "approved_workspaces": approved_roots,
        "folders": sorted(folders, key=lambda f: f["name"].lower()),
    }


@router.post("/{device_id}/folders", status_code=status.HTTP_201_CREATED)
async def create_device_folder(
    device_id: UUID,
    data: DeviceFolderCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new project folder (and optional child workstream folders) inside an approved parent folder."""
    if not data.confirmed:
        raise HTTPException(
            status_code=409,
            detail="Explicit confirmation of the exact target path is required before creating a folder.",
        )

    folder_name = data.folder_name.strip()
    if (
        not _SAFE_FOLDER_NAME_RE.match(folder_name)
        or "/" in folder_name
        or "\\" in folder_name
        or ".." in folder_name
    ):
        raise HTTPException(
            status_code=422,
            detail="Folder name must be a simple folder name without path separators or '..'.",
        )

    clean_children: List[str] = []
    for child in data.children:
        c = child.strip()
        if not c:
            continue
        if not _SAFE_FOLDER_NAME_RE.match(c) or "/" in c or "\\" in c or ".." in c:
            raise HTTPException(status_code=422, detail=f"Invalid child folder name: {c}")
        clean_children.append(c)

    device = await _get_owned_device(device_id, current_user, db)
    dev_id = str(device.id)
    if not connection_manager.is_device_connected(dev_id):
        raise HTTPException(status_code=503, detail="Local agent is disconnected. Start the local agent and try again.")

    target_path = _join_device_path(data.parent_path.strip(), folder_name)
    try:
        res = await execute_remote_tool(
            dev_id,
            "create_directory",
            {"path": target_path},
            user_id=str(current_user.id),
            timeout_seconds=30,
        )
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc

    if isinstance(res, dict) and not res.get("success", True):
        err = str(res.get("error") or "Could not create folder.")
        code = 403 if any(k in err.lower() for k in ("outside approved", "traversal", "symlink", "permission")) else 400
        raise HTTPException(status_code=code, detail=err)

    created_children: List[str] = []
    for child in clean_children:
        child_path = _join_device_path(target_path, child)
        child_res = await execute_remote_tool(
            dev_id,
            "create_directory",
            {"path": child_path},
            user_id=str(current_user.id),
            timeout_seconds=30,
        )
        if isinstance(child_res, dict) and child_res.get("success", True):
            created_children.append(child_path)

    # Every edit starts with a Git snapshot, so a folder without Git could never be edited.
    try:
        git = await execute_remote_tool(
            dev_id, "git_init", {"repo_path": target_path}, user_id=str(current_user.id), timeout_seconds=30)
    except Exception:
        git = {}  # the first edit offers it again

    return {
        "success": True,
        "path": target_path,
        "children_created": created_children,
        "git_ready": bool(git.get("success")),
    }
