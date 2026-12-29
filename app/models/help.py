"""CurevitaHelp models: opportunities, institutions, plans & ad enquiries (P11, P77–P83)."""

from datetime import date
from decimal import Decimal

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


class Opportunity(SoftDeleteBaseModel):
    """Career, research, fellowship, internship, walk-in, or PhD admission listing (P77–P79)."""

    __tablename__ = "opportunities"
    __table_args__ = (
        CheckConstraint(
            "opportunity_type IN ('job', 'research', 'fellowship', 'internship', "
            "'walk_in', 'phd_admission')",
            name="valid_opportunity_type",
        ),
        CheckConstraint(
            "status IN ('draft', 'active', 'expired')",
            name="valid_opportunity_status",
        ),
    )

    opportunity_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    organization: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    location: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    closing_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    details_html: Mapped[str] = mapped_column(Text, default="", nullable=False)
    apply_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False, index=True)


class Institution(SoftDeleteBaseModel):
    """Institutional directory entry & user-submitted listing awaiting approval (P80–P82)."""

    __tablename__ = "institutions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="valid_institution_status",
        ),
    )

    slug: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(220), nullable=False)
    institution_type: Mapped[str] = mapped_column(
        String(60), default="university", nullable=False, index=True
    )
    state: Mapped[str] = mapped_column(String(100), default="", nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    website_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    contact_email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    logo_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    submitted_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)


class MembershipPlan(BaseModel):
    """Informational membership / promotional plan for CurevitaHelp (P83; manual payment only)."""

    __tablename__ = "membership_plans"

    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    tagline: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    price_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    duration_text: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    benefits_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class AdvertisementEnquiry(BaseModel):
    """Promotional / membership / advertisement enquiry (P83)."""

    __tablename__ = "advertisement_enquiries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('new', 'in_progress', 'quoted', 'resolved', 'closed')",
            name="valid_ad_enquiry_status",
        ),
    )

    reference_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    organization: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    plan_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("membership_plans.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="new", nullable=False, index=True)

    plan: Mapped[MembershipPlan | None] = relationship()
