"""Manual payment record service (ADM22 — no online payment gateway, no hard deletes)."""

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.base import utcnow
from app.models.identity import User
from app.models.payments import PaymentRecord
from app.services.audit_service import AuditService

VALID_PAYMENT_STATUSES = ("pending", "paid", "waived")
VALID_PAYABLE_TYPES = (
    "application",
    "event_registration",
    "nomination",
    "enrollment",
    "book_registration",
    "membership",
)


class PaymentService:
    """Manages offline fee records marked pending/paid/waived by admins with reference notes."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    def _next_reference_no(self) -> str:
        year = utcnow().year
        prefix = f"CRN-PAY-{year}-"
        cnt = int(
            self.db.scalar(
                select(func.count(PaymentRecord.id)).where(
                    PaymentRecord.reference_no.like(f"{prefix}%")
                )
            )
            or 0
        )
        return f"{prefix}{cnt + 1:05d}"

    def create_record(
        self,
        *,
        user_id: int | None,
        payable_type: str,
        payable_id: int,
        amount: Decimal,
        currency: str = "INR",
        status: str = "pending",
        payment_method_note: str = "",
        reference_note: str = "",
        referral_code: str = "",
        actor: User | None = None,
        commit: bool = True,
    ) -> PaymentRecord:
        if payable_type not in VALID_PAYABLE_TYPES:
            raise BadRequestError("Invalid payable type.")
        if status not in VALID_PAYMENT_STATUSES:
            raise BadRequestError("Invalid payment status.")
        if amount <= 0:
            raise BadRequestError("Payment amount must be greater than zero.")
        clean_ref_note = reference_note.strip()
        if status in ("paid", "waived") and not clean_ref_note:
            raise BadRequestError(
                "A reference note is required when recording a payment as paid or waived."
            )

        rec = PaymentRecord(
            reference_no=self._next_reference_no(),
            user_id=user_id,
            payable_type=payable_type,
            payable_id=payable_id,
            amount=amount,
            currency=currency.strip().upper()[:10] or "INR",
            status=status,
            payment_method_note=payment_method_note.strip()[:120],
            reference_note=clean_ref_note,
            verified_by=actor.id if (actor and status in ("paid", "waived")) else None,
            verified_at=utcnow() if status in ("paid", "waived") else None,
            referral_code=referral_code.strip()[:60],
        )
        self.db.add(rec)
        self.db.flush()
        self.audit.record(
            action="payment.create",
            actor=actor,
            entity_type="payment_record",
            entity_id=rec.id,
            change_summary={
                "reference_no": rec.reference_no,
                "payable_type": payable_type,
                "payable_id": payable_id,
                "amount": str(amount),
                "status": status,
            },
            commit=False,
        )
        if status == "paid" and rec.referral_code:
            from app.services.earn_service import EarnService

            EarnService(self.db).accrue_commission_for_payment(rec, actor=actor, commit=False)
        if commit:
            self.db.commit()
            self.db.refresh(rec)
        return rec

    def update_status(
        self,
        payment_id: int,
        *,
        status: str,
        actor: User,
        payment_method_note: str = "",
        reference_note: str = "",
    ) -> PaymentRecord:
        if status not in VALID_PAYMENT_STATUSES:
            raise BadRequestError("Invalid payment status.")
        rec = self.db.scalar(select(PaymentRecord).where(PaymentRecord.id == payment_id))
        if rec is None:
            raise NotFoundError("Payment record not found.")

        clean_note = reference_note.strip()
        if status in ("paid", "waived") and not clean_note:
            raise BadRequestError(
                "A reference note (e.g. UTR / receipt / waiver reason) is mandatory "
                "when marking a payment as paid or waived."
            )

        prev = rec.status
        rec.status = status
        if payment_method_note.strip():
            rec.payment_method_note = payment_method_note.strip()[:120]
        rec.reference_note = clean_note
        if status in ("paid", "waived"):
            rec.verified_by = actor.id
            rec.verified_at = utcnow()
        else:
            rec.verified_by = None
            rec.verified_at = None

        self.audit.record(
            action="payment.status_update",
            actor=actor,
            entity_type="payment_record",
            entity_id=rec.id,
            change_summary={
                "from": prev,
                "to": status,
                "reference_note": clean_note[:200],
            },
            commit=False,
        )
        if status == "paid" and rec.referral_code:
            from app.services.earn_service import EarnService

            EarnService(self.db).accrue_commission_for_payment(rec, actor=actor, commit=False)
        self.db.commit()
        self.db.refresh(rec)
        return rec

    def list_records(self, *, status: str | None = None) -> list[PaymentRecord]:
        stmt = select(PaymentRecord)
        if status and status in VALID_PAYMENT_STATUSES:
            stmt = stmt.where(PaymentRecord.status == status)
        stmt = stmt.order_by(PaymentRecord.created_at.desc(), PaymentRecord.id.desc())
        return list(self.db.scalars(stmt).all())

    def list_user_payments(self, user_id: int) -> list[dict[str, Any]]:
        stmt = (
            select(PaymentRecord)
            .where(PaymentRecord.user_id == user_id)
            .order_by(PaymentRecord.created_at.desc(), PaymentRecord.id.desc())
        )
        return [self.serialize(r) for r in self.db.scalars(stmt).all()]

    def serialize(self, row: PaymentRecord) -> dict[str, Any]:
        return {
            "id": row.id,
            "reference_no": row.reference_no,
            "payable_type": row.payable_type,
            "payable_id": row.payable_id,
            "amount": float(row.amount),
            "currency": row.currency,
            "status": row.status,
            "payment_method_note": row.payment_method_note,
            "reference_note": row.reference_note,
            "verified_at": row.verified_at.isoformat() if row.verified_at else None,
            "created_at": row.created_at.isoformat(),
        }
