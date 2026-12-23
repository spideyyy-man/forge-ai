"""Project management routes."""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID

from app.core.client_paths import path_rules
from app.agents.tool_dispatcher import execute_remote_tool
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.project_settings import normalize_project_settings
from app.models.device import Device, DeviceStatus
from app.models.user import User
from app.models.project import Project, ProjectStatus
from app.models.workspace import Workspace
from app.schemas.project import ProjectCreate, ProjectResponse, ProjectUpdate
from app.websocket.manager import connection_manager

router = APIRouter()


@router.post("/", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    data: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a project whose root is inside the user's selected workspace."""
    workspace_result = await db.execute(
        select(Workspace).where(
            Workspace.id == data.workspace_id,
            Workspace.user_id == current_user.id,
        )
    )
    workspace = workspace_result.scalar_one_or_none()
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")

    paths = path_rules(workspace.root_path)
    workspace_root = paths.realpath(paths.abspath(workspace.root_path))
    project_root = paths.realpath(paths.abspath(data.root_path))
    try:
        within_workspace = paths.normcase(paths.commonpath([workspace_root, project_root])) == paths.normcase(workspace_root)
    except ValueError:
        within_workspace = False
    if not within_workspace:
        raise HTTPException(status_code=422, detail="Project root must be inside the selected workspace")

    project = Project(
        workspace_id=data.workspace_id,
        user_id=current_user.id,
        name=data.name,
        description=data.description,
        root_path=data.root_path,
        privacy_mode=data.privacy_mode,
        settings=normalize_project_settings(data.settings or {}),
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project


@router.get("/", response_model=list[ProjectResponse])
async def list_projects(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List user's projects."""
    result = await db.execute(select(Project).where(Project.user_id == current_user.id))
    return result.scalars().all()


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get project details."""
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: UUID,
    data: ProjectUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update project."""
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    updates = data.model_dump(exclude_unset=True)
    if "settings" in updates and isinstance(updates["settings"], dict):
        merged = dict(project.settings or {})
        merged.update(updates["settings"])
        project.settings = normalize_project_settings(merged)
        updates.pop("settings")

    for field, value in updates.items():
        setattr(project, field, value)

    await db.commit()
    await db.refresh(project)
    return project


async def _resolve_project_device(project: Project, current_user: User, db: AsyncSession) -> str | None:
    """Return the connected device_id for a project's workspace (or None if offline)."""
    ws_res = await db.execute(
        select(Workspace).where(Workspace.id == project.workspace_id, Workspace.user_id == current_user.id)
    )
    ws = ws_res.scalar_one_or_none()
    if ws:
        dev_res = await db.execute(
            select(Device).where(Device.id == ws.device_id, Device.user_id == current_user.id)
        )
        dev = dev_res.scalar_one_or_none()
        if dev and dev.status != DeviceStatus.REVOKED and connection_manager.is_device_connected(str(dev.id)):
            return str(dev.id)
    return None


@router.post("/{project_id}/map", response_model=ProjectResponse)
async def refresh_project_map(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Inspect the project repository on the connected local agent and persist the real repository map."""
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    device_id = await _resolve_project_device(project, current_user, db)
    cur_settings = dict(project.settings or {})

    if not device_id:
        cur_settings["indexing_state"] = "offline"
        cur_settings["indexing_error"] = "Local agent is offline. Connect your device to scan this project."
        project.settings = cur_settings
        await db.commit()
        await db.refresh(project)
        return project

    try:
        inspected = await execute_remote_tool(
            device_id,
            "inspect_project_architecture",
            {"root_path": project.root_path},
            user_id=str(current_user.id),
            timeout_seconds=45,
        )
    except Exception as exc:
        cur_settings["indexing_state"] = "failed"
        cur_settings["indexing_error"] = str(exc)
        project.settings = cur_settings
        project.status = ProjectStatus.ACTIVE
        await db.commit()
        await db.refresh(project)
        return project

    if not isinstance(inspected, dict) or not inspected.get("success", False):
        cur_settings["indexing_state"] = "failed"
        cur_settings["indexing_error"] = (
            str(inspected.get("error")) if isinstance(inspected, dict) and inspected.get("error") else "Repository scan failed."
        )
        project.settings = cur_settings
        project.status = ProjectStatus.ACTIVE
        await db.commit()
        await db.refresh(project)
        return project

    # Also attempt symbol indexing (non-fatal: if symbol indexing fails, mark partial).
    symbol_stats = None
    idx_state = "ready"
    idx_error = None
    try:
        idx_res = await execute_remote_tool(
            device_id,
            "index_workspace",
            {"root_path": project.root_path},
            user_id=str(current_user.id),
            timeout_seconds=60,
        )
        if isinstance(idx_res, dict) and not idx_res.get("error"):
            symbol_stats = idx_res
        else:
            idx_state = "partial"
            idx_error = str(idx_res.get("error") if isinstance(idx_res, dict) else "Symbol indexing incomplete.")
    except Exception as exc:
        idx_state = "partial"
        idx_error = f"Symbol index unavailable: {exc}"

    langs = [entry["language"] for entry in inspected.get("languages", []) if isinstance(entry, dict) and entry.get("language")]
    frameworks = [str(f) for f in inspected.get("frameworks", [])]

    project.detected_languages = langs
    project.detected_frameworks = frameworks
    project.last_indexed_at = datetime.now(timezone.utc)
    project.status = ProjectStatus.ACTIVE

    cur_settings["indexing_state"] = idx_state
    cur_settings["indexing_error"] = idx_error
    cur_settings["repository_map"] = {
        "root_path": inspected.get("root_path", project.root_path),
        "total_source_files": inspected.get("total_source_files", 0),
        "folders": inspected.get("folders", []),
        "entry_points": inspected.get("entry_points", []),
        "test_locations": inspected.get("test_locations", []),
        "languages": inspected.get("languages", []),
        "frameworks": frameworks,
        "symbol_stats": symbol_stats,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    }
    project.settings = cur_settings

    await db.commit()
    await db.refresh(project)
    return project


@router.get("/{project_id}/history")
async def get_project_history(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return real Git commits and FORGE checkpoints labeled distinctly."""
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    device_id = await _resolve_project_device(project, current_user, db)
    if not device_id:
        return {
            "connected": False,
            "is_git_repo": False,
            "git_commits": [],
            "forge_checkpoints": [],
            "error": "Local agent is offline. Connect your device to inspect Git history and Forge checkpoints.",
        }

    git_commits = []
    forge_checkpoints = []
    is_git_repo = False
    error = None

    try:
        log_res = await execute_remote_tool(
            device_id,
            "git_log",
            {"repo_path": project.root_path, "max_count": 20},
            user_id=str(current_user.id),
            timeout_seconds=25,
        )
        if isinstance(log_res, dict) and log_res.get("success"):
            is_git_repo = True
            git_commits = log_res.get("commits", [])
        elif isinstance(log_res, dict) and log_res.get("error"):
            error = str(log_res["error"])
    except Exception as exc:
        error = str(exc)

    try:
        ckpt_res = await execute_remote_tool(
            device_id,
            "git_list_checkpoints",
            {"repo_path": project.root_path, "limit": 20},
            user_id=str(current_user.id),
            timeout_seconds=25,
        )
        if isinstance(ckpt_res, dict) and ckpt_res.get("success"):
            is_git_repo = True
            forge_checkpoints = ckpt_res.get("checkpoints", [])
    except Exception:
        pass

    return {
        "connected": True,
        "is_git_repo": is_git_repo,
        "git_commits": git_commits,
        "forge_checkpoints": forge_checkpoints,
        "error": None if is_git_repo else error,
    }


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a project."""
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    await db.delete(project)
    await db.commit()
