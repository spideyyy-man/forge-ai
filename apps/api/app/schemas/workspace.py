"""Workspace schemas."""
from pydantic import BaseModel, Field
from uuid import UUID
from datetime import datetime
from typing import Optional, Dict, Any


class WorkspaceCreate(BaseModel):
    device_id: UUID
    name: str = Field(..., min_length=1, max_length=200)
    root_path: str = Field(..., min_length=1, max_length=4096)
    settings: Optional[Dict[str, Any]] = None


class WorkspaceResponse(BaseModel):
    id: UUID
    device_id: UUID
    user_id: UUID
    name: str
    root_path: str
    is_active: bool
    settings: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class WorkspaceUpdate(BaseModel):
    """Mutable workspace metadata; activation is handled by the atomic activate route."""

    name: Optional[str] = None
    settings: Optional[Dict[str, Any]] = None

    model_config = {"extra": "forbid"}


class WorkspaceEditRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=4096)
    content: str = Field(..., max_length=5_000_000)
    dry_run: bool = True
    approved: bool = False


class WorkspaceRevertRequest(BaseModel):
    path: str = Field(..., min_length=1)
    original_content: Optional[str] = Field(default=None, max_length=5_000_000)
    was_created: bool = False
    approved: bool = False


class WorkspaceTerminalRequest(BaseModel):
    command: str = Field(..., min_length=1, max_length=2000)
    cwd: Optional[str] = None
    timeout: int = Field(default=60, ge=1, le=120)
    approved: bool = False
    execution_id: Optional[str] = Field(default=None, max_length=128)


class WorkspaceTerminalCancelRequest(BaseModel):
    execution_id: str = Field(..., min_length=1, max_length=128)


class WorkspaceCheckpointRequest(BaseModel):
    message: Optional[str] = Field(default=None, max_length=200)


class WorkspaceRollbackRequest(BaseModel):
    ref: str = Field(..., min_length=1, max_length=128)
    approved: bool = False
