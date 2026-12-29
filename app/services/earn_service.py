"""Business logic for Earn with Curevita (P13, P91–P97, ADM17)."""

import secrets
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.base import utcnow
from app.models.earn import Affiliate, Commission, PayoutRequest, Referral, ReferralCode
from app.models.identity import User
from app.models.payments import PaymentRecord
from app.services.audit_service import AuditService

EARN_PROGRAMS: list[dict[str, Any]] = [
    {
        "key": "faculty",
        "slug": "faculty",
        "page_id": "P92",
        "title": "Faculty & Guest Editor Opportunities",
        "icon": "bi-mortarboard",
        "default_commission_pct": Decimal("10.00"),
        "summary": (
            "Refer academic cohorts, workshops, and publishing scholars while collaborating "
            "with Curevita Research programs."
        ),
        "highlights": [
            "Dedicated referral link and academic partner tracking code",
            "Commission accrued on manually verified paid registrations",
            "Optional recognition as a contributing academic advisor",
        ],
        "eligibility": "Faculty members, professors, department heads, and senior researchers.",
    },
    {
        "key": "research_scholars",
        "slug": "research-scholars",
        "page_id": "P93",
        "title": "Research Scholars & Scientific Editing",
        "icon": "bi-journal-check",
        "default_commission_pct": Decimal("10.00"),
        "summary": (
            "Connect fellow PhD/postdoc scholars with training, workshops, and publishing "
            "support services."
        ),
        "highlights": [
            "Transparent accrual ledger in your Affiliate Dashboard",
            "Flexible referral attribution via ?ref=CODE links",
            "Manual payout settlement with audit-logged reference notes",
        ],
        "eligibility": "PhD scholars, postdocs, and experienced scientific editors.",
    },
    {
        "key": "student_ambassador",
        "slug": "student-ambassador",
        "page_id": "P94",
        "title": "Student Ambassador Program",
        "icon": "bi-people",
        "default_commission_pct": Decimal("8.00"),
        "summary": (
            "Represent Curevita Research on campus, promote internships and webinars, and "
            "earn rewards for verified referrals."
        ),
        "highlights": [
            "Official campus ambassador certificate after active participation",
            "Track every attributed registration from your dashboard",
            "Early access to student-focused events and mentorship",
        ],
        "eligibility": "Undergraduate, postgraduate, and doctoral students in life sciences.",
    },
    {
        "key": "campus_mobilizer",
        "slug": "campus-mobilizer",
        "page_id": "P95",
        "title": "Conference Campus Mobilizer",
        "icon": "bi-megaphone",
        "default_commission_pct": Decimal("12.00"),
        "summary": (
            "Lead delegate mobilization for national and international conferences, FDPs, "
            "and hands-on workshops."
        ),
        "highlights": [
            "Higher commission tier for verified conference group mobilization",
            "Real-time referral count and earnings overview",
            "Direct coordination with the Curevita Events Desk",
        ],
        "eligibility": "Event coordinators, student society leads, and institutional reps.",
    },
    {
        "key": "content_creator",
        "slug": "content-creator",
        "page_id": "P96",
        "title": "Research Content Creator",
        "icon": "bi-camera-video",
        "default_commission_pct": Decimal("10.00"),
        "summary": (
            "Share educational science content, webinars, and verified opportunities with "
            "your digital research community."
        ),
        "highlights": [
            "Shareable trackable referral code for social and newsletter audiences",
            "Commission calculated automatically when admin marks payment paid",
            "Quarterly payout requests settled manually offline",
        ],
        "eligibility": "Science communicators, academic bloggers, and newsletter curators.",
    },
]

PROGRAM_MAP: dict[str, dict[str, Any]] = {p["key"]: p for p in EARN_PROGRAMS}
PROGRAM_BY_SLUG: dict[str, dict[str, Any]] = {p["slug"]: p for p in EARN_PROGRAMS}
VALID_PROGRAM_TYPES: tuple[str, ...] = tuple(p["key"] for p in EARN_PROGRAMS)
VALID_AFFILIATE_STATUSES: tuple[str, ...] = ("pending", "approved", "suspended")
VALID_COMMISSION_STATUSES: tuple[str, ...] = ("accrued", "approved", "paid", "void")
VALID_PAYOUT_STATUSES: tuple[str, ...] = ("pending", "approved", "paid", "rejected")


def _parse_decimal(raw: str | Decimal | float, *, field: str = "Amount") -> Decimal:
    try:
        val = Decimal(str(raw).strip())
    except InvalidOperation as exc:
        raise BadRequestError(f"{field} must be a valid number.") from exc
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _generate_code(program_type: str) -> str:
    prefix_map = {
        "faculty": "FAC",
        "research_scholars": "SCH",
        "student_ambassador": "STU",
        "campus_mobilizer": "MOB",
        "content_creator": "CNT",
    }
    prefix = prefix_map.get(program_type, "AFF")
    token = secrets.token_hex(3).upper()
    return f"CVR-{prefix}-{token}"


class EarnService:
    """Manages affiliate onboarding, referral codes, attribution, commissions & manual payouts."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    def _next_unique_code(self, program_type: str) -> str:
        for _ in range(20):
            candidate = _generate_code(program_type)
            if (
                self.db.scalar(select(ReferralCode.id).where(ReferralCode.code == candidate))
                is None
            ):
                return candidate
        raise ConflictError("Could not generate a unique referral code. Please retry.")

    # --- Affiliate Onboarding ---
    def apply_affiliate(
        self,
        user: User,
        *,
        program_type: str,
        notes: str = "",
    ) -> Affiliate:
        if program_type not in VALID_PROGRAM_TYPES:
            raise BadRequestError("Invalid Earn program track.")
        existing = self.db.scalar(
            select(Affiliate).where(
                Affiliate.user_id == user.id,
                Affiliate.program_type == program_type,
                Affiliate.deleted_at.is_(None),
            )
        )
        if existing is not None:
            raise ConflictError(
                f"You already have a registration for '{PROGRAM_MAP[program_type]['title']}'."
            )
        row = Affiliate(
            user_id=user.id,
            program_type=program_type,
            status="pending",
            notes=(notes or "").strip(),
        )
        self.db.add(row)
        self.db.flush()
        self.audit.record(
            action="earn.affiliate.apply",
            actor=user,
            entity_type="affiliate",
            entity_id=row.id,
            change_summary={"program_type": program_type},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def approve_or_update_affiliate(
        self,
        actor: User,
        *,
        affiliate_id: int,
        status: str,
        commission_pct: str | Decimal | float | None = None,
    ) -> Affiliate:
        if status not in VALID_AFFILIATE_STATUSES:
            raise BadRequestError("Invalid affiliate status.")
        aff = self.db.scalar(
            select(Affiliate)
            .options(selectinload(Affiliate.referral_codes))
            .where(Affiliate.id == affiliate_id, Affiliate.deleted_at.is_(None))
        )
        if aff is None:
            raise NotFoundError("Affiliate record not found.")

        prev_status = aff.status
        aff.status = status
        if status == "approved":
            aff.approved_by = actor.id
            rate = (
                _parse_decimal(commission_pct, field="Commission %")
                if commission_pct is not None and str(commission_pct).strip() != ""
                else PROGRAM_MAP[aff.program_type]["default_commission_pct"]
            )
            if rate < 0 or rate > 100:
                raise BadRequestError("Commission percentage must be between 0 and 100.")
            if not aff.referral_codes:
                code = ReferralCode(
                    affiliate_id=aff.id,
                    code=self._next_unique_code(aff.program_type),
                    commission_pct=rate,
                    is_active=True,
                )
                self.db.add(code)
            else:
                aff.referral_codes[0].commission_pct = rate
                aff.referral_codes[0].is_active = True

        self.audit.record(
            action="admin.affiliate.status",
            actor=actor,
            entity_type="affiliate",
            entity_id=aff.id,
            change_summary={"from": prev_status, "to": status},
            commit=False,
        )
        self.db.commit()
        return self.db.scalar(
            select(Affiliate)
            .options(selectinload(Affiliate.referral_codes))
            .where(Affiliate.id == aff.id)
        )  # type: ignore[return-value]

    def update_referral_code(
        self,
        actor: User,
        *,
        code_id: int,
        commission_pct: str | Decimal | float,
        is_active: bool,
    ) -> ReferralCode:
        rc = self.db.scalar(select(ReferralCode).where(ReferralCode.id == code_id))
        if rc is None:
            raise NotFoundError("Referral code not found.")
        rate = _parse_decimal(commission_pct, field="Commission %")
        if rate < 0 or rate > 100:
            raise BadRequestError("Commission percentage must be between 0 and 100.")
        rc.commission_pct = rate
        rc.is_active = is_active
        self.audit.record(
            action="admin.referral_code.update",
            actor=actor,
            entity_type="referral_code",
            entity_id=rc.id,
            change_summary={
                "code": rc.code,
                "commission_pct": str(rate),
                "is_active": is_active,
            },
            commit=False,
        )
        self.db.commit()
        self.db.refresh(rc)
        return rc

    # --- Referral Attribution & Commission Calculation ---
    def attribute_referral(
        self,
        *,
        code: str,
        referred_user_id: int | None,
        entity_type: str,
        entity_id: int,
        payment_record_id: int | None = None,
        commit: bool = True,
    ) -> Referral | None:
        cleaned = (code or "").strip().upper()
        if not cleaned:
            return None
        rc = self.db.scalar(
            select(ReferralCode)
            .options(selectinload(ReferralCode.affiliate))
            .where(ReferralCode.code == cleaned, ReferralCode.is_active.is_(True))
        )
        if rc is None or rc.affiliate is None or rc.affiliate.status != "approved":
            return None
        # Prevent self-referral
        if referred_user_id is not None and rc.affiliate.user_id == referred_user_id:
            return None
        ref = Referral(
            referral_code_id=rc.id,
            referred_user_id=referred_user_id,
            entity_type=entity_type[:40],
            entity_id=entity_id,
            payment_record_id=payment_record_id,
            attributed_at=utcnow(),
        )
        self.db.add(ref)
        self.db.flush()
        if commit:
            self.db.commit()
            self.db.refresh(ref)
        return ref

    def accrue_commission_for_payment(
        self,
        payment: PaymentRecord,
        *,
        actor: User | None = None,
        commit: bool = False,
    ) -> Commission | None:
        """Create referral + accrued commission when a referred payment record is marked paid."""
        if payment.status != "paid" or not (payment.referral_code or "").strip():
            return None

        # Avoid duplicate commission for the same payment record
        existing_ref = self.db.scalar(
            select(Referral)
            .options(selectinload(Referral.commission))
            .where(Referral.payment_record_id == payment.id)
        )
        if existing_ref is not None and existing_ref.commission is not None:
            return existing_ref.commission

        ref = existing_ref
        if ref is None:
            ref = self.attribute_referral(
                code=payment.referral_code,
                referred_user_id=payment.user_id,
                entity_type="payment_record",
                entity_id=payment.id,
                payment_record_id=payment.id,
                commit=False,
            )
        if ref is None:
            return None

        rc = self.db.scalar(select(ReferralCode).where(ReferralCode.id == ref.referral_code_id))
        if rc is None or not rc.is_active:
            return None

        amount = Decimal(str(payment.amount)) * Decimal(str(rc.commission_pct)) / Decimal("100")
        amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if amount <= 0:
            return None

        comm = Commission(
            referral_id=ref.id,
            amount=amount,
            currency=payment.currency or "INR",
            status="accrued",
        )
        self.db.add(comm)
        self.db.flush()
        self.audit.record(
            action="earn.commission.accrue",
            actor=actor,
            entity_type="commission",
            entity_id=comm.id,
            change_summary={
                "payment_ref": payment.reference_no,
                "referral_code": rc.code,
                "amount": str(amount),
            },
            commit=False,
        )
        if commit:
            self.db.commit()
            self.db.refresh(comm)
        return comm

    def update_commission_status(self, actor: User, commission_id: int, status: str) -> Commission:
        if status not in VALID_COMMISSION_STATUSES:
            raise BadRequestError("Invalid commission status.")
        comm = self.db.scalar(select(Commission).where(Commission.id == commission_id))
        if comm is None:
            raise NotFoundError("Commission record not found.")
        prev = comm.status
        comm.status = status
        self.audit.record(
            action="admin.commission.status",
            actor=actor,
            entity_type="commission",
            entity_id=comm.id,
            change_summary={"from": prev, "to": status},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(comm)
        return comm

    # --- Payout Requests ---
    def _affiliate_balance(self, affiliate_id: int) -> dict[str, Decimal]:
        comm_rows = list(
            self.db.scalars(
                select(Commission)
                .join(Referral, Referral.id == Commission.referral_id)
                .join(ReferralCode, ReferralCode.id == Referral.referral_code_id)
                .where(ReferralCode.affiliate_id == affiliate_id)
            ).all()
        )
        total_accrued = sum((c.amount for c in comm_rows if c.status == "accrued"), Decimal("0.00"))
        total_approved = sum(
            (c.amount for c in comm_rows if c.status == "approved"), Decimal("0.00")
        )
        total_paid = sum((c.amount for c in comm_rows if c.status == "paid"), Decimal("0.00"))

        reserved = sum(
            (
                pr.amount
                for pr in self.db.scalars(
                    select(PayoutRequest).where(
                        PayoutRequest.affiliate_id == affiliate_id,
                        PayoutRequest.status.in_(("pending", "approved")),
                    )
                ).all()
            ),
            Decimal("0.00"),
        )
        available = max(Decimal("0.00"), total_accrued + total_approved - reserved)
        return {
            "total_accrued": total_accrued.quantize(Decimal("0.01")),
            "total_approved": total_approved.quantize(Decimal("0.01")),
            "total_paid": total_paid.quantize(Decimal("0.01")),
            "reserved": reserved.quantize(Decimal("0.01")),
            "available": available.quantize(Decimal("0.01")),
        }

    def request_payout(
        self,
        user: User,
        *,
        affiliate_id: int,
        amount: str | Decimal | float,
    ) -> PayoutRequest:
        aff = self.db.scalar(
            select(Affiliate).where(Affiliate.id == affiliate_id, Affiliate.deleted_at.is_(None))
        )
        if aff is None:
            raise NotFoundError("Affiliate profile not found.")
        if aff.user_id != user.id:
            raise ForbiddenError("You can only request payouts for your own affiliate profile.")
        if aff.status != "approved":
            raise BadRequestError("Only approved affiliates can request payouts.")
        parsed_amount = _parse_decimal(amount, field="Payout amount")
        if parsed_amount <= 0:
            raise BadRequestError("Payout amount must be greater than zero.")
        bal = self._affiliate_balance(aff.id)
        if parsed_amount > bal["available"]:
            raise BadRequestError(
                f"Requested amount exceeds available balance (INR {bal['available']})."
            )

        pr = PayoutRequest(
            affiliate_id=aff.id,
            amount=parsed_amount,
            currency="INR",
            status="pending",
            reference_note="",
        )
        self.db.add(pr)
        self.db.flush()
        self.audit.record(
            action="earn.payout.request",
            actor=user,
            entity_type="payout_request",
            entity_id=pr.id,
            change_summary={"affiliate_id": aff.id, "amount": str(parsed_amount)},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(pr)
        return pr

    def process_payout(
        self,
        actor: User,
        *,
        payout_id: int,
        status: str,
        reference_note: str = "",
    ) -> PayoutRequest:
        if status not in VALID_PAYOUT_STATUSES:
            raise BadRequestError("Invalid payout status.")
        pr = self.db.scalar(select(PayoutRequest).where(PayoutRequest.id == payout_id))
        if pr is None:
            raise NotFoundError("Payout request not found.")
        note = (reference_note or "").strip()
        if status in ("paid", "rejected") and not note:
            raise BadRequestError(
                "A reference note is required when marking a payout paid or rejected."
            )

        prev = pr.status
        pr.status = status
        pr.reference_note = note
        if status in ("approved", "paid", "rejected"):
            pr.processed_by = actor.id
            pr.processed_at = utcnow()

        if status == "paid":
            eligible = list(
                self.db.scalars(
                    select(Commission)
                    .join(Referral, Referral.id == Commission.referral_id)
                    .join(ReferralCode, ReferralCode.id == Referral.referral_code_id)
                    .where(
                        ReferralCode.affiliate_id == pr.affiliate_id,
                        Commission.status.in_(("approved", "accrued")),
                    )
                    .order_by(Commission.created_at.asc(), Commission.id.asc())
                ).all()
            )
            remaining = pr.amount
            for c in eligible:
                if remaining <= 0:
                    break
                c.status = "paid"
                c.payout_request_id = pr.id
                remaining -= c.amount

        self.audit.record(
            action="admin.payout.process",
            actor=actor,
            entity_type="payout_request",
            entity_id=pr.id,
            change_summary={"from": prev, "to": status, "reference_note": note[:200]},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(pr)
        return pr

    # --- Dashboard & Admin Queries ---
    def get_user_dashboard(self, user: User) -> dict[str, Any]:
        affiliates = list(
            self.db.scalars(
                select(Affiliate)
                .options(
                    selectinload(Affiliate.referral_codes)
                    .selectinload(ReferralCode.referrals)
                    .selectinload(Referral.commission),
                    selectinload(Affiliate.payout_requests),
                )
                .where(Affiliate.user_id == user.id, Affiliate.deleted_at.is_(None))
                .order_by(Affiliate.created_at.desc())
            ).all()
        )
        codes: list[ReferralCode] = []
        referrals: list[Referral] = []
        commissions: list[Commission] = []
        payouts: list[PayoutRequest] = []
        balances: dict[int, dict[str, Decimal]] = {}

        for aff in affiliates:
            balances[aff.id] = self._affiliate_balance(aff.id)
            payouts.extend(aff.payout_requests or [])
            for rc in aff.referral_codes or []:
                codes.append(rc)
                for r in rc.referrals or []:
                    referrals.append(r)
                    if r.commission is not None:
                        commissions.append(r.commission)

        totals = {
            "total_accrued": sum((b["total_accrued"] for b in balances.values()), Decimal("0.00")),
            "total_approved": sum(
                (b["total_approved"] for b in balances.values()), Decimal("0.00")
            ),
            "total_paid": sum((b["total_paid"] for b in balances.values()), Decimal("0.00")),
            "available": sum((b["available"] for b in balances.values()), Decimal("0.00")),
        }
        return {
            "affiliates": affiliates,
            "codes": codes,
            "referrals": sorted(referrals, key=lambda x: x.attributed_at, reverse=True),
            "commissions": sorted(commissions, key=lambda x: x.id, reverse=True),
            "payouts": sorted(payouts, key=lambda x: x.id, reverse=True),
            "balances": balances,
            "totals": totals,
        }

    def list_admin_overview(self, *, status: str = "") -> dict[str, Any]:
        aff_stmt = (
            select(Affiliate)
            .options(selectinload(Affiliate.referral_codes))
            .where(Affiliate.deleted_at.is_(None))
            .order_by(Affiliate.created_at.desc(), Affiliate.id.desc())
        )
        if status in VALID_AFFILIATE_STATUSES:
            aff_stmt = aff_stmt.where(Affiliate.status == status)
        affiliates = list(self.db.scalars(aff_stmt).all())

        user_ids = {a.user_id for a in affiliates}
        users_map = (
            {u.id: u for u in self.db.scalars(select(User).where(User.id.in_(user_ids))).all()}
            if user_ids
            else {}
        )

        referrals = list(
            self.db.scalars(
                select(Referral)
                .options(selectinload(Referral.referral_code), selectinload(Referral.commission))
                .order_by(Referral.attributed_at.desc(), Referral.id.desc())
            ).all()
        )
        payouts = list(
            self.db.scalars(
                select(PayoutRequest)
                .options(selectinload(PayoutRequest.affiliate))
                .order_by(PayoutRequest.created_at.desc(), PayoutRequest.id.desc())
            ).all()
        )
        return {
            "affiliates": affiliates,
            "users_map": users_map,
            "referrals": referrals,
            "payouts": payouts,
        }

    # --- Serializers ---
    @staticmethod
    def serialize_program(p: dict[str, Any]) -> dict[str, Any]:
        return {
            "key": p["key"],
            "slug": p["slug"],
            "title": p["title"],
            "default_commission_pct": float(p["default_commission_pct"]),
            "summary": p["summary"],
            "highlights": p["highlights"],
            "eligibility": p["eligibility"],
        }

    @staticmethod
    def serialize_affiliate(a: Affiliate) -> dict[str, Any]:
        return {
            "id": a.id,
            "user_id": a.user_id,
            "program_type": a.program_type,
            "status": a.status,
            "notes": a.notes,
            "codes": [
                {
                    "id": c.id,
                    "code": c.code,
                    "commission_pct": float(c.commission_pct),
                    "is_active": c.is_active,
                }
                for c in (a.referral_codes or [])
            ],
        }

    @staticmethod
    def serialize_payout(pr: PayoutRequest) -> dict[str, Any]:
        return {
            "id": pr.id,
            "affiliate_id": pr.affiliate_id,
            "amount": float(pr.amount),
            "currency": pr.currency,
            "status": pr.status,
            "reference_note": pr.reference_note,
            "processed_at": pr.processed_at.isoformat() if pr.processed_at else None,
        }
