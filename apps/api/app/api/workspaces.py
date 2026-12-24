"""Workspace management and workspace-scoped local-agent tool routes."""
import ntpath
import posixpath
import re
import uuid as _uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from uuid import UUID

from app.agents.approval_policy import effective_mode, is_high_risk_command, normalize_policy
from app.agents.tool_dispatcher import execute_remote_tool
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.approval import ApprovalPolicy
from app.models.conversation import Conversation
from app.models.execution import AgentExecution, ExecutionStatus
from app.models.project import Project
from app.models.device import Device, DeviceStatus
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.workspace import (
    WorkspaceCheckpointRequest,
    WorkspaceCreate,
    WorkspaceEditRequest,
    WorkspaceResponse,
    WorkspaceRevertRequest,
    WorkspaceRollbackRequest,
    WorkspaceTerminalCancelRequest,
    WorkspaceTerminalRequest,
    WorkspaceUpdate,
)
from app.websocket.manager import connection_manager

router = APIRouter()

_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def _is_windows_root(root_path: str) -> bool:
    return bool(_WIN_DRIVE_RE.match(root_path)) or "\\" in root_path


def _resolve_workspace_path(root_path: str, target_path: Optional[str]) -> str:
    """Resolve and strictly contain target_path inside workspace.root_path.

    This enforces workspace scoping at the API boundary before dispatching to
    the local agent (which independently enforces canonical containment, symlink
    checks, and protected-file rules).
    """
    root = (root_path or "").strip()
    if not root:
        raise HTTPException(status_code=400, detail="Workspace root path is empty")

    if not target_path or not target_path.strip():
        return root

    raw = target_path.strip()
    if any(ord(ch) < 32 for ch in raw):
        raise HTTPException(status_code=403, detail="Invalid characters in path")
    if raw.startswith("\\\\") or raw.startswith("//"):
        raise HTTPException(status_code=403, detail="UNC and device paths are not permitted")

    remainder = _WIN_DRIVE_RE.sub("", raw, count=1)
    if ":" in remainder:
        raise HTTPException(status_code=403, detail="Alternate data streams are not permitted")
    if ".." in remainder.replace("\\", "/").split("/"):
        raise HTTPException(status_code=403, detail="Path traversal ('..') is not permitted")

    if _is_windows_root(root):
        norm_root = ntpath.normpath(root)
        if ntpath.isabs(raw):
            candidate = ntpath.normpath(raw)
        else:
            candidate = ntpath.normpath(ntpath.join(norm_root, raw.replace("/", "\\")))
        root_cmp = norm_root.lower().rstrip("\\")
        cand_cmp = candidate.lower().rstrip("\\")
        if cand_cmp != root_cmp and not cand_cmp.startswith(root_cmp + "\\"):
            raise HTTPException(status_code=403, detail="Target path is outside the approved workspace root")
        return candidate

    norm_root = posixpath.normpath(root)
    if posixpath.isabs(raw):
        candidate = posixpath.normpath(raw)
    else:
        candidate = posixpath.normpath(posixpath.join(norm_root, raw.replace("\\", "/")))
    root_cmp = norm_root.rstrip("/")
    cand_cmp = candidate.rstrip("/")
    if cand_cmp != root_cmp and not cand_cmp.startswith(root_cmp + "/"):
        raise HTTPException(status_code=403, detail="Target path is outside the approved workspace root")
    return candidate


async def _get_owned_workspace_and_device(
    workspace_id: UUID,
    current_user: User,
    db: AsyncSession,
) -> tuple[Workspace, str]:
    """Load an owned workspace and verify its paired local agent is currently connected."""
    result = await db.execute(
        select(Workspace).where(Workspace.id == workspace_id, Workspace.user_id == current_user.id)
    )
    workspace = result.scalar_one_or_none()
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")

    dev_res = await db.execute(
        select(Device).where(Device.id == workspace.device_id, Device.user_id == current_user.id)
    )
    device = dev_res.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Paired device for this workspace was not found")
    if device.status == DeviceStatus.REVOKED:
        raise HTTPException(status_code=403, detail="The device for this workspace has been revoked")

    device_id = str(device.id)
    if not connection_manager.is_device_connected(device_id):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Local agent is disconnected. Start the paired agent on your machine and try again.",
        )
    return workspace, device_id


async def _load_user_policy(user_id: UUID, db: AsyncSession) -> dict:
    """Load the user's persisted approval policy (falling back to safe defaults)."""
    row = (
        await db.execute(select(ApprovalPolicy).where(ApprovalPolicy.user_id == user_id))
    ).scalar_one_or_none()
    return normalize_policy(row.modes if row else None)


async def _dispatch_tool(
    device_id: str,
    tool_name: str,
    arguments: dict,
    user_id: str,
    timeout_seconds: int = 60,
) -> dict:
    """Dispatch a tool to the connected local agent and map transport/security errors cleanly."""
    try:
        res = await execute_remote_tool(
            device_id,
            tool_name,
            arguments,
            user_id=user_id,
            timeout_seconds=timeout_seconds,
        )
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc

    if isinstance(res, dict) and res.get("error") and not res.get("success", False):
        err_lower = str(res["error"]).lower()
        if any(k in err_lower for k in ("outside approved", "protected file", "permission", "traversal", "symlink")):
            raise HTTPException(status_code=403, detail=str(res["error"]))
    return res if isinstance(res, dict) else {"success": True, "result": res}


@router.post("/", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    data: WorkspaceCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a workspace only on a non-revoked device owned by this user."""
    device_result = await db.execute(
        select(Device).where(
            Device.id == data.device_id,
            Device.user_id == current_user.id,
        )
    )
    device = device_result.scalar_one_or_none()
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    if device.status == DeviceStatus.REVOKED:
        raise HTTPException(status_code=403, detail="The device has been revoked")

    # Workspace setup may precede pairing. All remote operations still require
    # an owned, non-revoked device with an authenticated live agent connection.
    workspace = Workspace(
        device_id=device.id,
        user_id=current_user.id,
        name=data.name,
        root_path=data.root_path,
        settings=data.settings or {},
    )
    db.add(workspace)
    await db.commit()
    await db.refresh(workspace)
    return workspace


@router.get("/", response_model=list[WorkspaceResponse])
async def list_workspaces(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List user's workspaces."""
    result = await db.execute(select(Workspace).where(Workspace.user_id == current_user.id))
    return result.scalars().all()


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get workspace details."""
    result = await db.execute(
        select(Workspace).where(Workspace.id == workspace_id, Workspace.user_id == current_user.id)
    )
    workspace = result.scalar_one_or_none()
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace


@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
async def update_workspace(
    workspace_id: UUID,
    data: WorkspaceUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update workspace."""
    result = await db.execute(
        select(Workspace).where(Workspace.id == workspace_id, Workspace.user_id == current_user.id)
    )
    workspace = result.scalar_one_or_none()
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(workspace, field, value)

    await db.commit()
    await db.refresh(workspace)
    return workspace


@router.post("/{workspace_id}/activate", response_model=WorkspaceResponse)
async def activate_workspace(
    workspace_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Make this the single active workspace (the folder the agent works in).

    Deactivates all the user's other workspaces so exactly one is active — the
    agent workflow targets `Workspace.is_active == True`.
    """
    result = await db.execute(
        select(Workspace).where(Workspace.id == workspace_id, Workspace.user_id == current_user.id)
    )
    workspace = result.scalar_one_or_none()
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")

    await db.execute(
        update(Workspace).where(Workspace.user_id == current_user.id).values(is_active=False)
    )
    workspace.is_active = True
    await db.commit()
    await db.refresh(workspace)
    return workspace


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    workspace_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a workspace."""
    result = await db.execute(
        select(Workspace).where(Workspace.id == workspace_id, Workspace.user_id == current_user.id)
    )
    workspace = result.scalar_one_or_none()
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    await db.delete(workspace)
    await db.commit()


# --- Real workspace tool endpoints (proxied to connected local agent) ---

@router.get("/{workspace_id}/files")
async def list_workspace_files(
    workspace_id: UUID,
    path: Optional[str] = Query(default=None, description="Relative or absolute path inside the workspace"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List directory contents inside an approved workspace via the paired local agent."""
    workspace, device_id = await _get_owned_workspace_and_device(workspace_id, current_user, db)
    target = _resolve_workspace_path(workspace.root_path, path)
    return await _dispatch_tool(
        device_id,
        "list_directory",
        {"path": target},
        user_id=str(current_user.id),
    )


@router.get("/{workspace_id}/file")
async def read_workspace_file(
    workspace_id: UUID,
    path: str = Query(..., min_length=1, description="Relative or absolute file path inside the workspace"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Read a file inside an approved workspace via the paired local agent."""
    workspace, device_id = await _get_owned_workspace_and_device(workspace_id, current_user, db)
    target = _resolve_workspace_path(workspace.root_path, path)
    return await _dispatch_tool(
        device_id,
        "read_file",
        {"path": target},
        user_id=str(current_user.id),
    )


@router.post("/{workspace_id}/edit")
async def edit_workspace_file(
    workspace_id: UUID,
    data: WorkspaceEditRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Preview a unified diff (dry_run=True) or apply an approved edit (dry_run=False)."""
    workspace, device_id = await _get_owned_workspace_and_device(workspace_id, current_user, db)
    target = _resolve_workspace_path(workspace.root_path, data.path)

    if not data.dry_run:
        user_policy = await _load_user_policy(current_user.id, db)
        mode = effective_mode("apply_edit", {"path": target}, user_policy)
        if mode == "approve" and not data.approved:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Explicit approval required before writing file. Review the diff preview and confirm.",
            )

    return await _dispatch_tool(
        device_id,
        "apply_edit",
        {"path": target, "content": data.content, "dry_run": data.dry_run},
        user_id=str(current_user.id),
    )


@router.post("/{workspace_id}/revert")
async def revert_workspace_file(
    workspace_id: UUID,
    data: WorkspaceRevertRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Revert a file using the captured undo buffer (requires explicit approval)."""
    if not data.approved:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Explicit confirmation required before reverting file changes.",
        )
    workspace, device_id = await _get_owned_workspace_and_device(workspace_id, current_user, db)
    target = _resolve_workspace_path(workspace.root_path, data.path)
    return await _dispatch_tool(
        device_id,
        "revert_file",
        {
            "path": target,
            "original_content": data.original_content,
            "was_created": data.was_created,
        },
        user_id=str(current_user.id),
    )


@router.post("/{workspace_id}/terminal")
async def execute_workspace_command(
    workspace_id: UUID,
    data: WorkspaceTerminalRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Execute a terminal command inside the workspace, enforcing approval policy & safety floor."""
    workspace, device_id = await _get_owned_workspace_and_device(workspace_id, current_user, db)
    cwd = _resolve_workspace_path(workspace.root_path, data.cwd)

    user_policy = await _load_user_policy(current_user.id, db)
    mode = effective_mode("execute_command", {"command": data.command}, user_policy)
    high_risk = is_high_risk_command(data.command)

    if mode == "approve" and not data.approved:
        return {
            "success": False,
            "approval_required": True,
            "high_risk": high_risk,
            "command": data.command,
            "cwd": cwd,
            "message": (
                "High-risk command requires explicit approval."
                if high_risk
                else "Command execution requires your approval under the current policy."
            ),
        }

    execution_id = (data.execution_id or "").strip() or str(_uuid.uuid4())
    result = await _dispatch_tool(
        device_id,
        "execute_command",
        {
            "command": data.command,
            "cwd": cwd,
            "timeout": data.timeout,
            "execution_id": execution_id,
        },
        user_id=str(current_user.id),
        timeout_seconds=data.timeout + 15,
    )
    if isinstance(result, dict):
        result.setdefault("execution_id", execution_id)
    return result


@router.post("/{workspace_id}/terminal/cancel")
async def cancel_workspace_command(
    workspace_id: UUID,
    data: WorkspaceTerminalCancelRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Propagate terminal cancellation to the paired local agent to terminate the process tree."""
    _, device_id = await _get_owned_workspace_and_device(workspace_id, current_user, db)
    try:
        await connection_manager.send_to_device(
            device_id,
            {
                "type": "cancel_execution",
                "execution_id": data.execution_id,
            },
        )
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail="Local agent disconnected before receiving the cancellation request.") from exc
    return {
        "success": True,
        "execution_id": data.execution_id,
        "cancel_sent": True,
    }


@router.get("/{workspace_id}/git/status")
async def workspace_git_status(
    workspace_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get Git status for an approved workspace."""
    workspace, device_id = await _get_owned_workspace_and_device(workspace_id, current_user, db)
    return await _dispatch_tool(
        device_id,
        "git_status",
        {"repo_path": workspace.root_path},
        user_id=str(current_user.id),
    )


@router.get("/{workspace_id}/git/diff")
async def workspace_git_diff(
    workspace_id: UUID,
    staged: bool = Query(default=False),
    file: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get Git diff for an approved workspace."""
    workspace, device_id = await _get_owned_workspace_and_device(workspace_id, current_user, db)
    args = {"repo_path": workspace.root_path, "staged": staged}
    if file:
        args["file"] = file
    return await _dispatch_tool(
        device_id,
        "git_diff",
        args,
        user_id=str(current_user.id),
    )


@router.post("/{workspace_id}/git/checkpoint")
async def workspace_git_checkpoint(
    workspace_id: UUID,
    data: WorkspaceCheckpointRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a non-destructive FORGE Git checkpoint preserving all pre-existing work."""
    workspace, device_id = await _get_owned_workspace_and_device(workspace_id, current_user, db)
    return await _dispatch_tool(
        device_id,
        "git_create_checkpoint",
        {"repo_path": workspace.root_path, "message": data.message},
        user_id=str(current_user.id),
    )


@router.post("/{workspace_id}/git/rollback")
async def workspace_git_rollback(
    workspace_id: UUID,
    data: WorkspaceRollbackRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Roll back workspace to a FORGE checkpoint (requires explicit confirmation)."""
    if not data.approved:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Explicit confirmation required before rolling back workspace state.",
        )
    workspace, device_id = await _get_owned_workspace_and_device(workspace_id, current_user, db)
    running = await db.scalar(
        select(AgentExecution.id)
        .join(Conversation, Conversation.id == AgentExecution.conversation_id)
        .join(Project, Project.id == Conversation.project_id)
        .where(Project.workspace_id == workspace.id, AgentExecution.status == ExecutionStatus.RUNNING)
        .limit(1)
    )
    if running:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A task is still running in this folder. Stop it or wait for it to finish, then revert.",
        )
    return await _dispatch_tool(
        device_id,
        "git_rollback",
        {"repo_path": workspace.root_path, "ref": data.ref},
        user_id=str(current_user.id),
        # It snapshots first, then restores; giving up early would report a failure that then succeeds.
        timeout_seconds=180,
    )
