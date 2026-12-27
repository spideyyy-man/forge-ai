"""A user's imported skill text. The server's disk may be wiped on restart, so this is the lasting copy."""

import uuid
from typing import Optional

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class ImportedSkill(BaseModel):
    __tablename__ = "imported_skills"
    __table_args__ = (UniqueConstraint("user_id", "skill_id", name="uq_imported_skills_user_skill"),)

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    skill_id: Mapped[str] = mapped_column(String(80))
    # Copied from SKILL.md so that listing a big library never reads the text.
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    version: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    license: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sha256: Mapped[str] = mapped_column(String(64))
    # Relative path -> text, always including SKILL.md.
    files: Mapped[dict] = mapped_column(JSON)
