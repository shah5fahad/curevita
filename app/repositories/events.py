"""Data-access layer for Events, sessions, speakers, registrations, submissions, and gallery."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.events import (
    Event,
    EventRegistration,
    EventSubmission,
    GalleryItem,
)

PUBLIC_EVENT_STATUSES = ("upcoming", "ongoing", "past")


class EventsRepository:
    """Encapsulates SQLAlchemy queries for Phase 4 Events & Conferences."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_public_events(
        self,
        *,
        event_types: tuple[str, ...] | None = None,
        status: str | None = None,
        scope: str | None = None,
        q: str | None = None,
        limit: int = 50,
    ) -> list[Event]:
        stmt = select(Event).where(
            Event.status.in_(PUBLIC_EVENT_STATUSES),
            Event.deleted_at.is_(None),
        )
        if event_types:
            stmt = stmt.where(Event.event_type.in_(event_types))
        if status and status in PUBLIC_EVENT_STATUSES:
            stmt = stmt.where(Event.status == status)
        if scope and scope in ("national", "international"):
            stmt = stmt.where(Event.scope == scope)
        if q and q.strip():
            pat = f"%{q.strip()}%"
            stmt = stmt.where(or_(Event.title.ilike(pat), Event.summary.ilike(pat)))
        stmt = stmt.order_by(
            Event.is_featured.desc(), Event.start_date.asc(), Event.id.desc()
        ).limit(limit)
        return list(self.db.scalars(stmt).all())

    def get_public_event_by_slug(self, slug: str) -> Event | None:
        stmt = (
            select(Event)
            .options(
                selectinload(Event.sessions),
                selectinload(Event.speakers),
                selectinload(Event.gallery_items),
            )
            .where(
                Event.slug == slug.strip().lower(),
                Event.status.in_(PUBLIC_EVENT_STATUSES),
                Event.deleted_at.is_(None),
            )
        )
        return self.db.scalar(stmt)

    def get_event_by_id(self, event_id: int) -> Event | None:
        return self.db.scalar(select(Event).where(Event.id == event_id, Event.deleted_at.is_(None)))

    def list_all_events_admin(self) -> list[Event]:
        stmt = select(Event).where(Event.deleted_at.is_(None)).order_by(Event.start_date.desc())
        return list(self.db.scalars(stmt).all())

    def get_user_registration(self, event_id: int, user_id: int) -> EventRegistration | None:
        return self.db.scalar(
            select(EventRegistration).where(
                EventRegistration.event_id == event_id,
                EventRegistration.user_id == user_id,
                EventRegistration.deleted_at.is_(None),
            )
        )

    def count_registrations_for_year(self, year: int) -> int:
        prefix = f"CRN-EVT-{year}-"
        return int(
            self.db.scalar(
                select(func.count(EventRegistration.id)).where(
                    EventRegistration.reference_no.like(f"{prefix}%")
                )
            )
            or 0
        )

    def count_submissions_for_year(self, year: int) -> int:
        prefix = f"CRN-SUB-{year}-"
        return int(
            self.db.scalar(
                select(func.count(EventSubmission.id)).where(
                    EventSubmission.reference_no.like(f"{prefix}%")
                )
            )
            or 0
        )

    def list_event_registrations(self, event_id: int) -> list[EventRegistration]:
        stmt = (
            select(EventRegistration)
            .where(
                EventRegistration.event_id == event_id,
                EventRegistration.deleted_at.is_(None),
            )
            .order_by(EventRegistration.created_at.desc(), EventRegistration.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def list_event_submissions(self, event_id: int) -> list[EventSubmission]:
        stmt = (
            select(EventSubmission)
            .where(
                EventSubmission.event_id == event_id,
                EventSubmission.deleted_at.is_(None),
            )
            .order_by(EventSubmission.created_at.desc(), EventSubmission.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def list_user_registrations(self, user_id: int) -> list[EventRegistration]:
        stmt = (
            select(EventRegistration)
            .options(selectinload(EventRegistration.event))
            .where(
                EventRegistration.user_id == user_id,
                EventRegistration.deleted_at.is_(None),
            )
            .order_by(EventRegistration.created_at.desc())
        )
        return list(self.db.scalars(stmt).all())

    def list_user_submissions(self, user_id: int) -> list[EventSubmission]:
        stmt = (
            select(EventSubmission)
            .options(selectinload(EventSubmission.event))
            .where(
                EventSubmission.user_id == user_id,
                EventSubmission.deleted_at.is_(None),
            )
            .order_by(EventSubmission.created_at.desc())
        )
        return list(self.db.scalars(stmt).all())

    def list_gallery_items(self) -> list[GalleryItem]:
        stmt = (
            select(GalleryItem)
            .options(selectinload(GalleryItem.event))
            .where(GalleryItem.is_active.is_(True))
            .order_by(GalleryItem.sort_order, GalleryItem.id.desc())
        )
        return list(self.db.scalars(stmt).all())
