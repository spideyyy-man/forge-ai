"""Durable per-device WebSocket transport inbox and outbox records."""
import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class TransportDirection(str, enum.Enum):
    INBOUND = "INBOUND"
    OUTBOUND = "OUTBOUND"


class TransportStatus(str, enum.Enum):
    PROCESSING = "PROCESSING"
    PENDING = "PENDING"
    ACKED = "ACKED"
    UNCERTAIN = "UNCERTAIN"


class DeviceTransportMessage(BaseModel):
    """Transport receipt. Outbound payloads are encrypted; inbound payloads are never retained."""

    __tablename__ = "device_transport_messages"
    __table_args__ = (
        UniqueConstraint("device_id", "direction", "message_id", name="uq_device_transport_message"),
        Index("ix_device_transport_pending", "device_id", "direction", "status"),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    direction: Mapped[TransportDirection] = mapped_column(
        Enum(TransportDirection, native_enum=False), nullable=False
    )
    message_id: Mapped[str] = mapped_column(String(64), nullable=False)
    message_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    encrypted_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[TransportStatus] = mapped_column(
        Enum(TransportStatus, native_enum=False), nullable=False
    )
    replay_safe: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
