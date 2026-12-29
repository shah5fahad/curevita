"""Pydantic v2 schemas for R&D and Laboratory enquiries (P24)."""

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator


class LabEnquiryCreate(BaseModel):
    service_id: int | None = None
    full_name: str = Field(..., min_length=2, max_length=150)
    organization: str = Field(default="", max_length=200)
    email: EmailStr
    mobile: str = Field(default="", max_length=30)
    request_type: Literal["enquiry", "quotation"] = "enquiry"
    sample_type: str = Field(default="", max_length=120)
    sample_count: int | None = Field(default=None, ge=1, le=100000)
    description: str = Field(..., min_length=10, max_length=5000)
    file_ids: list[int] = Field(default_factory=list)
    website: str = Field(default="", max_length=200)  # honeypot

    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value
