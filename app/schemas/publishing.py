"""Pydantic v2 schemas for Writing & Publishing enquiries (P42) and book registrations (P43)."""

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

BOOK_FORMATS = Literal["ebook", "paperback", "hardcover", "audiobook", "multiformat"]


class PublishingEnquiryCreate(BaseModel):
    # Section 1: Applicant Details
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    mobile: str = Field(default="", max_length=30)
    designation: str = Field(default="", max_length=150)
    organization: str = Field(default="", max_length=200)
    country: str = Field(default="India", max_length=100)

    # Section 2: Services Required
    selected_services: list[str] = Field(default_factory=list)
    preferred_package: str = Field(default="", max_length=120)

    # Section 3: Research & Manuscript Details
    working_title: str = Field(..., min_length=3, max_length=250)
    discipline: str = Field(default="", max_length=120)
    word_count: int | None = Field(default=None, ge=0, le=5000000)
    target_timeline: str = Field(default="", max_length=120)
    research_summary: str = Field(default="", max_length=5000)

    # Section 4: Additional Information
    formatting_style: str = Field(default="", max_length=100)
    target_audience: str = Field(default="", max_length=200)
    special_requirements: str = Field(default="", max_length=3000)

    # Section 6: Declaration & Honeypot
    declaration_accepted: bool = Field(default=False)
    website: str = Field(default="", max_length=200)

    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value


class BookAuthorEntry(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    organization: str = Field(..., min_length=2, max_length=200)
    orcid: str = Field(default="", max_length=50)
    email: EmailStr
    whatsapp: str = Field(..., min_length=7, max_length=30)
    mailing_address: str = Field(..., min_length=5, max_length=500)
    short_profile: str = Field(..., min_length=5, max_length=1000)
    is_corresponding: bool = False

    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value


class BookRegistrationCreate(BaseModel):
    working_title: str = Field(..., min_length=3, max_length=250)
    subtitle: str = Field(default="", max_length=250)
    genre_subject: str = Field(default="", max_length=120)
    format: BOOK_FORMATS = "paperback"
    estimated_pages: int | None = Field(default=None, ge=1, le=5000)
    language: str = Field(default="English", max_length=60)
    co_authors: str = Field(default="", max_length=2000)
    authors: list[BookAuthorEntry] = Field(default_factory=list, max_length=5)
    synopsis: str = Field(..., min_length=10, max_length=5000)
    package_slug: str = Field(default="", max_length=120)
    website: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def _validate_corresponding_author(self) -> "BookRegistrationCreate":
        if self.authors:
            corr_count = sum(1 for a in self.authors if a.is_corresponding)
            if corr_count != 1:
                raise ValueError("Please select exactly one corresponding author.")
        return self
