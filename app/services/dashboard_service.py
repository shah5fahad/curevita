"""Aggregation service for the authenticated User Dashboard (A06 overview)."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.applications import Application, ApplicationForm
from app.models.awards import Nomination
from app.models.education import Certificate, ProgramApplication
from app.models.events import EventRegistration, EventSubmission
from app.models.identity import User
from app.models.payments import PaymentRecord
from app.models.platform import Notification, NotificationPreference, UploadedFile
from app.models.publishing import BookRegistration, PublishingEnquiry
from app.models.support import SupportMessage, SupportTicket
from app.schemas.dashboard import ProfileUpdateRequest
from app.services.audit_service import AuditService


def _as_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.min.replace(tzinfo=UTC)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _fmt_date(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return _as_utc(dt).strftime("%d %b %Y, %H:%M")


def _fmt_file_size(num_bytes: int | None) -> str:
    if not num_bytes or num_bytes <= 0:
        return "0 B"
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _serialize_submission_file(rec: UploadedFile, label: str) -> dict[str, Any]:
    return {
        "id": rec.id,
        "label": label,
        "original_name": rec.original_name,
        "mime_type": rec.mime_type,
        "size_label": _fmt_file_size(rec.size_bytes),
        "download_url": f"/dashboard/documents/{rec.id}/download",
    }


class UserDashboardService:
    """Computes user-scoped KPIs, recent activity, and unread alerts for A06."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_overview(self, user_id: int) -> dict[str, Any]:
        def _count(stmt: Any) -> int:
            return int(self.db.scalar(stmt) or 0)

        applications_total = _count(
            select(func.count(Application.id)).where(
                Application.user_id == user_id,
                Application.deleted_at.is_(None),
            )
        )
        applications_pending = _count(
            select(func.count(Application.id)).where(
                Application.user_id == user_id,
                Application.status.in_(("submitted", "under_review", "needs_changes")),
                Application.deleted_at.is_(None),
            )
        )
        event_subs = _count(
            select(func.count(EventSubmission.id)).where(
                EventSubmission.user_id == user_id,
                EventSubmission.deleted_at.is_(None),
            )
        )
        pub_enquiries = _count(
            select(func.count(PublishingEnquiry.id)).where(
                PublishingEnquiry.user_id == user_id,
                PublishingEnquiry.deleted_at.is_(None),
            )
        )
        book_regs = _count(
            select(func.count(BookRegistration.id)).where(
                BookRegistration.user_id == user_id,
                BookRegistration.deleted_at.is_(None),
            )
        )
        event_regs = _count(
            select(func.count(EventRegistration.id)).where(
                EventRegistration.user_id == user_id,
                EventRegistration.deleted_at.is_(None),
            )
        )
        nominations_total = _count(
            select(func.count(Nomination.id)).where(
                Nomination.user_id == user_id,
                Nomination.deleted_at.is_(None),
            )
        )
        payments_pending = _count(
            select(func.count(PaymentRecord.id)).where(
                PaymentRecord.user_id == user_id,
                PaymentRecord.status == "pending",
            )
        )
        certificates_count = _count(
            select(func.count(Certificate.id)).where(
                Certificate.user_id == user_id,
                Certificate.status == "valid",
            )
        )
        documents_count = _count(
            select(func.count(UploadedFile.id)).where(
                UploadedFile.uploaded_by == user_id,
                UploadedFile.deleted_at.is_(None),
            )
        )
        notifications_unread = _count(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )

        # Build merged recent activity timeline (user-scoped only).
        activity: list[dict[str, Any]] = []

        recent_apps = list(
            self.db.scalars(
                select(Application)
                .options(selectinload(Application.form))
                .where(Application.user_id == user_id, Application.deleted_at.is_(None))
                .order_by(Application.created_at.desc())
                .limit(5)
            ).all()
        )
        for a in recent_apps:
            activity.append(
                {
                    "kind": "Application",
                    "title": a.form.title if a.form else "Application",
                    "reference_no": a.reference_no,
                    "status": a.status,
                    "url": f"/dashboard/applications/{a.id}",
                    "sort_ts": _as_utc(a.created_at),
                    "date_label": _fmt_date(a.created_at),
                }
            )

        recent_regs = list(
            self.db.scalars(
                select(EventRegistration)
                .options(selectinload(EventRegistration.event))
                .where(
                    EventRegistration.user_id == user_id,
                    EventRegistration.deleted_at.is_(None),
                )
                .order_by(EventRegistration.created_at.desc())
                .limit(5)
            ).all()
        )
        for r in recent_regs:
            activity.append(
                {
                    "kind": "Event Registration",
                    "title": r.event.title if r.event else "Event",
                    "reference_no": r.reference_no,
                    "status": r.attendance_status,
                    "url": f"/events/{r.event.slug}" if r.event else "/events",
                    "sort_ts": _as_utc(r.created_at),
                    "date_label": _fmt_date(r.created_at),
                }
            )

        recent_subs = list(
            self.db.scalars(
                select(EventSubmission)
                .where(EventSubmission.user_id == user_id, EventSubmission.deleted_at.is_(None))
                .order_by(EventSubmission.created_at.desc())
                .limit(5)
            ).all()
        )
        for s in recent_subs:
            activity.append(
                {
                    "kind": f"Event {s.submission_type.title()}",
                    "title": s.title,
                    "reference_no": s.reference_no,
                    "status": s.status,
                    "url": "/dashboard/submissions",
                    "sort_ts": _as_utc(s.created_at),
                    "date_label": _fmt_date(s.created_at),
                }
            )

        recent_noms = list(
            self.db.scalars(
                select(Nomination)
                .options(selectinload(Nomination.award))
                .where(Nomination.user_id == user_id, Nomination.deleted_at.is_(None))
                .order_by(Nomination.created_at.desc())
                .limit(5)
            ).all()
        )
        for n in recent_noms:
            activity.append(
                {
                    "kind": "Award Nomination",
                    "title": n.award.title if n.award else n.nominee_name,
                    "reference_no": n.reference_no,
                    "status": n.status,
                    "url": "/dashboard/applications",
                    "sort_ts": _as_utc(n.created_at),
                    "date_label": _fmt_date(n.created_at),
                }
            )

        recent_payments = list(
            self.db.scalars(
                select(PaymentRecord)
                .where(PaymentRecord.user_id == user_id)
                .order_by(PaymentRecord.created_at.desc())
                .limit(5)
            ).all()
        )
        for p in recent_payments:
            activity.append(
                {
                    "kind": "Payment Record",
                    "title": f"{p.currency} {float(p.amount):,.2f} ({p.payable_type})",
                    "reference_no": p.reference_no,
                    "status": p.status,
                    "url": "/dashboard/payments",
                    "sort_ts": _as_utc(p.created_at),
                    "date_label": _fmt_date(p.created_at),
                }
            )

        recent_certs = list(
            self.db.scalars(
                select(Certificate)
                .where(Certificate.user_id == user_id)
                .order_by(Certificate.created_at.desc())
                .limit(5)
            ).all()
        )
        for c in recent_certs:
            activity.append(
                {
                    "kind": "Certificate",
                    "title": c.program_title,
                    "reference_no": c.certificate_no,
                    "status": c.status,
                    "url": "/dashboard/certificates",
                    "sort_ts": _as_utc(c.created_at),
                    "date_label": _fmt_date(c.created_at),
                }
            )

        activity.sort(key=lambda item: item["sort_ts"], reverse=True)
        for item in activity:
            item.pop("sort_ts", None)

        notifications = list(
            self.db.scalars(
                select(Notification)
                .where(Notification.user_id == user_id)
                .order_by(Notification.created_at.desc())
                .limit(5)
            ).all()
        )

        return {
            "stats": {
                "applications_total": applications_total,
                "applications_pending": applications_pending,
                "submissions_total": event_subs + pub_enquiries + book_regs,
                "event_registrations_total": event_regs,
                "nominations_total": nominations_total,
                "payments_pending": payments_pending,
                "certificates_count": certificates_count,
                "documents_count": documents_count,
                "notifications_unread": notifications_unread,
            },
            "recent_activity": activity[:10],
            "notifications": [
                {
                    "id": n.id,
                    "title": n.title,
                    "body": n.body,
                    "link_url": n.link_url,
                    "is_read": n.is_read,
                    "date_label": _fmt_date(n.created_at),
                }
                for n in notifications
            ],
        }

    # --- A07 My Profile ---
    def serialize_profile(self, user: User) -> dict[str, Any]:
        return {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "mobile": user.mobile,
            "country": user.country,
            "organization": user.organization,
            "designation": user.designation,
            "department": user.department,
            "orcid": user.orcid,
            "qualification": user.qualification,
            "bio": user.bio,
            "email_verified": user.email_verified,
            "roles": user.role_names,
            "orcid_url": f"https://orcid.org/{user.orcid}" if user.orcid else "",
        }

    def update_profile(self, user: User, payload: ProfileUpdateRequest) -> User:
        user.full_name = payload.full_name.strip()
        user.mobile = payload.mobile.strip()
        user.country = payload.country.strip()
        user.organization = payload.organization.strip()
        user.designation = payload.designation.strip()
        user.department = payload.department.strip()
        user.orcid = payload.orcid.strip()
        user.qualification = payload.qualification.strip()
        user.bio = payload.bio.strip()
        AuditService(self.db).record(
            action="user.profile.update",
            actor=user,
            entity_type="user",
            entity_id=user.id,
            change_summary={"orcid_set": bool(user.orcid), "organization": user.organization[:100]},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(user)
        return user

    # --- A08 / A09 My Applications & Status Timeline ---
    def list_user_applications(
        self,
        user_id: int,
        *,
        status: str | None = None,
        form_key: str | None = None,
    ) -> dict[str, Any]:
        stmt = (
            select(Application)
            .options(selectinload(Application.form))
            .where(Application.user_id == user_id, Application.deleted_at.is_(None))
        )
        if status and status.strip():
            stmt = stmt.where(Application.status == status.strip().lower())
        if form_key and form_key.strip():
            stmt = stmt.join(ApplicationForm, Application.form_id == ApplicationForm.id).where(
                ApplicationForm.form_key == form_key.strip().lower()
            )
        stmt = stmt.order_by(Application.created_at.desc(), Application.id.desc())
        rows = list(self.db.scalars(stmt).all())

        forms = list(
            self.db.scalars(
                select(ApplicationForm)
                .where(ApplicationForm.is_active.is_(True))
                .order_by(ApplicationForm.sort_order, ApplicationForm.title)
            ).all()
        )
        return {
            "items": [
                {
                    "id": r.id,
                    "reference_no": r.reference_no,
                    "form_key": r.form.form_key if r.form else "",
                    "form_title": r.form.title if r.form else "Application",
                    "module": r.form.module if r.form else "",
                    "status": r.status,
                    "submitted_label": _fmt_date(r.submitted_at or r.created_at),
                }
                for r in rows
            ],
            "forms": [{"form_key": f.form_key, "title": f.title} for f in forms],
        }

    def get_user_application_detail(self, application_id: int, user_id: int) -> dict[str, Any]:
        stmt = (
            select(Application)
            .options(
                selectinload(Application.form),
                selectinload(Application.documents),
                selectinload(Application.history),
            )
            .where(
                Application.id == application_id,
                Application.user_id == user_id,
                Application.deleted_at.is_(None),
            )
        )
        row = self.db.scalar(stmt)
        if row is None:
            raise NotFoundError("Application not found.")

        doc_ids = [d.file_id for d in row.documents]
        file_map: dict[int, UploadedFile] = {}
        if doc_ids:
            files = list(
                self.db.scalars(
                    select(UploadedFile).where(
                        UploadedFile.id.in_(doc_ids),
                        UploadedFile.deleted_at.is_(None),
                    )
                ).all()
            )
            file_map = {f.id: f for f in files}

        payment = self.db.scalar(
            select(PaymentRecord)
            .where(
                PaymentRecord.user_id == user_id,
                PaymentRecord.payable_type == "application",
                PaymentRecord.payable_id == row.id,
            )
            .order_by(PaymentRecord.id.desc())
        )

        answers_list = [
            {
                "key": str(k).replace("_", " ").title(),
                "value": ", ".join(str(x) for x in v)
                if isinstance(v, list)
                else ("Yes" if v is True else ("No" if v is False else str(v))),
            }
            for k, v in (row.answers_json or {}).items()
            if v not in (None, "", []) and not isinstance(v, dict)
        ]

        return {
            "id": row.id,
            "reference_no": row.reference_no,
            "form_title": row.form.title if row.form else "Application",
            "module": row.form.module if row.form else "",
            "status": row.status,
            "submitted_label": _fmt_date(row.submitted_at or row.created_at),
            "decision_note": row.decision_note,
            "answers": answers_list,
            "documents": [
                {
                    "field_key": d.field_key.replace("_", " ").title(),
                    "file_id": d.file_id,
                    "original_name": (
                        file_map[d.file_id].original_name
                        if d.file_id in file_map
                        else f"Document #{d.file_id}"
                    ),
                    "is_verified": d.is_verified,
                    "download_url": f"/dashboard/documents/{d.file_id}/download",
                }
                for d in row.documents
            ],
            "history": [
                {
                    "from_status": h.from_status,
                    "to_status": h.to_status,
                    "note": h.note,
                    "date_label": _fmt_date(h.created_at),
                }
                for h in row.history
            ],
            "payment": (
                {
                    "reference_no": payment.reference_no,
                    "amount_display": f"{payment.currency} {float(payment.amount):,.2f}",
                    "status": payment.status,
                    "reference_note": payment.reference_note,
                }
                if payment is not None
                else None
            ),
        }

    # --- A10 My Submissions (Events, Publishing Enquiries, Book Registrations) ---
    def get_user_submissions(self, user_id: int) -> dict[str, list[dict[str, Any]]]:
        event_subs = list(
            self.db.scalars(
                select(EventSubmission)
                .options(selectinload(EventSubmission.event))
                .where(
                    EventSubmission.user_id == user_id,
                    EventSubmission.deleted_at.is_(None),
                )
                .order_by(EventSubmission.created_at.desc(), EventSubmission.id.desc())
            ).all()
        )
        pub_enquiries = list(
            self.db.scalars(
                select(PublishingEnquiry)
                .where(
                    PublishingEnquiry.user_id == user_id,
                    PublishingEnquiry.deleted_at.is_(None),
                )
                .order_by(PublishingEnquiry.created_at.desc(), PublishingEnquiry.id.desc())
            ).all()
        )
        book_regs = list(
            self.db.scalars(
                select(BookRegistration)
                .where(
                    BookRegistration.user_id == user_id,
                    BookRegistration.deleted_at.is_(None),
                )
                .order_by(BookRegistration.created_at.desc(), BookRegistration.id.desc())
            ).all()
        )
        file_ids: set[int] = set()
        for p in pub_enquiries:
            for fid in p.file_ids_json or []:
                if isinstance(fid, int):
                    file_ids.add(fid)
        for b in book_regs:
            if b.proposal_file_id is not None:
                file_ids.add(b.proposal_file_id)
            if b.payment_proof_file_id is not None:
                file_ids.add(b.payment_proof_file_id)
            for fid in b.attachment_ids_json or []:
                if isinstance(fid, int):
                    file_ids.add(fid)

        files_by_id: dict[int, UploadedFile] = {}
        if file_ids:
            for rec in self.db.scalars(
                select(UploadedFile).where(
                    UploadedFile.id.in_(file_ids),
                    UploadedFile.deleted_at.is_(None),
                )
            ).all():
                files_by_id[rec.id] = rec

        def _build_enquiry_item(p: PublishingEnquiry) -> dict[str, Any]:
            applicant = dict(p.applicant_json or {})
            services_meta = dict(p.services_json or {})
            research = dict(p.research_json or {})
            additional = dict(p.additional_json or {})
            selected_services = [
                str(s).strip()
                for s in (services_meta.get("selected_services") or [])
                if str(s).strip()
            ]
            docs: list[dict[str, Any]] = []
            seen_ids: set[int] = set()
            for idx, fid in enumerate(p.file_ids_json or [], start=1):
                if isinstance(fid, int) and fid not in seen_ids and fid in files_by_id:
                    seen_ids.add(fid)
                    docs.append(
                        _serialize_submission_file(files_by_id[fid], f"Supporting Document #{idx}")
                    )
            return {
                "id": p.id,
                "reference_no": p.reference_no,
                "title": str(research.get("working_title") or "Enquiry"),
                "services": ", ".join(selected_services) or "General",
                "selected_services": [
                    s.replace("-", " ").title() for s in selected_services
                ],
                "preferred_package": str(services_meta.get("preferred_package") or "")
                .replace("-", " ")
                .title(),
                "applicant": {
                    "full_name": str(applicant.get("full_name") or ""),
                    "email": str(applicant.get("email") or p.contact_email or ""),
                    "mobile": str(applicant.get("mobile") or ""),
                    "designation": str(applicant.get("designation") or ""),
                    "organization": str(applicant.get("organization") or ""),
                    "country": str(applicant.get("country") or ""),
                },
                "research": {
                    "discipline": str(research.get("discipline") or ""),
                    "word_count": research.get("word_count"),
                    "target_timeline": str(research.get("target_timeline") or ""),
                    "research_summary": str(research.get("research_summary") or ""),
                },
                "additional": {
                    "formatting_style": str(additional.get("formatting_style") or ""),
                    "target_audience": str(additional.get("target_audience") or ""),
                    "special_requirements": str(additional.get("special_requirements") or ""),
                },
                "contact_email": p.contact_email,
                "documents": docs,
                "status": p.status,
                "application_id": p.application_id,
                "date_label": _fmt_date(p.created_at),
            }

        def _build_book_reg_item(b: BookRegistration) -> dict[str, Any]:
            docs: list[dict[str, Any]] = []
            seen_ids: set[int] = set()
            if b.proposal_file_id is not None and b.proposal_file_id in files_by_id:
                seen_ids.add(b.proposal_file_id)
                docs.append(
                    _serialize_submission_file(
                        files_by_id[b.proposal_file_id], "Proposal / Sample Chapter"
                    )
                )
            if b.payment_proof_file_id is not None and b.payment_proof_file_id in files_by_id:
                seen_ids.add(b.payment_proof_file_id)
                docs.append(
                    _serialize_submission_file(
                        files_by_id[b.payment_proof_file_id], "Payment Proof"
                    )
                )
            for idx, fid in enumerate(b.attachment_ids_json or [], start=1):
                if isinstance(fid, int) and fid not in seen_ids and fid in files_by_id:
                    seen_ids.add(fid)
                    docs.append(
                        _serialize_submission_file(files_by_id[fid], f"Attachment #{idx}")
                    )

            authors = [
                {
                    "name": str(a.get("name") or ""),
                    "organization": str(a.get("organization") or ""),
                    "orcid": str(a.get("orcid") or ""),
                    "email": str(a.get("email") or ""),
                    "whatsapp": str(a.get("whatsapp") or ""),
                    "mailing_address": str(a.get("mailing_address") or ""),
                    "short_profile": str(a.get("short_profile") or ""),
                    "is_corresponding": bool(a.get("is_corresponding", False)),
                }
                for a in (b.authors_json or [])
                if isinstance(a, dict)
            ]
            return {
                "id": b.id,
                "reference_no": b.reference_no,
                "title": b.working_title,
                "subtitle": b.subtitle,
                "genre_subject": b.genre_subject,
                "format": b.format.title(),
                "estimated_pages": b.estimated_pages,
                "language": b.language,
                "package_slug": b.package_slug.replace("-", " ").title()
                if b.package_slug
                else "",
                "synopsis": b.synopsis,
                "co_authors": b.co_authors,
                "authors": authors,
                "contact_email": b.contact_email,
                "documents": docs,
                "status": b.status,
                "application_id": b.application_id,
                "date_label": _fmt_date(b.created_at),
            }

        return {
            "event_submissions": [
                {
                    "reference_no": s.reference_no,
                    "submission_type": s.submission_type,
                    "title": s.title,
                    "event_title": s.event.title if s.event else "",
                    "event_url": f"/events/{s.event.slug}" if s.event else "/events",
                    "track": s.track,
                    "status": s.status,
                    "date_label": _fmt_date(s.created_at),
                }
                for s in event_subs
            ],
            "publishing_enquiries": [_build_enquiry_item(p) for p in pub_enquiries],
            "book_registrations": [_build_book_reg_item(b) for b in book_regs],
        }

    # --- A11 My Payments (Simple Offline Fee Ledger) ---
    def get_user_payments(
        self,
        user_id: int,
        *,
        status: str | None = None,
    ) -> dict[str, Any]:
        all_rows = list(
            self.db.scalars(
                select(PaymentRecord)
                .where(PaymentRecord.user_id == user_id)
                .order_by(PaymentRecord.created_at.desc(), PaymentRecord.id.desc())
            ).all()
        )
        filtered = (
            [r for r in all_rows if r.status == status.strip().lower()]
            if status and status.strip()
            else all_rows
        )
        return {
            "items": [
                {
                    "id": r.id,
                    "reference_no": r.reference_no,
                    "payable_type": r.payable_type.replace("_", " ").title(),
                    "payable_id": r.payable_id,
                    "amount_display": f"{r.currency} {float(r.amount):,.2f}",
                    "status": r.status,
                    "payment_method_note": r.payment_method_note,
                    "reference_note": r.reference_note,
                    "receipt_url": (
                        f"/dashboard/documents/{r.receipt_file_id}/download"
                        if r.receipt_file_id
                        else ""
                    ),
                    "verified_label": _fmt_date(r.verified_at),
                    "date_label": _fmt_date(r.created_at),
                }
                for r in filtered
            ],
            "summary": {
                "total": len(all_rows),
                "pending": sum(1 for r in all_rows if r.status == "pending"),
                "paid": sum(1 for r in all_rows if r.status == "paid"),
                "waived": sum(1 for r in all_rows if r.status == "waived"),
            },
        }

    # --- A12 My Certificates ---
    def get_user_certificates(self, user_id: int) -> list[dict[str, Any]]:
        rows = list(
            self.db.scalars(
                select(Certificate)
                .where(Certificate.user_id == user_id)
                .order_by(Certificate.issued_on.desc(), Certificate.id.desc())
            ).all()
        )
        return [
            {
                "id": c.id,
                "certificate_no": c.certificate_no,
                "holder_name": c.holder_name,
                "source_type": c.source_type.title(),
                "program_title": c.program_title,
                "issued_on": c.issued_on.strftime("%d %b %Y") if c.issued_on else "",
                "status": c.status,
                "has_pdf": c.pdf_file_id is not None,
                "download_url": f"/dashboard/certificates/{c.id}/download",
            }
            for c in rows
        ]

    def get_user_certificate_for_download(self, certificate_id: int, user: User) -> Certificate:
        cert = self.db.scalar(select(Certificate).where(Certificate.id == certificate_id))
        if cert is None:
            raise NotFoundError("Certificate not found.")
        if cert.user_id != user.id and not user.has_role("super_admin"):
            raise NotFoundError("Certificate not found.")
        return cert

    def render_certificate_html(self, cert: Certificate, verify_base_url: str) -> str:
        """Render a standalone printable HTML certificate (autoescaped via html.escape)."""
        import html

        holder = html.escape(cert.holder_name)
        title = html.escape(cert.program_title)
        cert_no = html.escape(cert.certificate_no)
        issued = cert.issued_on.strftime("%d %B %Y") if cert.issued_on else ""
        status_label = html.escape(cert.status.upper())
        return (
            "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>Certificate {cert_no}</title>"
            "<style>"
            "body{font-family:Georgia,serif;background:#f8fafc;margin:0;padding:40px;color:#0f172a}"
            ".cert{max-width:820px;margin:0 auto;background:#fff;border:8px double #0f766e;"
            "padding:56px;text-align:center}"
            ".brand{font-family:sans-serif;letter-spacing:2px;color:#0f766e;font-weight:700}"
            "h1{font-size:34px;margin:20px 0 10px}.name{font-size:28px;font-weight:700;"
            "border-bottom:1px solid #cbd5e1;display:inline-block;padding:4px 24px;margin:16px 0}"
            ".meta{font-family:sans-serif;font-size:13px;color:#475569;margin-top:32px}"
            "</style></head><body><div class='cert'>"
            "<div class='brand'>CUREVITA RESEARCH</div>"
            "<h1>Certificate of Participation &amp; Achievement</h1>"
            "<p>This certifies that</p>"
            f"<div class='name'>{holder}</div>"
            "<p>has successfully completed / participated in</p>"
            f"<h2>{title}</h2>"
            f"<p class='meta'>Certificate No.: <strong>{cert_no}</strong> &middot; "
            f"Issued: <strong>{issued}</strong> &middot; Status: <strong>{status_label}</strong></p>"
            "</div></body></html>"
        )

    # --- A13 My Documents ---
    def get_user_documents(self, user_id: int) -> list[dict[str, Any]]:
        rows = list(
            self.db.scalars(
                select(UploadedFile)
                .where(
                    UploadedFile.uploaded_by == user_id,
                    UploadedFile.deleted_at.is_(None),
                )
                .order_by(UploadedFile.created_at.desc(), UploadedFile.id.desc())
            ).all()
        )
        return [
            {
                "id": f.id,
                "original_name": f.original_name,
                "purpose": f.purpose.replace("_", " ").title(),
                "mime_type": f.mime_type,
                "size_display": (
                    f"{f.size_bytes / (1024 * 1024):.2f} MB"
                    if f.size_bytes >= 1024 * 1024
                    else f"{max(1, round(f.size_bytes / 1024))} KB"
                ),
                "date_label": _fmt_date(f.created_at),
                "download_url": f"/dashboard/documents/{f.id}/download",
            }
            for f in rows
        ]

    # --- A14 Notifications & Email Preferences ---
    def get_user_notifications(self, user_id: int, *, unread_only: bool = False) -> dict[str, Any]:
        stmt = select(Notification).where(Notification.user_id == user_id)
        if unread_only:
            stmt = stmt.where(Notification.is_read.is_(False))
        stmt = stmt.order_by(Notification.created_at.desc(), Notification.id.desc())
        rows = list(self.db.scalars(stmt).all())

        unread_count = int(
            self.db.scalar(
                select(func.count(Notification.id)).where(
                    Notification.user_id == user_id, Notification.is_read.is_(False)
                )
            )
            or 0
        )
        prefs = self.db.scalar(
            select(NotificationPreference).where(NotificationPreference.user_id == user_id)
        )
        return {
            "items": [
                {
                    "id": n.id,
                    "title": n.title,
                    "body": n.body,
                    "link_url": n.link_url,
                    "is_read": n.is_read,
                    "date_label": _fmt_date(n.created_at),
                }
                for n in rows
            ],
            "unread_count": unread_count,
            "preferences": {
                "email_application_alerts": prefs.email_application_alerts if prefs else True,
                "email_event_alerts": prefs.email_event_alerts if prefs else True,
                "email_newsletter": prefs.email_newsletter if prefs else True,
            },
        }

    def mark_notification_read(self, notification_id: int, user_id: int) -> None:
        row = self.db.scalar(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        )
        if row is None:
            raise NotFoundError("Notification not found.")
        if not row.is_read:
            row.is_read = True
            row.read_at = datetime.now(UTC)
            self.db.commit()

    def mark_all_notifications_read(self, user_id: int) -> int:
        rows = list(
            self.db.scalars(
                select(Notification).where(
                    Notification.user_id == user_id,
                    Notification.is_read.is_(False),
                )
            ).all()
        )
        now = datetime.now(UTC)
        for r in rows:
            r.is_read = True
            r.read_at = now
        if rows:
            self.db.commit()
        return len(rows)

    def save_notification_preferences(
        self,
        user_id: int,
        *,
        email_application_alerts: bool,
        email_event_alerts: bool,
        email_newsletter: bool,
    ) -> NotificationPreference:
        prefs = self.db.scalar(
            select(NotificationPreference).where(NotificationPreference.user_id == user_id)
        )
        if prefs is None:
            prefs = NotificationPreference(
                user_id=user_id,
                email_application_alerts=email_application_alerts,
                email_event_alerts=email_event_alerts,
                email_newsletter=email_newsletter,
            )
            self.db.add(prefs)
        else:
            prefs.email_application_alerts = email_application_alerts
            prefs.email_event_alerts = email_event_alerts
            prefs.email_newsletter = email_newsletter
        self.db.commit()
        self.db.refresh(prefs)
        return prefs

    # --- A15 Support Tickets (create, reply, close) ---
    def list_user_tickets(self, user_id: int, *, status: str | None = None) -> list[dict[str, Any]]:
        stmt = select(SupportTicket).where(
            SupportTicket.user_id == user_id,
            SupportTicket.deleted_at.is_(None),
        )
        if status and status in ("open", "in_progress", "answered", "closed"):
            stmt = stmt.where(SupportTicket.status == status)
        stmt = stmt.order_by(SupportTicket.updated_at.desc(), SupportTicket.id.desc())
        rows = list(self.db.scalars(stmt).all())
        return [
            {
                "id": t.id,
                "reference_no": t.reference_no,
                "subject": t.subject,
                "category": t.category.title(),
                "priority": t.priority.title(),
                "status": t.status,
                "date_label": _fmt_date(t.created_at),
            }
            for t in rows
        ]

    def create_ticket(
        self,
        user: User,
        *,
        subject: str,
        category: str = "general",
        priority: str = "normal",
        body: str,
    ) -> SupportTicket:
        clean_subject = subject.strip()
        clean_body = body.strip()
        if len(clean_subject) < 3 or len(clean_body) < 5:
            raise BadRequestError("Subject (min 3 chars) and message (min 5 chars) are required.")
        valid_cats = ("general", "application", "event", "publishing", "payment", "technical")
        safe_cat = category if category in valid_cats else "general"
        safe_prio = priority if priority in ("low", "normal", "high") else "normal"

        year = datetime.now(UTC).year
        prefix = f"CRN-TKT-{year}-"
        cnt = int(
            self.db.scalar(
                select(func.count(SupportTicket.id)).where(
                    SupportTicket.reference_no.like(f"{prefix}%")
                )
            )
            or 0
        )
        ticket = SupportTicket(
            reference_no=f"{prefix}{cnt + 1:05d}",
            user_id=user.id,
            subject=clean_subject[:200],
            category=safe_cat,
            priority=safe_prio,
            status="open",
        )
        self.db.add(ticket)
        self.db.flush()
        self.db.add(
            SupportMessage(
                ticket_id=ticket.id,
                sender_id=user.id,
                is_staff_reply=False,
                body=clean_body,
            )
        )
        self.db.commit()
        self.db.refresh(ticket)
        return ticket

    def get_user_ticket_detail(self, ticket_id: int, user_id: int) -> dict[str, Any]:
        ticket = self.db.scalar(
            select(SupportTicket)
            .options(selectinload(SupportTicket.messages))
            .where(
                SupportTicket.id == ticket_id,
                SupportTicket.user_id == user_id,
                SupportTicket.deleted_at.is_(None),
            )
        )
        if ticket is None:
            raise NotFoundError("Support ticket not found.")
        return {
            "id": ticket.id,
            "reference_no": ticket.reference_no,
            "subject": ticket.subject,
            "category": ticket.category.title(),
            "priority": ticket.priority.title(),
            "status": ticket.status,
            "date_label": _fmt_date(ticket.created_at),
            "closed_label": _fmt_date(ticket.closed_at),
            "messages": [
                {
                    "body": m.body,
                    "is_staff_reply": m.is_staff_reply,
                    "date_label": _fmt_date(m.created_at),
                }
                for m in ticket.messages
            ],
        }

    def reply_to_ticket(self, ticket_id: int, user: User, body: str) -> None:
        ticket = self.db.scalar(
            select(SupportTicket).where(
                SupportTicket.id == ticket_id,
                SupportTicket.user_id == user.id,
                SupportTicket.deleted_at.is_(None),
            )
        )
        if ticket is None:
            raise NotFoundError("Support ticket not found.")
        if ticket.status == "closed":
            raise BadRequestError("Cannot reply to a closed ticket.")
        clean_body = body.strip()
        if len(clean_body) < 2:
            raise BadRequestError("Reply message cannot be empty.")
        self.db.add(
            SupportMessage(
                ticket_id=ticket.id,
                sender_id=user.id,
                is_staff_reply=False,
                body=clean_body,
            )
        )
        if ticket.status == "answered":
            ticket.status = "open"
        self.db.commit()

    def close_ticket(self, ticket_id: int, user_id: int) -> None:
        ticket = self.db.scalar(
            select(SupportTicket).where(
                SupportTicket.id == ticket_id,
                SupportTicket.user_id == user_id,
                SupportTicket.deleted_at.is_(None),
            )
        )
        if ticket is None:
            raise NotFoundError("Support ticket not found.")
        if ticket.status != "closed":
            ticket.status = "closed"
            ticket.closed_at = datetime.now(UTC)
            self.db.commit()

    # --- Event & Internship Registration Views ---
    def get_user_registrations(self, user_id: int) -> dict[str, list[dict[str, Any]]]:
        event_regs = list(
            self.db.scalars(
                select(EventRegistration)
                .options(selectinload(EventRegistration.event))
                .where(
                    EventRegistration.user_id == user_id,
                    EventRegistration.deleted_at.is_(None),
                )
                .order_by(EventRegistration.created_at.desc(), EventRegistration.id.desc())
            ).all()
        )
        prog_apps = list(
            self.db.scalars(
                select(ProgramApplication)
                .options(
                    selectinload(ProgramApplication.program),
                    selectinload(ProgramApplication.batch),
                )
                .where(
                    ProgramApplication.user_id == user_id,
                    ProgramApplication.deleted_at.is_(None),
                )
                .order_by(ProgramApplication.created_at.desc(), ProgramApplication.id.desc())
            ).all()
        )
        return {
            "event_registrations": [
                {
                    "reference_no": r.reference_no,
                    "event_title": r.event.title if r.event else "Event",
                    "event_url": f"/events/{r.event.slug}" if r.event else "/events",
                    "event_date": (
                        r.event.start_date.strftime("%d %b %Y")
                        if (r.event and r.event.start_date)
                        else "TBA"
                    ),
                    "ticket_type": r.ticket_type.title(),
                    "attendance_status": r.attendance_status,
                    "certificate_no": r.certificate_no,
                    "application_id": r.application_id,
                }
                for r in event_regs
            ],
            "program_applications": [
                {
                    "reference_no": p.reference_no,
                    "program_title": p.program.title if p.program else "Program",
                    "program_url": f"/programs/{p.program.slug}" if p.program else "/programs",
                    "program_type": (
                        p.program.program_type.upper()
                        if (p.program and p.program.program_type == "fdp")
                        else (p.program.program_type.title() if p.program else "")
                    ),
                    "batch_title": p.batch.title if p.batch else "—",
                    "is_eligible": p.is_eligible,
                    "status": p.status,
                    "application_id": p.application_id,
                    "date_label": _fmt_date(p.created_at),
                }
                for p in prog_apps
            ],
        }

    # --- Award Nomination Views ---
    def get_user_nominations(self, user_id: int) -> list[dict[str, Any]]:
        rows = list(
            self.db.scalars(
                select(Nomination)
                .options(selectinload(Nomination.award), selectinload(Nomination.category))
                .where(
                    Nomination.user_id == user_id,
                    Nomination.deleted_at.is_(None),
                )
                .order_by(Nomination.created_at.desc(), Nomination.id.desc())
            ).all()
        )
        return [
            {
                "id": n.id,
                "reference_no": n.reference_no,
                "award_title": n.award.title if n.award else "Award",
                "award_url": f"/awards/{n.award.slug}" if n.award else "/awards",
                "category_name": n.category.name if n.category else "General",
                "nominee_type": n.nominee_type.title(),
                "nominee_name": n.nominee_name,
                "nominee_email": n.nominee_email,
                "attachments_count": len(n.attachment_ids_json or []),
                "status": n.status,
                "application_id": n.application_id,
                "date_label": _fmt_date(n.created_at),
            }
            for n in rows
        ]
