"""Education models: programs, batches, program applications, and certificates (P04, P25–P31)."""

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel, SoftDeleteBaseModel


class Program(SoftDeleteBaseModel):
    """Internship, training, certification, FDP, or assessment program."""

    __tablename__ = "programs"
    __table_args__ = (
        CheckConstraint(
            "program_type IN ('internship', 'training', 'certification', 'fdp', 'assessment')",
            name="valid_program_type",
        ),
        CheckConstraint(
            "status IN ('draft', 'open', 'closed')",
            name="valid_program_status",
        ),
    )

    program_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(150), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_html: Mapped[str] = mapped_column(Text, default="", nullable=False)
    eligibility_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    eligibility_rules_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    duration_text: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    fee_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    fee_currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    fee_note: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    instructions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False, index=True)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    batches: Mapped[list["Batch"]] = relationship(
        back_populates="program",
        cascade="all, delete-orphan",
        order_by="Batch.start_date",
    )


class Batch(BaseModel):
    """Cohort / schedule batch belonging to a Program."""

    __tablename__ = "batches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('upcoming', 'active', 'completed')",
            name="valid_batch_status",
        ),
    )

    program_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("programs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    capacity: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="upcoming", nullable=False)

    program: Mapped[Program] = relationship(back_populates="batches")


class ProgramApplication(SoftDeleteBaseModel):
    """Internship/program application (P30; integrates with Application Framework in Phase 4)."""

    __tablename__ = "program_applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('submitted', 'under_review', 'approved', 'rejected', 'completed')",
            name="valid_program_app_status",
        ),
    )

    reference_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    program_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("programs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("batches.id", ondelete="SET NULL"),
        nullable=True,
    )
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    application_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("applications.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    mobile: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    organization: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    qualification: Mapped[str] = mapped_column(String(40), nullable=False)
    discipline: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    statement: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cv_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_eligible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="submitted", nullable=False, index=True)

    program: Mapped[Program] = relationship()
    batch: Mapped[Batch | None] = relationship()


class Certificate(BaseModel):
    """Issued verifiable certificate (public verification P31)."""

    __tablename__ = "certificates"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('program', 'enrollment', 'event')",
            name="valid_certificate_source_type",
        ),
        CheckConstraint(
            "status IN ('valid', 'revoked')",
            name="valid_certificate_status",
        ),
    )

    certificate_no: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    holder_name: Mapped[str] = mapped_column(String(150), nullable=False)
    source_type: Mapped[str] = mapped_column(String(30), default="program", nullable=False)
    source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    program_title: Mapped[str] = mapped_column(String(200), nullable=False)
    issued_on: Mapped[date] = mapped_column(Date, nullable=False)
    pdf_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(20), default="valid", nullable=False, index=True)
    revoked_reason: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    revoked_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    issued_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
