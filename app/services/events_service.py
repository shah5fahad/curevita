"""Business logic for Events, registrations (P58), submissions (P59–P61), gallery & certs."""

from typing import Any

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.sanitize import sanitize_html
from app.models.base import utcnow
from app.models.education import Certificate
from app.models.events import Event, EventRegistration, EventSubmission
from app.models.identity import User
from app.repositories.events import EventsRepository
from app.schemas.events import EventRegisterRequest, EventSubmissionCreate
from app.services.application_service import ApplicationService
from app.services.audit_service import AuditService
from app.services.file_service import FileService
from app.services.payment_service import PaymentService

VALID_ATTENDANCE = ("registered", "attended", "absent", "cancelled")


class EventsService:
    """Provides event discovery, P58–P61 workflows, P64 gallery, and ADM07 participant/cert ops."""

    def __init__(self, db: Session, app_settings: Settings | None = None) -> None:
        self.db = db
        self.settings = app_settings or settings
        self.repo = EventsRepository(db)
        self.audit = AuditService(db)

    def serialize_event(self, row: Event, *, include_details: bool = False) -> dict[str, Any]:
        fee_num = float(row.fee_amount) if (row.fee_amount is not None and not row.is_free) else 0.0
        data: dict[str, Any] = {
            "id": row.id,
            "slug": row.slug,
            "title": row.title,
            "event_type": row.event_type,
            "event_type_label": row.event_type.upper()
            if row.event_type == "fdp"
            else row.event_type.title(),
            "scope": row.scope,
            "scope_label": row.scope.title(),
            "mode": row.mode,
            "mode_label": row.mode.title(),
            "venue": row.venue,
            "summary": row.summary,
            "start_date": row.start_date.strftime("%d %b %Y") if row.start_date else "TBA",
            "end_date": row.end_date.strftime("%d %b %Y") if row.end_date else "",
            "registration_deadline": (
                row.registration_deadline.strftime("%d %b %Y") if row.registration_deadline else ""
            ),
            "abstract_deadline": (
                row.abstract_deadline.strftime("%d %b %Y") if row.abstract_deadline else ""
            ),
            "fee_amount": fee_num if fee_num > 0 else None,
            "fee_currency": row.fee_currency,
            "fee_note": row.fee_note,
            "is_free": row.is_free or fee_num <= 0,
            "status": row.status,
            "is_featured": row.is_featured,
            "url": f"/events/{row.slug}",
        }
        if include_details:
            data["description_html"] = sanitize_html(row.description_html)
            data["sessions"] = [
                {
                    "title": s.title,
                    "track": s.track,
                    "speaker_name": s.speaker_name,
                    "description": s.description,
                    "time_label": (
                        s.session_start.strftime("%d %b %Y, %H:%M UTC") if s.session_start else ""
                    ),
                }
                for s in row.sessions
            ]
            data["speakers"] = [
                {
                    "full_name": sp.full_name,
                    "role_label": sp.role_label,
                    "affiliation": sp.affiliation,
                    "bio": sp.bio,
                }
                for sp in row.speakers
            ]
            data["gallery_items"] = [
                {
                    "media_type": g.media_type,
                    "external_url": g.external_url,
                    "caption": g.caption,
                }
                for g in row.gallery_items
                if g.is_active
            ]
        return data

    def list_events(
        self,
        *,
        event_types: tuple[str, ...] | None = None,
        status: str | None = None,
        scope: str | None = None,
        q: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        rows = self.repo.list_public_events(
            event_types=event_types, status=status, scope=scope, q=q, limit=limit
        )
        return [self.serialize_event(r) for r in rows]

    def get_event_detail(self, slug: str) -> dict[str, Any] | None:
        row = self.repo.get_public_event_by_slug(slug)
        if row is None:
            return None
        return self.serialize_event(row, include_details=True)

    def register_for_event(
        self,
        event: Event,
        user: User,
        payload: EventRegisterRequest,
    ) -> EventRegistration:
        if event.status in ("past", "cancelled", "draft"):
            raise BadRequestError("Registration is closed for this event.")
        existing = self.repo.get_user_registration(event.id, user.id)
        if existing is not None:
            raise ConflictError(
                f"You are already registered for this event (Ref: {existing.reference_no})."
            )

        year = utcnow().year
        seq = self.repo.count_registrations_for_year(year) + 1
        ref_no = f"CRN-EVT-{year}-{seq:05d}"

        reg = EventRegistration(
            reference_no=ref_no,
            event_id=event.id,
            user_id=user.id,
            ticket_type=payload.ticket_type.strip() or "delegate",
            participant_name=payload.participant_name.strip() or user.full_name,
            participant_email=user.email.strip().lower(),
            organization=payload.organization.strip() or user.organization,
            attendance_status="registered",
        )
        self.db.add(reg)
        self.db.flush()

        unified = ApplicationService(self.db).create_application(
            form_key="event_registration",
            user_id=user.id,
            answers={
                "event_id": event.id,
                "event_title": event.title,
                "ticket_type": reg.ticket_type,
                "participant_name": reg.participant_name,
                "organization": reg.organization,
            },
            entity_type="event_registration",
            entity_id=reg.id,
            referral_code=payload.referral_code,
            status="submitted",
            note=f"Event registration {ref_no} submitted for {event.title}.",
            commit=False,
        )
        if unified is not None:
            reg.application_id = unified.id

        if not event.is_free and event.fee_amount is not None and event.fee_amount > 0:
            PaymentService(self.db).create_record(
                user_id=user.id,
                payable_type="event_registration",
                payable_id=reg.id,
                amount=event.fee_amount,
                currency=event.fee_currency,
                status="pending",
                payment_method_note="Offline bank/UPI (pending verification)",
                referral_code=payload.referral_code,
                commit=False,
            )

        self.db.commit()
        self.db.refresh(reg)
        return reg

    async def create_submission(
        self,
        event: Event,
        user: User,
        payload: EventSubmissionCreate,
        *,
        upload: UploadFile | None = None,
    ) -> EventSubmission:
        if event.status in ("cancelled", "draft"):
            raise BadRequestError("Submissions are closed for this event.")

        file_ids: list[int] = []
        if upload is not None and upload.filename:
            rec = await FileService(self.db, app_settings=self.settings).save_upload(
                upload,
                purpose="application",
                uploaded_by=user.id,
                is_public=False,
            )
            file_ids.append(rec.id)

        year = utcnow().year
        seq = self.repo.count_submissions_for_year(year) + 1
        ref_no = f"CRN-SUB-{year}-{seq:05d}"

        co_authors = [c.strip() for c in payload.co_authors.split(",") if c.strip()]
        keywords = [k.strip() for k in payload.keywords.split(",") if k.strip()]

        sub = EventSubmission(
            reference_no=ref_no,
            event_id=event.id,
            user_id=user.id,
            submission_type=payload.submission_type,
            title=payload.title.strip(),
            presenting_author=payload.presenting_author.strip(),
            co_authors_json=co_authors,
            track=payload.track.strip(),
            presentation_type=payload.presentation_type,
            abstract_text=payload.abstract_text.strip(),
            keywords_json=keywords,
            file_ids_json=file_ids,
            status="submitted",
        )
        self.db.add(sub)
        self.db.commit()
        self.db.refresh(sub)
        return sub

    def list_gallery(self) -> list[dict[str, Any]]:
        rows = self.repo.list_gallery_items()
        return [
            {
                "id": g.id,
                "media_type": g.media_type,
                "external_url": g.external_url,
                "caption": g.caption,
                "event_title": g.event.title if g.event else "General",
                "event_slug": g.event.slug if g.event else "",
            }
            for g in rows
        ]

    # --- ADM07 Participant Management & Event Certificates (P63) ---
    def update_attendance(
        self,
        registration_id: int,
        attendance_status: str,
        *,
        actor: User,
    ) -> EventRegistration:
        if attendance_status not in VALID_ATTENDANCE:
            raise BadRequestError("Invalid attendance status.")
        reg = self.db.scalar(
            select(EventRegistration).where(
                EventRegistration.id == registration_id,
                EventRegistration.deleted_at.is_(None),
            )
        )
        if reg is None:
            raise NotFoundError("Event registration not found.")
        reg.attendance_status = attendance_status
        self.audit.record(
            action="event.attendance_update",
            actor=actor,
            entity_type="event_registration",
            entity_id=reg.id,
            change_summary={"attendance_status": attendance_status},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(reg)
        return reg

    def issue_event_certificate(
        self,
        registration_id: int,
        *,
        actor: User,
    ) -> Certificate:
        reg = self.db.scalar(
            select(EventRegistration).where(
                EventRegistration.id == registration_id,
                EventRegistration.deleted_at.is_(None),
            )
        )
        if reg is None:
            raise NotFoundError("Event registration not found.")
        if reg.certificate_no:
            existing = self.db.scalar(
                select(Certificate).where(Certificate.certificate_no == reg.certificate_no)
            )
            if existing is not None:
                return existing

        event = self.repo.get_event_by_id(reg.event_id)
        if event is None:
            raise NotFoundError("Event not found.")

        year = utcnow().year
        prefix = f"CRN-CERT-{year}-"
        cnt = int(
            self.db.scalar(
                select(func.count(Certificate.id)).where(
                    Certificate.certificate_no.like(f"{prefix}%")
                )
            )
            or 0
        )
        cert_no = f"{prefix}{cnt + 1:06d}"

        cert = Certificate(
            certificate_no=cert_no,
            user_id=reg.user_id,
            holder_name=reg.participant_name or "Participant",
            source_type="event",
            source_id=event.id,
            program_title=event.title,
            issued_on=utcnow().date(),
            status="valid",
            issued_by=actor.id,
        )
        self.db.add(cert)
        reg.certificate_no = cert_no
        reg.attendance_status = "attended"
        self.audit.record(
            action="event.certificate_issue",
            actor=actor,
            entity_type="certificate",
            entity_id=None,
            change_summary={"certificate_no": cert_no, "registration_id": reg.id},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(cert)
        return cert
