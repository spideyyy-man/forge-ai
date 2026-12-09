"""Shared persistent login-failure buckets for multi-worker brute-force protection."""

from sqlalchemy import BigInteger, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LoginAttemptBucket(Base):
    """A hashed account/IP bucket shared by every API worker."""

    __tablename__ = "login_attempt_buckets"
    __table_args__ = (Index("ix_login_attempt_buckets_window_started_at", "window_started_at"),)

    bucket_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    failed_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    window_started_at: Mapped[int] = mapped_column(BigInteger, nullable=False)
    locked_until: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
