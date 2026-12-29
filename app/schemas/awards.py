"""Pydantic v2 schemas for Award nominations (P70–P73)."""

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

NomineeType = Literal["individual", "institution"]


class NominationCreate(BaseModel):
    category_id: int | None = None
    nominee_type: NomineeType = "individual"
    nominee_name: str = Field(..., min_length=2, max_length=180)
    nominee_email: EmailStr
    organization: str = Field(default="", max_length=200)
    statement: str = Field(..., min_length=10, max_length=5000)

    @field_validator("nominee_email", mode="before")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value
