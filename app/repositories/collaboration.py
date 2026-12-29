"""Data-access layer for Collaboration and MoU enquiries."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.collaboration import CollaborationEnquiry


class CollaborationRepository:
    """Encapsulates SQLAlchemy queries for collaboration enquiries."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def count_for_year(self, year: int) -> int:
        prefix = f"CRN-COL-{year}-%"
        stmt = select(func.count(CollaborationEnquiry.id)).where(
            CollaborationEnquiry.reference_no.like(prefix)
        )
        return int(self.db.scalar(stmt) or 0)

    def add(self, enquiry: CollaborationEnquiry) -> CollaborationEnquiry:
        self.db.add(enquiry)
        self.db.flush()
        return enquiry

    def track(self, reference_no: str, email: str) -> CollaborationEnquiry | None:
        stmt = select(CollaborationEnquiry).where(
            func.upper(CollaborationEnquiry.reference_no) == reference_no.strip().upper(),
            func.lower(CollaborationEnquiry.email) == email.strip().lower(),
            CollaborationEnquiry.deleted_at.is_(None),
        )
        return self.db.scalar(stmt)
