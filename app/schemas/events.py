"""Pydantic v2 schemas for Events registrations (P58) and submissions (P59–P61)."""

from typing import Literal

from pydantic import BaseModel, Field

SUBMISSION_TYPE = Literal["abstract", "paper", "speaker"]
PRESENTATION_TYPE = Literal["oral", "poster", "keynote", "panel", ""]
ATTENDANCE_STATUS = Literal["registered", "attended", "absent", "cancelled"]


class EventRegisterRequest(BaseModel):
    ticket_type: str = Field(default="delegate", max_length=60)
    participant_name: str = Field(default="", max_length=150)
    organization: str = Field(default="", max_length=200)
    referral_code: str = Field(default="", max_length=60)


class EventSubmissionCreate(BaseModel):
    submission_type: SUBMISSION_TYPE
    title: str = Field(..., min_length=3, max_length=250)
    presenting_author: str = Field(..., min_length=2, max_length=150)
    co_authors: str = Field(default="", max_length=1000)
    track: str = Field(default="", max_length=120)
    presentation_type: PRESENTATION_TYPE = "oral"
    abstract_text: str = Field(default="", max_length=5000)
    keywords: str = Field(default="", max_length=500)
