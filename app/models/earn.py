"""Earn with Curevita (affiliate, referral, commission & payout) models (P13, P91–P97, ADM17)."""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Affiliate(SoftDeleteBaseModel):
    """Registered affiliate / ambassador profile for an Earn program track."""

    __tablename__ = "affiliates"
    __table_args__ = (
        UniqueConstraint("user_id", "program_type", name="uq_affiliates_user_program"),
        CheckConstraint(
            "program_type IN ('faculty', 'research_scholars', 'student_ambassador', "
            "'campus_mobilizer', 'content_creator')",
            name="valid_affiliate_program_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'suspended')",
            name="valid_affiliate_status",
        ),
    )

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    program_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    approved_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    referral_codes: Mapped[list["ReferralCode"]] = relationship(
        back_populates="affiliate", cascade="all, delete-orphan"
    )
    payout_requests: Mapped[list["PayoutRequest"]] = relationship(
        back_populates="affiliate", cascade="all, delete-orphan"
    )


class ReferralCode(BaseModel):
    """Unique referral code and commission rate assigned to an approved affiliate."""

    __tablename__ = "referral_codes"
    __table_args__ = (
        CheckConstraint(
            "commission_pct >= 0 AND commission_pct <= 100",
            name="valid_commission_pct",
        ),
    )

    affiliate_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("affiliates.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    commission_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("10.00"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    affiliate: Mapped[Affiliate] = relationship(back_populates="referral_codes")
    referrals: Mapped[list["Referral"]] = relationship(
        back_populates="referral_code", cascade="all, delete-orphan"
    )


class PayoutRequest(BaseModel):
    """Manual payout request submitted by an affiliate (ADM17; no payment gateway)."""

    __tablename__ = "payout_requests"
    __table_args__ = (
        CheckConstraint("amount > 0", name="valid_payout_amount"),
        CheckConstraint(
            "status IN ('pending', 'approved', 'paid', 'rejected')",
            name="valid_payout_status",
        ),
    )

    affiliate_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("affiliates.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    reference_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    processed_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    affiliate: Mapped[Affiliate] = relationship(back_populates="payout_requests")


class Referral(BaseModel):
    """Attributed referral record linked to a referral code and optional payment record."""

    __tablename__ = "referrals"

    referral_code_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("referral_codes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    referred_user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    entity_type: Mapped[str] = mapped_column(String(40), default="payment_record", nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    payment_record_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("payment_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    attributed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    referral_code: Mapped[ReferralCode] = relationship(back_populates="referrals")
    commission: Mapped["Commission | None"] = relationship(
        back_populates="referral", uselist=False, cascade="all, delete-orphan"
    )


class Commission(BaseModel):
    """Commission earned from a verified/paid referral."""

    __tablename__ = "commissions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('accrued', 'approved', 'paid', 'void')",
            name="valid_commission_status",
        ),
    )

    referral_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("referrals.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="accrued", nullable=False, index=True)
    payout_request_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("payout_requests.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    referral: Mapped[Referral] = relationship(back_populates="commission")
