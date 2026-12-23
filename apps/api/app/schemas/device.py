"""Device schemas."""
from pydantic import BaseModel, Field, field_validator
from uuid import UUID
from datetime import datetime
from typing import Optional, Dict, Any, Literal

from app.models.device import DeviceType


class DeviceRegister(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    device_type: DeviceType = DeviceType.WINDOWS
    os_info: Optional[Dict[str, Any]] = None

    @field_validator("device_type", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.upper() if isinstance(v, str) else v


class DevicePair(BaseModel):
    pairing_code: str = Field(..., min_length=6, max_length=16)
    device_id: UUID


class DeviceResponse(BaseModel):
    id: UUID
    user_id: UUID
    name: str
    device_type: str
    status: str
    pairing_code: Optional[str] = None
    last_seen_at: Optional[datetime] = None
    agent_version: Optional[str] = None
    os_info: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    # Live truth: whether the agent currently holds an open WebSocket. Derived from the
    # in-memory connection map at response time, not stored — `status` is the persisted
    # lifecycle (PENDING/ACTIVE/DISCONNECTED/REVOKED), `is_connected` is "right now".
    is_connected: bool = False

    model_config = {"from_attributes": True}


class DeviceStatusUpdate(BaseModel):
    """Client-reported metadata only; lifecycle status is server-controlled."""

    agent_version: Optional[str] = None
    os_info: Optional[Dict[str, Any]] = None

    model_config = {"extra": "forbid"}


class WorkspaceApprovalRequest(BaseModel):
    action: Literal["inspect", "approve", "revoke"]
    path: str = Field(..., min_length=1, max_length=4096)
    confirmed: bool = False
