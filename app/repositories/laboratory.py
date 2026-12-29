"""Data-access layer for R&D and Laboratory services, enquiries, and quotations."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.laboratory import LabEnquiry, LabService


class LaboratoryRepository:
    """Encapsulates SQLAlchemy queries for laboratory entities."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_services(
        self,
        *,
        category: str | None = None,
        q: str | None = None,
    ) -> list[LabService]:
        conditions = [LabService.is_active.is_(True), LabService.deleted_at.is_(None)]
        if category and category.strip():
            conditions.append(LabService.category == category.strip().lower())
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            conditions.append(
                or_(LabService.title.ilike(pattern), LabService.summary.ilike(pattern))
            )
        stmt = select(LabService).where(*conditions).order_by(LabService.sort_order, LabService.id)
        return list(self.db.scalars(stmt).all())

    def get_service_by_slug(self, slug: str) -> LabService | None:
        stmt = select(LabService).where(
            LabService.slug == slug.strip().lower(),
            LabService.is_active.is_(True),
            LabService.deleted_at.is_(None),
        )
        return self.db.scalar(stmt)

    def get_service_by_id(self, service_id: int) -> LabService | None:
        stmt = select(LabService).where(
            LabService.id == service_id,
            LabService.is_active.is_(True),
            LabService.deleted_at.is_(None),
        )
        return self.db.scalar(stmt)

    def count_enquiries_for_year(self, year: int) -> int:
        prefix = f"CRN-LAB-{year}-%"
        stmt = select(func.count(LabEnquiry.id)).where(LabEnquiry.reference_no.like(prefix))
        return int(self.db.scalar(stmt) or 0)

    def add_enquiry(self, enquiry: LabEnquiry) -> LabEnquiry:
        self.db.add(enquiry)
        self.db.flush()
        return enquiry

    def track_enquiry(self, reference_no: str, email: str) -> LabEnquiry | None:
        stmt = (
            select(LabEnquiry)
            .options(selectinload(LabEnquiry.service), selectinload(LabEnquiry.quotations))
            .where(
                func.upper(LabEnquiry.reference_no) == reference_no.strip().upper(),
                func.lower(LabEnquiry.email) == email.strip().lower(),
                LabEnquiry.deleted_at.is_(None),
            )
        )
        return self.db.scalar(stmt)

    def list_user_enquiries(self, user_id: int) -> list[LabEnquiry]:
        stmt = (
            select(LabEnquiry)
            .options(selectinload(LabEnquiry.service), selectinload(LabEnquiry.quotations))
            .where(LabEnquiry.user_id == user_id, LabEnquiry.deleted_at.is_(None))
            .order_by(LabEnquiry.id.desc())
        )
        return list(self.db.scalars(stmt).all())
