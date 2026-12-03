"""Versioned adapter contract and registered-agent API schemas."""
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AgentCapabilities(BaseModel):
    """Capabilities are declarations only; Forge must still enforce policy at execution."""
    tools: list[str] = Field(default_factory=list, max_length=100)
    supports_streaming: bool = False
    supports_cancellation: bool = False
    supports_resume: bool = False
    workspace_access: Literal["none", "read", "read_write"] = "none"
    execution_modes: list[Literal["local_process", "container", "remote"]] = Field(default_factory=list, max_length=3)

    @field_validator("tools")
    @classmethod
    def validate_tools(cls, values: list[str]) -> list[str]:
        cleaned = []
        for value in values:
            item = value.strip()
            if not item or len(item) > 80 or any(ord(ch) < 32 for ch in item):
                raise ValueError("Tool names must be non-empty printable strings up to 80 characters")
            if item not in cleaned:
                cleaned.append(item)
        return cleaned


class AgentRuntimeInfo(BaseModel):
    platform: str | None = Field(default=None, max_length=40)
    runtime_version: str | None = Field(default=None, max_length=40)
    label: str | None = Field(default=None, max_length=120)


class RegisteredAgentCreate(BaseModel):
    agent_key: str = Field(min_length=2, max_length=80, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:-]*$")
    display_name: str = Field(min_length=1, max_length=120)
    adapter_type: Literal["forge_native", "claude_code", "codex", "cline", "opencode", "custom"]
    adapter_version: str = Field(min_length=1, max_length=40)
    capabilities: AgentCapabilities = Field(default_factory=AgentCapabilities)
    runtime_info: AgentRuntimeInfo = Field(default_factory=AgentRuntimeInfo)

    @field_validator("display_name", "adapter_version", mode="before")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Value must contain non-whitespace characters")
        return cleaned


class RegisteredAgentHeartbeat(BaseModel):
    status: Literal["AVAILABLE", "BUSY", "UNAVAILABLE"] = "AVAILABLE"
    capabilities: AgentCapabilities | None = None
    runtime_info: AgentRuntimeInfo | None = None


class RegisteredAgentResponse(BaseModel):
    id: UUID
    user_id: UUID
    agent_key: str
    display_name: str
    adapter_type: str
    adapter_version: str
    status: str
    capabilities: dict[str, Any]
    runtime_info: dict[str, Any]
    last_seen_at: datetime | None
    disabled_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
