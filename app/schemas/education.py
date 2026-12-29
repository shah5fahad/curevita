"""Pydantic v2 schemas for Internships, Certifications, Eligibility, and Applications."""

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

QualificationLevel = Literal["high_school", "diploma", "ug", "pg", "phd", "faculty"]


class EligibilityCheckRequest(BaseModel):
    qualification: QualificationLevel
    discipline: str = Field(default="", max_length=120)


class ProgramApplicationCreate(BaseModel):
    program_id: int
    batch_id: int | None = None
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    mobile: str = Field(default="", max_length=30)
    organization: str = Field(default="", max_length=200)
    qualification: QualificationLevel
    discipline: str = Field(default="", max_length=120)
    statement: str = Field(default="", max_length=3000)
    website: str = Field(default="", max_length=200)  # honeypot

    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value
