"""Events & Conferences models: events, sessions, speakers, registrations, submissions, gallery."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel, SoftDeleteBaseModel


class Event(SoftDeleteBaseModel):
    """Conference, workshop, webinar, seminar, or FDP event (P07, P54–P64)."""

    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('conference', 'workshop', 'webinar', 'seminar', 'fdp')",
            name="valid_event_type",
        ),
        CheckConstraint(
            "scope IN ('national', 'international')",
            name="valid_event_scope",
        ),
        CheckConstraint(
            "mode IN ('onsite', 'online', 'hybrid')",
            name="valid_event_mode",
        ),
        CheckConstraint(
            "status IN ('draft', 'upcoming', 'ongoing', 'past', 'cancelled')",
            name="valid_event_status",
        ),
    )

    event_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(20), default="national", nullable=False)
    slug: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_html: Mapped[str] = mapped_column(Text, default="", nullable=False)
    venue: Mapped[str] = mapped_column(String(220), default="", nullable=False)
    mode: Mapped[str] = mapped_column(String(20), default="hybrid", nullable=False)
    start_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    registration_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    abstract_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Informational fee only — no online payment gateway.
    fee_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    fee_currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    fee_note: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    is_free: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    banner_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(20), default="upcoming", nullable=False, index=True)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    sessions: Mapped[list["EventSession"]] = relationship(
        back_populates="event",
        cascade="all, delete-orphan",
        order_by="EventSession.sort_order, EventSession.id",
    )
    speakers: Mapped[list["Speaker"]] = relationship(
        back_populates="event",
        cascade="all, delete-orphan",
        order_by="Speaker.sort_order, Speaker.id",
    )
    gallery_items: Mapped[list["GalleryItem"]] = relationship(
        back_populates="event",
        cascade="all, delete-orphan",
        order_by="GalleryItem.sort_order, GalleryItem.id",
    )


class EventSession(BaseModel):
    """Scheduled track/session within an Event."""

    __tablename__ = "event_sessions"

    event_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    session_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    session_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    track: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    speaker_name: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    event: Mapped[Event] = relationship(back_populates="sessions")


class Speaker(BaseModel):
    """Invited keynote or session speaker for an Event."""

    __tablename__ = "speakers"

    event_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    role_label: Mapped[str] = mapped_column(String(100), default="Speaker", nullable=False)
    affiliation: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    bio: Mapped[str] = mapped_column(Text, default="", nullable=False)
    photo_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    event: Mapped[Event] = relationship(back_populates="speakers")


class EventRegistration(SoftDeleteBaseModel):
    """Authenticated user's event registration linked to Application Framework (P58)."""

    __tablename__ = "event_registrations"
    __table_args__ = (
        UniqueConstraint("event_id", "user_id", name="uq_event_registration_user"),
        CheckConstraint(
            "attendance_status IN ('registered', 'attended', 'absent', 'cancelled')",
            name="valid_attendance_status",
        ),
    )

    reference_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    event_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    application_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("applications.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    ticket_type: Mapped[str] = mapped_column(String(60), default="delegate", nullable=False)
    participant_name: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    participant_email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    organization: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    attendance_status: Mapped[str] = mapped_column(
        String(20), default="registered", nullable=False, index=True
    )
    certificate_no: Mapped[str] = mapped_column(String(50), default="", nullable=False)

    event: Mapped[Event] = relationship()


class EventSubmission(SoftDeleteBaseModel):
    """Abstract (P59), event paper (P60), or speaker application (P61) submission."""

    __tablename__ = "event_submissions"
    __table_args__ = (
        CheckConstraint(
            "submission_type IN ('abstract', 'paper', 'speaker')",
            name="valid_event_submission_type",
        ),
        CheckConstraint(
            "presentation_type IN ('oral', 'poster', 'keynote', 'panel', '')",
            name="valid_presentation_type",
        ),
        CheckConstraint(
            "status IN ('submitted', 'under_review', 'accepted', 'rejected', 'revision_requested')",
            name="valid_event_submission_status",
        ),
    )

    reference_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    event_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    submission_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    presenting_author: Mapped[str] = mapped_column(String(150), nullable=False)
    co_authors_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    track: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    presentation_type: Mapped[str] = mapped_column(String(20), default="oral", nullable=False)
    abstract_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    keywords_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    file_ids_json: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="submitted", nullable=False, index=True)

    event: Mapped[Event] = relationship()


class GalleryItem(BaseModel):
    """Photo or external video link for Event Gallery (P64)."""

    __tablename__ = "gallery_items"
    __table_args__ = (
        CheckConstraint(
            "media_type IN ('image', 'video_link')",
            name="valid_gallery_media_type",
        ),
    )

    event_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("events.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    media_type: Mapped[str] = mapped_column(String(20), default="image", nullable=False)
    file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    external_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    caption: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    event: Mapped[Event | None] = relationship(back_populates="gallery_items")
