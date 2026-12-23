"""Project schemas."""
from pydantic import BaseModel, Field, field_validator
from uuid import UUID
from datetime import datetime
from typing import Optional, Dict, Any, List

from app.models.project import PrivacyMode


class ProjectCreate(BaseModel):
    workspace_id: UUID
    name: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=10_000)
    root_path: str = Field(..., min_length=1, max_length=4096)
    privacy_mode: PrivacyMode = PrivacyMode.CLOUD_ASSISTED
    settings: Optional[Dict[str, Any]] = None

    @field_validator("privacy_mode", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.upper() if isinstance(v, str) else v


class ProjectResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    user_id: UUID
    name: str
    description: Optional[str] = None
    root_path: str
    detected_languages: Optional[List[str]] = None
    detected_frameworks: Optional[List[str]] = None
    privacy_mode: str
    status: str
    last_indexed_at: Optional[datetime] = None
    settings: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=10_000)
    privacy_mode: Optional[PrivacyMode] = None
    settings: Optional[Dict[str, Any]] = None

    @field_validator("privacy_mode", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.upper() if isinstance(v, str) else v
