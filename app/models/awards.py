"""Awards & Nominations models: awards, categories, nominations, and winners (P08, P65–P74)."""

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
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel, SoftDeleteBaseModel


class Award(SoftDeleteBaseModel):
    """Research, academic, institutional, professional, or honorary doctorate award."""

    __tablename__ = "awards"
    __table_args__ = (
        CheckConstraint(
            "award_type IN ('research', 'academic', 'institutional', "
            "'professional', 'honorary_doctorate')",
            name="valid_award_type",
        ),
        CheckConstraint(
            "status IN ('draft', 'open', 'closed')",
            name="valid_award_status",
        ),
    )

    slug: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    award_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    eligibility_html: Mapped[str] = mapped_column(Text, default="", nullable=False)
    guidelines_html: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # Informational fee only — no online payment gateway.
    fee_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    fee_currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    fee_note: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    nomination_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False, index=True)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    categories: Mapped[list["AwardCategory"]] = relationship(
        back_populates="award",
        cascade="all, delete-orphan",
        order_by="AwardCategory.sort_order, AwardCategory.id",
    )


class AwardCategory(BaseModel):
    """Category and subject track belonging to an Award (P67–P68)."""

    __tablename__ = "award_categories"

    award_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("awards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    subject_track: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    award: Mapped[Award] = relationship(back_populates="categories")


class Nomination(SoftDeleteBaseModel):
    """Individual or institutional award nomination with document uploads (P70–P73)."""

    __tablename__ = "nominations"
    __table_args__ = (
        CheckConstraint(
            "nominee_type IN ('individual', 'institution')",
            name="valid_nominee_type",
        ),
        CheckConstraint(
            "status IN ('submitted', 'under_review', 'approved', 'rejected', 'needs_changes')",
            name="valid_nomination_status",
        ),
    )

    reference_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    award_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("awards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("award_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    application_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("applications.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    nominee_type: Mapped[str] = mapped_column(String(20), default="individual", nullable=False)
    nominee_name: Mapped[str] = mapped_column(String(180), nullable=False)
    nominee_email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    organization: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    statement: Mapped[str] = mapped_column(Text, default="", nullable=False)
    attachment_ids_json: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="submitted", nullable=False, index=True)

    award: Mapped[Award] = relationship()
    category: Mapped[AwardCategory | None] = relationship()


class AwardWinner(BaseModel):
    """Published award winner entry (P74)."""

    __tablename__ = "award_winners"

    award_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("awards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("award_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    nomination_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("nominations.id", ondelete="SET NULL"),
        nullable=True,
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    winner_name: Mapped[str] = mapped_column(String(180), nullable=False)
    affiliation: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    citation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    photo_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    award: Mapped[Award] = relationship()
    category: Mapped[AwardCategory | None] = relationship()
