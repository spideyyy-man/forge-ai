"""Durable execution records and append-only activity events."""
import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, JSON, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class ExecutionStatus(str, enum.Enum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    INTERRUPTED = "INTERRUPTED"


class AgentExecution(BaseModel):
    """One immutable run identity; a conversation may have many executions over time."""

    __tablename__ = "agent_executions"
    __table_args__ = (
        Index(
            "uq_agent_executions_one_running_per_conversation",
            "conversation_id",
            unique=True,
            sqlite_where=text("status = 'RUNNING'"),
            postgresql_where=text("status = 'RUNNING'"),
        ),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[ExecutionStatus] = mapped_column(
        Enum(ExecutionStatus, native_enum=False), default=ExecutionStatus.RUNNING, nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(String(4000), default="", nullable=False)
    last_event_sequence: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_device_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    lease_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    lease_attempt: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    protocol_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    assignment_message_id: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recovery_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_recovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_recovery_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)
    workflow_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    workflow_phase: Mapped[str | None] = mapped_column(String(80), nullable=True)
    workflow_instance_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    workflow_interrupted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resume_safety: Mapped[str | None] = mapped_column(String(80), nullable=True)
    last_checkpoint_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    in_flight_tool_call_id: Mapped[str | None] = mapped_column(String(200), nullable=True)


class AgentExecutionEvent(BaseModel):
    """Append-only, ordered event ledger. Sequence and message ID are unique per execution."""

    __tablename__ = "agent_execution_events"
    __table_args__ = (
        UniqueConstraint("execution_id", "sequence", name="uq_execution_event_sequence"),
        UniqueConstraint("execution_id", "message_id", name="uq_execution_event_message"),
    )

    execution_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_executions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    message_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
