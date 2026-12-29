"""Manual payment record model (ADM22 — no online payment gateway)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class PaymentRecord(BaseModel):
    """Offline fee record manually marked pending/paid/waived by admins with reference note.

    No hard deletes are permitted on `payment_records` (7-year retention).
    """

    __tablename__ = "payment_records"
    __table_args__ = (
        CheckConstraint(
            "payable_type IN ('application', 'event_registration', 'nomination', "
            "'enrollment', 'book_registration', 'membership')",
            name="valid_payable_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'paid', 'waived')",
            name="valid_payment_status",
        ),
    )

    reference_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    payable_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    payable_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    payment_method_note: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    reference_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    verified_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    receipt_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    referral_code: Mapped[str] = mapped_column(String(60), default="", nullable=False)
