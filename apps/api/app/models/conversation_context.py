"""Durable semantic memory for long conversations.

Raw messages remain immutable in the messages table; this row is only a compact,
versioned summary used to reconstruct useful context for future agent runs.
"""
from typing import Any, Dict, Optional
import uuid

from sqlalchemy import ForeignKey, Integer, JSON, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class ConversationContext(BaseModel):
    __tablename__ = "conversation_contexts"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    summary: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    covered_through_message_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    covered_message_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
