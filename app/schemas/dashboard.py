"""Pydantic v2 schemas for User Dashboard profile management (A07)."""

import re

from pydantic import BaseModel, Field, field_validator

_ORCID_RE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    mobile: str = Field(default="", max_length=30)
    country: str = Field(default="", max_length=100)
    organization: str = Field(default="", max_length=200)
    designation: str = Field(default="", max_length=150)
    department: str = Field(default="", max_length=150)
    orcid: str = Field(default="", max_length=50)
    qualification: str = Field(default="", max_length=150)
    bio: str = Field(default="", max_length=2000)

    @field_validator("orcid", mode="before")
    @classmethod
    def _validate_orcid(cls, value: str) -> str:
        if not isinstance(value, str):
            return ""
        cleaned = value.strip()
        if not cleaned:
            return ""
        # Accept full https://orcid.org/... URI by stripping prefix cleanly.
        for prefix in ("https://orcid.org/", "http://orcid.org/"):
            if cleaned.lower().startswith(prefix):
                cleaned = cleaned[len(prefix) :].strip()
        cleaned = cleaned.upper()
        if not _ORCID_RE.match(cleaned):
            raise ValueError("ORCID must match format 0000-0000-0000-0000 (last char may be X).")
        return cleaned
