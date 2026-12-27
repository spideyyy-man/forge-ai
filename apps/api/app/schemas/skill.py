"""Skill runtime API schemas."""
from pydantic import BaseModel, Field, field_validator


class SkillPackage(BaseModel):
    skill_id: str = Field(max_length=200)
    files: dict[str, str] = Field(max_length=500)


class SkillLibraryUpload(BaseModel):
    skills: list[SkillPackage] = Field(min_length=1, max_length=50)


class SkillSettingsUpdate(BaseModel):
    enabled_skill_ids: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("enabled_skill_ids")
    @classmethod
    def unique_ids(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("Duplicate skill IDs are not allowed")
        return value
