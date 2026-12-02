"""Skill runtime API schemas."""
from pydantic import BaseModel, Field, field_validator


class SkillSettingsUpdate(BaseModel):
    enabled_skill_ids: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("enabled_skill_ids")
    @classmethod
    def unique_ids(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("Duplicate skill IDs are not allowed")
        return value
