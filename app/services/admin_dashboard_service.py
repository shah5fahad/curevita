"""Aggregation service for the Admin Overview Dashboard (ADM02): KPIs, charts, and queues."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.applications import Application
from app.models.awards import Award, Nomination
from app.models.base import utcnow
from app.models.cms import (
    Banner,
    ContactMessage,
    NewsItem,
    NewsletterSubscriber,
    Page,
    Testimonial,
)
from app.models.collaboration import CollaborationEnquiry
from app.models.education import Certificate, Program, ProgramApplication
from app.models.events import Event, EventRegistration, EventSubmission
from app.models.identity import User
from app.models.laboratory import LabEnquiry
from app.models.payments import PaymentRecord
from app.models.platform import AuditLog
from app.models.publishing import Book, BookRegistration, PublishingEnquiry
from app.models.settings import JournalReference
from app.models.support import SupportTicket

ALLOWED_MONTH_WINDOWS: tuple[int, ...] = (3, 6, 12)

_APPLICATION_STATUS_META: tuple[tuple[str, str], ...] = (
    ("draft", "Draft"),
    ("submitted", "Submitted"),
    ("under_review", "Under Review"),
    ("needs_changes", "Needs Changes"),
    ("approved", "Approved"),
    ("completed", "Completed"),
    ("rejected", "Rejected"),
    ("withdrawn", "Withdrawn"),
)

_PAYMENT_STATUS_META: tuple[tuple[str, str], ...] = (
    ("pending", "Pending"),
    ("paid", "Paid"),
    ("waived", "Waived"),
)


def _as_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.min.replace(tzinfo=UTC)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _month_keys(now: datetime, months: int) -> list[tuple[str, str]]:
    """Return chronological (YYYY-MM, 'Mon YY') tuples ending with `now`'s month."""
    year = now.year
    month = now.month
    result: list[tuple[str, str]] = []
    for _ in range(months):
        dt = datetime(year, month, 1, tzinfo=UTC)
        result.append((dt.strftime("%Y-%m"), dt.strftime("%b %y")))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    result.reverse()
    return result


def _first_of_month_utc(month_key: str) -> datetime:
    year, month = (int(part) for part in month_key.split("-"))
    return datetime(year, month, 1, tzinfo=UTC)


def _normalize_months(months: int) -> int:
    return months if months in ALLOWED_MONTH_WINDOWS else 6


def _to_float(value: Decimal | int | float | None) -> float:
    if value is None:
        return 0.0
    return round(float(value), 2)


def _humanize_action(action: str) -> str:
    return action.replace(".", " · ").replace("_", " ").title()


class AdminDashboardService:
    """Computes platform-wide KPIs, time-series charts, attention queues, and audit activity."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _count(self, stmt: Any) -> int:
        return int(self.db.scalar(stmt) or 0)

    def _monthly_series(
        self,
        column: Any,
        *conditions: Any,
        keys: list[tuple[str, str]],
    ) -> list[dict[str, Any]]:
        cutoff = _first_of_month_utc(keys[0][0])
        rows = self.db.scalars(select(column).where(column >= cutoff, *conditions)).all()
        counts: Counter[str] = Counter()
        for dt in rows:
            if dt is not None:
                counts[_as_utc(dt).strftime("%Y-%m")] += 1
        return [{"month": key, "label": label, "count": counts.get(key, 0)} for key, label in keys]

    def get_overview(self, *, months: int = 6) -> dict[str, Any]:
        window = _normalize_months(months)
        now = utcnow()
        thirty_days_ago = now - timedelta(days=30)
        keys = _month_keys(now, window)

        # --- Users ---
        users_total = self._count(select(func.count(User.id)).where(User.deleted_at.is_(None)))
        users_active = self._count(
            select(func.count(User.id)).where(User.is_active.is_(True), User.deleted_at.is_(None))
        )
        users_verified = self._count(
            select(func.count(User.id)).where(
                User.email_verified.is_(True), User.deleted_at.is_(None)
            )
        )
        users_new_30d = self._count(
            select(func.count(User.id)).where(
                User.created_at >= thirty_days_ago, User.deleted_at.is_(None)
            )
        )

        # --- Unified Applications ---
        applications_total = self._count(
            select(func.count(Application.id)).where(Application.deleted_at.is_(None))
        )
        applications_new_30d = self._count(
            select(func.count(Application.id)).where(
                Application.created_at >= thirty_days_ago, Application.deleted_at.is_(None)
            )
        )
        app_status_rows = self.db.execute(
            select(Application.status, func.count(Application.id))
            .where(Application.deleted_at.is_(None))
            .group_by(Application.status)
        ).all()
        app_status_counts: dict[str, int] = {str(s): int(c) for s, c in app_status_rows}
        applications_pending = (
            app_status_counts.get("submitted", 0)
            + app_status_counts.get("under_review", 0)
            + app_status_counts.get("needs_changes", 0)
        )
        applications_approved = app_status_counts.get("approved", 0) + app_status_counts.get(
            "completed", 0
        )
        applications_rejected = app_status_counts.get("rejected", 0)

        # --- Manual Payment Records (ADM22 — no online gateway) ---
        payment_rows = self.db.execute(
            select(
                PaymentRecord.status,
                PaymentRecord.currency,
                func.count(PaymentRecord.id),
                func.coalesce(func.sum(PaymentRecord.amount), 0),
            ).group_by(PaymentRecord.status, PaymentRecord.currency)
        ).all()
        pay_counts: dict[str, int] = {k: 0 for k, _ in _PAYMENT_STATUS_META}
        pay_amounts_inr: dict[str, Decimal] = {k: Decimal("0") for k, _ in _PAYMENT_STATUS_META}
        pay_by_currency: dict[str, dict[str, float]] = {}
        primary_currency = "INR"
        currency_volume: Counter[str] = Counter()
        for p_status, p_curr, p_cnt, p_sum in payment_rows:
            status_key = str(p_status)
            curr_key = str(p_curr or "INR").upper()
            cnt = int(p_cnt)
            amt = Decimal(str(p_sum or 0))
            pay_counts[status_key] = pay_counts.get(status_key, 0) + cnt
            currency_volume[curr_key] += cnt
            pay_by_currency.setdefault(curr_key, {"pending": 0.0, "paid": 0.0, "waived": 0.0})
            pay_by_currency[curr_key][status_key] = _to_float(
                Decimal(str(pay_by_currency[curr_key].get(status_key, 0.0))) + amt
            )
            if curr_key == "INR":
                pay_amounts_inr[status_key] = pay_amounts_inr.get(status_key, Decimal("0")) + amt

        if currency_volume and "INR" not in currency_volume:
            primary_currency = currency_volume.most_common(1)[0][0]
            pay_amounts_primary = {
                k: Decimal(str(pay_by_currency[primary_currency].get(k, 0.0)))
                for k, _ in _PAYMENT_STATUS_META
            }
        else:
            pay_amounts_primary = pay_amounts_inr

        payments_total = sum(pay_counts.values())

        # --- Support Tickets ---
        tickets_open = self._count(
            select(func.count(SupportTicket.id)).where(
                SupportTicket.status == "open", SupportTicket.deleted_at.is_(None)
            )
        )
        tickets_in_progress = self._count(
            select(func.count(SupportTicket.id)).where(
                SupportTicket.status == "in_progress", SupportTicket.deleted_at.is_(None)
            )
        )
        tickets_total = self._count(
            select(func.count(SupportTicket.id)).where(SupportTicket.deleted_at.is_(None))
        )

        # --- Events, Awards & Education ---
        events_total = self._count(select(func.count(Event.id)).where(Event.deleted_at.is_(None)))
        events_upcoming = self._count(
            select(func.count(Event.id)).where(
                Event.status.in_(("upcoming", "ongoing")), Event.deleted_at.is_(None)
            )
        )
        event_registrations = self._count(
            select(func.count(EventRegistration.id)).where(EventRegistration.deleted_at.is_(None))
        )
        event_submissions = self._count(
            select(func.count(EventSubmission.id)).where(EventSubmission.deleted_at.is_(None))
        )
        awards_open = self._count(
            select(func.count(Award.id)).where(Award.status == "open", Award.deleted_at.is_(None))
        )
        nominations_total = self._count(
            select(func.count(Nomination.id)).where(Nomination.deleted_at.is_(None))
        )
        nominations_pending = self._count(
            select(func.count(Nomination.id)).where(
                Nomination.status.in_(("submitted", "under_review")),
                Nomination.deleted_at.is_(None),
            )
        )
        programs_open = self._count(
            select(func.count(Program.id)).where(
                Program.status == "open", Program.deleted_at.is_(None)
            )
        )
        program_applications = self._count(
            select(func.count(ProgramApplication.id)).where(ProgramApplication.deleted_at.is_(None))
        )
        certificates_valid = self._count(
            select(func.count(Certificate.id)).where(Certificate.status == "valid")
        )

        # --- Publishing & Enquiries ---
        books_published = self._count(
            select(func.count(Book.id)).where(Book.status == "published", Book.deleted_at.is_(None))
        )
        book_registrations = self._count(
            select(func.count(BookRegistration.id)).where(BookRegistration.deleted_at.is_(None))
        )
        publishing_enquiries = self._count(
            select(func.count(PublishingEnquiry.id)).where(PublishingEnquiry.deleted_at.is_(None))
        )
        publishing_enquiries_new = self._count(
            select(func.count(PublishingEnquiry.id)).where(
                PublishingEnquiry.status == "new", PublishingEnquiry.deleted_at.is_(None)
            )
        )
        lab_enquiries = self._count(
            select(func.count(LabEnquiry.id)).where(LabEnquiry.deleted_at.is_(None))
        )
        lab_enquiries_new = self._count(
            select(func.count(LabEnquiry.id)).where(
                LabEnquiry.status == "new", LabEnquiry.deleted_at.is_(None)
            )
        )
        collaboration_enquiries = self._count(
            select(func.count(CollaborationEnquiry.id)).where(
                CollaborationEnquiry.deleted_at.is_(None)
            )
        )
        collaboration_enquiries_new = self._count(
            select(func.count(CollaborationEnquiry.id)).where(
                CollaborationEnquiry.status == "new", CollaborationEnquiry.deleted_at.is_(None)
            )
        )

        # --- CMS & Comms (preserves legacy ADM02 keys) ---
        pages_published = self._count(
            select(func.count(Page.id)).where(Page.status == "published", Page.deleted_at.is_(None))
        )
        banners_active = self._count(
            select(func.count(Banner.id)).where(
                Banner.is_active.is_(True), Banner.deleted_at.is_(None)
            )
        )
        news_published = self._count(
            select(func.count(NewsItem.id)).where(
                NewsItem.status == "published", NewsItem.deleted_at.is_(None)
            )
        )
        news_draft = self._count(
            select(func.count(NewsItem.id)).where(
                NewsItem.status == "draft", NewsItem.deleted_at.is_(None)
            )
        )
        testimonials_pending = self._count(
            select(func.count(Testimonial.id)).where(
                Testimonial.status == "pending", Testimonial.deleted_at.is_(None)
            )
        )
        testimonials_approved = self._count(
            select(func.count(Testimonial.id)).where(
                Testimonial.status == "approved", Testimonial.deleted_at.is_(None)
            )
        )
        contact_new = self._count(
            select(func.count(ContactMessage.id)).where(
                ContactMessage.status == "new", ContactMessage.deleted_at.is_(None)
            )
        )
        contact_in_progress = self._count(
            select(func.count(ContactMessage.id)).where(
                ContactMessage.status == "in_progress", ContactMessage.deleted_at.is_(None)
            )
        )
        contact_total = self._count(
            select(func.count(ContactMessage.id)).where(ContactMessage.deleted_at.is_(None))
        )
        newsletter_active = self._count(
            select(func.count(NewsletterSubscriber.id)).where(
                NewsletterSubscriber.status == "active"
            )
        )
        journals_active = self._count(
            select(func.count(JournalReference.id)).where(JournalReference.is_active.is_(True))
        )

        # --- Chart series ---
        applications_monthly = self._monthly_series(
            Application.created_at, Application.deleted_at.is_(None), keys=keys
        )
        users_monthly = self._monthly_series(User.created_at, User.deleted_at.is_(None), keys=keys)
        payment_status_chart = [
            {
                "key": key,
                "label": label,
                "count": pay_counts.get(key, 0),
                "amount": _to_float(pay_amounts_primary.get(key, Decimal("0"))),
            }
            for key, label in _PAYMENT_STATUS_META
        ]
        application_status_chart = [
            {
                "key": key,
                "label": label,
                "count": app_status_counts.get(key, 0),
            }
            for key, label in _APPLICATION_STATUS_META
            if app_status_counts.get(key, 0) > 0
        ]
        enquiries_by_module = [
            {"key": "lab", "label": "Laboratory", "count": lab_enquiries},
            {"key": "publishing", "label": "Publishing", "count": publishing_enquiries},
            {"key": "collaboration", "label": "Collaboration", "count": collaboration_enquiries},
            {"key": "contact", "label": "Contact", "count": contact_total},
            {"key": "book_reg", "label": "Book Reg.", "count": book_registrations},
            {"key": "event_subs", "label": "Event Subs", "count": event_submissions},
        ]

        # --- Needs Attention Queue (wireframe §6.1) ---
        attention_items: list[dict[str, Any]] = [
            {
                "key": "payments_pending",
                "label": "Manual payment records pending verification",
                "count": pay_counts.get("pending", 0),
                "url": "/admin/payments?status=pending",
                "icon": "bi-cash-stack",
                "severity": "warning",
            },
            {
                "key": "nominations_pending",
                "label": "Award nominations awaiting review",
                "count": nominations_pending,
                "url": "/admin/nominations",
                "icon": "bi-patch-check",
                "severity": "primary",
            },
            {
                "key": "contact_unresolved",
                "label": "Contact messages unresolved",
                "count": contact_new + contact_in_progress,
                "url": "/admin/contact?status=new",
                "icon": "bi-envelope",
                "severity": "info",
            },
            {
                "key": "tickets_open",
                "label": "Support tickets open or in progress",
                "count": tickets_open + tickets_in_progress,
                "url": "",
                "icon": "bi-life-preserver",
                "severity": "danger",
            },
            {
                "key": "testimonials_pending",
                "label": "Testimonials awaiting approval",
                "count": testimonials_pending,
                "url": "/admin/testimonials?status=pending",
                "icon": "bi-chat-quote",
                "severity": "secondary",
            },
            {
                "key": "enquiries_new",
                "label": "New lab, publishing & collaboration enquiries",
                "count": lab_enquiries_new + publishing_enquiries_new + collaboration_enquiries_new,
                "url": "/admin/laboratory",
                "icon": "bi-inbox",
                "severity": "primary",
            },
        ]

        # --- Recent Activity (append-only audit logs) ---
        audit_rows = list(
            self.db.scalars(
                select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(10)
            ).all()
        )
        actor_ids = {row.actor_id for row in audit_rows if row.actor_id is not None}
        actor_names: dict[int, str] = {}
        if actor_ids:
            for uid, name in self.db.execute(
                select(User.id, User.full_name).where(User.id.in_(actor_ids))
            ).all():
                actor_names[int(uid)] = str(name)

        recent_activity = [
            {
                "id": row.id,
                "action": row.action,
                "action_label": _humanize_action(row.action),
                "entity_type": row.entity_type,
                "entity_id": row.entity_id,
                "actor_name": (
                    actor_names.get(row.actor_id, "") if row.actor_id is not None else "System"
                ),
                "actor_role": row.actor_role,
                "created_at_iso": _as_utc(row.created_at).isoformat(),
                "created_at_display": _as_utc(row.created_at).strftime("%d %b %Y, %H:%M"),
            }
            for row in audit_rows
        ]

        return {
            "period": {
                "months": window,
                "generated_at": now.isoformat(),
            },
            "stats": {
                # Users
                "users_total": users_total,
                "users_active": users_active,
                "users_verified": users_verified,
                "users_new_30d": users_new_30d,
                # Applications
                "applications_total": applications_total,
                "applications_new_30d": applications_new_30d,
                "applications_pending": applications_pending,
                "applications_approved": applications_approved,
                "applications_rejected": applications_rejected,
                # Manual payments
                "payments_total": payments_total,
                "payments_pending": pay_counts.get("pending", 0),
                "payments_paid": pay_counts.get("paid", 0),
                "payments_waived": pay_counts.get("waived", 0),
                "payments_currency": primary_currency,
                "payments_pending_amount": _to_float(pay_amounts_primary.get("pending")),
                "payments_paid_amount": _to_float(pay_amounts_primary.get("paid")),
                "payments_waived_amount": _to_float(pay_amounts_primary.get("waived")),
                "payments_by_currency": pay_by_currency,
                # Support
                "tickets_open": tickets_open,
                "tickets_in_progress": tickets_in_progress,
                "tickets_unresolved": tickets_open + tickets_in_progress,
                "tickets_total": tickets_total,
                # Events, Awards & Education
                "events_total": events_total,
                "events_upcoming": events_upcoming,
                "event_registrations": event_registrations,
                "event_submissions": event_submissions,
                "awards_open": awards_open,
                "nominations_total": nominations_total,
                "nominations_pending": nominations_pending,
                "programs_open": programs_open,
                "program_applications": program_applications,
                "certificates_valid": certificates_valid,
                # Publishing & Enquiries
                "books_published": books_published,
                "book_registrations": book_registrations,
                "publishing_enquiries": publishing_enquiries,
                "publishing_enquiries_new": publishing_enquiries_new,
                "lab_enquiries": lab_enquiries,
                "lab_enquiries_new": lab_enquiries_new,
                "collaboration_enquiries": collaboration_enquiries,
                "collaboration_enquiries_new": collaboration_enquiries_new,
                # CMS & Comms (preserves legacy keys)
                "pages_published": pages_published,
                "banners_active": banners_active,
                "news_published": news_published,
                "news_draft": news_draft,
                "testimonials_approved": testimonials_approved,
                "testimonials_pending": testimonials_pending,
                "contact_new": contact_new,
                "contact_in_progress": contact_in_progress,
                "contact_total": contact_total,
                "newsletter_active": newsletter_active,
                "journals_active": journals_active,
            },
            "charts": {
                "applications_monthly": applications_monthly,
                "users_monthly": users_monthly,
                "payment_status": payment_status_chart,
                "application_status": application_status_chart,
                "enquiries_by_module": enquiries_by_module,
            },
            "needs_attention": attention_items,
            "recent_activity": recent_activity,
        }
