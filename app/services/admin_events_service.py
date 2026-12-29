"""Admin Events service (ADM07): events CRUD, speakers, sessions, submissions & exports."""

import re
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.sanitize import sanitize_html
from app.models.events import Event, EventRegistration, EventSession, EventSubmission, Speaker
from app.models.identity import User
from app.services.admin_crud import (
    PaginatedResult,
    apply_search,
    change_status_with_audit,
    paginate_query,
)
from app.services.audit_service import AuditService
from app.services.events_service import EventsService

VALID_EVENT_TYPES: tuple[str, ...] = ("conference", "workshop", "webinar", "seminar", "fdp")
VALID_EVENT_SCOPES: tuple[str, ...] = ("national", "international")
VALID_EVENT_MODES: tuple[str, ...] = ("onsite", "online", "hybrid")
VALID_EVENT_STATUSES: tuple[str, ...] = ("draft", "upcoming", "ongoing", "past", "cancelled")
VALID_SUBMISSION_STATUSES: tuple[str, ...] = (
    "submitted",
    "under_review",
    "accepted",
    "rejected",
    "revision_requested",
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    return _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")[:160] or "event"


def _parse_dt(raw: str | None) -> datetime | None:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError as exc:
        raise BadRequestError("Invalid date/time format.") from exc
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _parse_date(raw: str | None) -> date | None:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError as exc:
        raise BadRequestError("Invalid date format (expected YYYY-MM-DD).") from exc


def _parse_fee(raw: str | Decimal | float | None) -> Decimal | None:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    try:
        val = Decimal(str(raw).strip())
    except InvalidOperation as exc:
        raise BadRequestError("Fee amount must be a valid number.") from exc
    if val < 0:
        raise BadRequestError("Fee amount cannot be negative.")
    return val.quantize(Decimal("0.01"))


class AdminEventsService:
    """Provides ADM07 CRUD and operational workflows for events, speakers, and submissions."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.events_svc = EventsService(db)
        self.audit = AuditService(db)

    def list_events(
        self,
        *,
        q: str = "",
        event_type: str = "",
        status: str = "",
        page: int = 1,
        per_page: int = 20,
    ) -> PaginatedResult:
        stmt = select(Event).where(Event.deleted_at.is_(None))
        if event_type in VALID_EVENT_TYPES:
            stmt = stmt.where(Event.event_type == event_type)
        if status in VALID_EVENT_STATUSES:
            stmt = stmt.where(Event.status == status)
        stmt = apply_search(stmt, q, (Event.title, Event.slug, Event.venue))
        stmt = stmt.order_by(Event.start_date.desc(), Event.id.desc())
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def get_event_full(self, event_id: int) -> Event:
        row = self.db.scalar(
            select(Event)
            .options(
                selectinload(Event.sessions),
                selectinload(Event.speakers),
                selectinload(Event.gallery_items),
            )
            .where(Event.id == event_id, Event.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Event not found.")
        return row

    def save_event(
        self,
        actor: User,
        *,
        event_id: int | None = None,
        title: str,
        slug: str = "",
        event_type: str = "conference",
        scope: str = "national",
        mode: str = "hybrid",
        venue: str = "",
        summary: str = "",
        description_html: str = "",
        start_date: str | None = None,
        end_date: str | None = None,
        registration_deadline: str | None = None,
        abstract_deadline: str | None = None,
        fee_amount: str | Decimal | float | None = None,
        fee_currency: str = "INR",
        fee_note: str = "",
        is_free: bool = False,
        status: str = "upcoming",
        is_featured: bool = False,
    ) -> Event:
        clean_title = (title or "").strip()
        if len(clean_title) < 3:
            raise BadRequestError("Event title must be at least 3 characters.")
        if event_type not in VALID_EVENT_TYPES:
            raise BadRequestError("Invalid event type.")
        if scope not in VALID_EVENT_SCOPES:
            raise BadRequestError("Invalid event scope.")
        if mode not in VALID_EVENT_MODES:
            raise BadRequestError("Invalid event mode.")
        if status not in VALID_EVENT_STATUSES:
            raise BadRequestError("Invalid event status.")

        clean_slug = _slugify(slug or clean_title)
        dup_stmt = select(Event).where(Event.slug == clean_slug)
        if event_id is not None:
            dup_stmt = dup_stmt.where(Event.id != event_id)
        if self.db.scalar(dup_stmt) is not None:
            raise ConflictError(f"An event with slug '{clean_slug}' already exists.")

        parsed_start = _parse_dt(start_date)
        parsed_end = _parse_dt(end_date)
        if parsed_start and parsed_end and parsed_end < parsed_start:
            raise BadRequestError("End date/time cannot be before start date/time.")

        parsed_fee = _parse_fee(fee_amount)
        sanitized_desc = sanitize_html(description_html or "")
        clean_curr = (fee_currency or "INR").strip().upper()[:10] or "INR"

        if event_id is None:
            row = Event(
                title=clean_title[:220],
                slug=clean_slug,
                event_type=event_type,
                scope=scope,
                mode=mode,
                venue=venue.strip()[:220],
                summary=summary.strip(),
                description_html=sanitized_desc,
                start_date=parsed_start,
                end_date=parsed_end,
                registration_deadline=_parse_date(registration_deadline),
                abstract_deadline=_parse_date(abstract_deadline),
                fee_amount=None if is_free else parsed_fee,
                fee_currency=clean_curr,
                fee_note=fee_note.strip()[:255],
                is_free=is_free or parsed_fee is None or parsed_fee == 0,
                status=status,
                is_featured=is_featured,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.event.create"
        else:
            row = self.get_event_full(event_id)
            row.title = clean_title[:220]
            row.slug = clean_slug
            row.event_type = event_type
            row.scope = scope
            row.mode = mode
            row.venue = venue.strip()[:220]
            row.summary = summary.strip()
            row.description_html = sanitized_desc
            row.start_date = parsed_start
            row.end_date = parsed_end
            row.registration_deadline = _parse_date(registration_deadline)
            row.abstract_deadline = _parse_date(abstract_deadline)
            row.fee_amount = None if is_free else parsed_fee
            row.fee_currency = clean_curr
            row.fee_note = fee_note.strip()[:255]
            row.is_free = is_free or parsed_fee is None or parsed_fee == 0
            row.status = status
            row.is_featured = is_featured
            action = "admin.event.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="event",
            entity_id=row.id,
            change_summary={"slug": row.slug, "status": row.status},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def set_event_status(self, actor: User, event_id: int, status: str) -> Event:
        row = self.get_event_full(event_id)
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_EVENT_STATUSES,
            entity_type="event",
            action="admin.event.status",
            extra_summary={"slug": row.slug},
        )
        return row

    def delete_event(self, actor: User, event_id: int) -> None:
        row = self.get_event_full(event_id)
        row.soft_delete()
        self.audit.record(
            action="admin.event.delete",
            actor=actor,
            entity_type="event",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()

    # --- Speakers ---
    def add_speaker(
        self,
        actor: User,
        *,
        event_id: int,
        full_name: str,
        role_label: str = "Speaker",
        affiliation: str = "",
        bio: str = "",
        sort_order: int = 0,
    ) -> Speaker:
        self.get_event_full(event_id)
        clean_name = (full_name or "").strip()
        if len(clean_name) < 2:
            raise BadRequestError("Speaker name must be at least 2 characters.")
        sp = Speaker(
            event_id=event_id,
            full_name=clean_name[:150],
            role_label=(role_label or "Speaker").strip()[:100],
            affiliation=(affiliation or "").strip()[:200],
            bio=(bio or "").strip(),
            sort_order=sort_order,
        )
        self.db.add(sp)
        self.db.flush()
        self.audit.record(
            action="admin.event.speaker_create",
            actor=actor,
            entity_type="speaker",
            entity_id=sp.id,
            change_summary={"event_id": event_id, "full_name": sp.full_name},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(sp)
        return sp

    def delete_speaker(self, actor: User, speaker_id: int) -> Speaker:
        sp = self.db.scalar(select(Speaker).where(Speaker.id == speaker_id))
        if sp is None:
            raise NotFoundError("Speaker not found.")
        self.audit.record(
            action="admin.event.speaker_delete",
            actor=actor,
            entity_type="speaker",
            entity_id=sp.id,
            change_summary={"event_id": sp.event_id, "full_name": sp.full_name},
            commit=False,
        )
        self.db.delete(sp)
        self.db.commit()
        return sp

    # --- Sessions ---
    def add_session(
        self,
        actor: User,
        *,
        event_id: int,
        title: str,
        track: str = "",
        speaker_name: str = "",
        session_start: str | None = None,
        sort_order: int = 0,
    ) -> EventSession:
        self.get_event_full(event_id)
        clean_title = (title or "").strip()
        if len(clean_title) < 2:
            raise BadRequestError("Session title must be at least 2 characters.")
        row = EventSession(
            event_id=event_id,
            title=clean_title[:200],
            track=(track or "").strip()[:100],
            speaker_name=(speaker_name or "").strip()[:150],
            session_start=_parse_dt(session_start),
            sort_order=sort_order,
        )
        self.db.add(row)
        self.db.flush()
        self.audit.record(
            action="admin.event.session_create",
            actor=actor,
            entity_type="event_session",
            entity_id=row.id,
            change_summary={"event_id": event_id, "title": row.title},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_session(self, actor: User, session_id: int) -> EventSession:
        row = self.db.scalar(select(EventSession).where(EventSession.id == session_id))
        if row is None:
            raise NotFoundError("Session not found.")
        self.audit.record(
            action="admin.event.session_delete",
            actor=actor,
            entity_type="event_session",
            entity_id=row.id,
            change_summary={"event_id": row.event_id, "title": row.title},
            commit=False,
        )
        self.db.delete(row)
        self.db.commit()
        return row

    # --- Submissions review & bulk certificates ---
    def update_submission_status(
        self, actor: User, submission_id: int, status: str
    ) -> EventSubmission:
        row = self.db.scalar(
            select(EventSubmission).where(
                EventSubmission.id == submission_id, EventSubmission.deleted_at.is_(None)
            )
        )
        if row is None:
            raise NotFoundError("Event submission not found.")
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_SUBMISSION_STATUSES,
            entity_type="event_submission",
            action="admin.event.submission_status",
            extra_summary={"reference_no": row.reference_no},
        )
        return row

    def issue_bulk_certificates(self, actor: User, event_id: int) -> int:
        self.get_event_full(event_id)
        regs = self.events_svc.repo.list_event_registrations(event_id)
        issued = 0
        for reg in regs:
            if reg.attendance_status == "attended" and not reg.certificate_no:
                self.events_svc.issue_event_certificate(reg.id, actor=actor)
                issued += 1
        return issued

    def list_registration_rows(self, event_id: int) -> list[EventRegistration]:
        self.get_event_full(event_id)
        return self.events_svc.repo.list_event_registrations(event_id)

    def list_submission_rows(self, event_id: int) -> list[EventSubmission]:
        self.get_event_full(event_id)
        return self.events_svc.repo.list_event_submissions(event_id)

    @staticmethod
    def serialize_event(ev: Event) -> dict[str, Any]:
        return {
            "id": ev.id,
            "slug": ev.slug,
            "title": ev.title,
            "event_type": ev.event_type,
            "scope": ev.scope,
            "mode": ev.mode,
            "venue": ev.venue,
            "status": ev.status,
            "is_free": ev.is_free,
            "fee_amount": float(ev.fee_amount) if ev.fee_amount is not None else None,
            "fee_currency": ev.fee_currency,
            "is_featured": ev.is_featured,
            "start_date": ev.start_date.isoformat() if ev.start_date else None,
            "end_date": ev.end_date.isoformat() if ev.end_date else None,
        }
