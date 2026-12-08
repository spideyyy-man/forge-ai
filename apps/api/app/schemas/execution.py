"""Request/response contracts for durable execution assignment."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class ExecutionAssignmentRequest(BaseModel):
    device_id: UUID
    lease_seconds: int = Field(default=90, ge=30, le=300)


class ExecutionAssignmentResponse(BaseModel):
    execution_id: UUID
    device_id: UUID
    status: str
    protocol_version: int
    assignment_message_id: str
    lease_attempt: int
    lease_expires_at: datetime
    accepted_at: datetime | None = None
