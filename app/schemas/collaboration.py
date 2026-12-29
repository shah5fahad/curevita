"""Pydantic v2 schemas for Collaboration & MoU enquiries (P90)."""

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

CollaborationType = Literal[
    "academic", "hospital", "laboratory", "industry", "diagnostic_center", "mou"
]


class CollaborationEnquiryCreate(BaseModel):
    collaboration_type: CollaborationType
    institution_name: str = Field(..., min_length=2, max_length=200)
    contact_name: str = Field(..., min_length=2, max_length=150)
    designation: str = Field(default="", max_length=150)
    email: EmailStr
    mobile: str = Field(default="", max_length=30)
    city_state: str = Field(default="", max_length=150)
    tier: str = Field(default="", max_length=40)
    proposal_text: str = Field(..., min_length=10, max_length=5000)
    website: str = Field(default="", max_length=200)  # honeypot

    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value
