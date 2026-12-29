"""Data-access layer for Writing & Publishing services, packages, authors, and submissions."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.publishing import (
    Author,
    Book,
    BookAuthor,
    BookRegistration,
    PublicationPackage,
    PublicationService,
    PublishingEnquiry,
)


class PublishingRepository:
    """Encapsulates SQLAlchemy queries for Phase 3 Writing & Publishing entities."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_active_services(self, *, category: str | None = None) -> list[PublicationService]:
        stmt = select(PublicationService).where(
            PublicationService.is_active.is_(True),
            PublicationService.deleted_at.is_(None),
        )
        if category:
            stmt = stmt.where(PublicationService.category == category.strip().lower())
        stmt = stmt.order_by(PublicationService.sort_order, PublicationService.id)
        return list(self.db.scalars(stmt).all())

    def get_service_by_slug(self, slug: str) -> PublicationService | None:
        return self.db.scalar(
            select(PublicationService).where(
                PublicationService.slug == slug.strip().lower(),
                PublicationService.is_active.is_(True),
                PublicationService.deleted_at.is_(None),
            )
        )

    def list_active_packages(self) -> list[PublicationPackage]:
        stmt = (
            select(PublicationPackage)
            .where(
                PublicationPackage.is_active.is_(True),
                PublicationPackage.deleted_at.is_(None),
            )
            .order_by(PublicationPackage.sort_order, PublicationPackage.id)
        )
        return list(self.db.scalars(stmt).all())

    def list_authors(self, *, spotlight_only: bool = False) -> list[Author]:
        stmt = select(Author).where(Author.is_active.is_(True), Author.deleted_at.is_(None))
        if spotlight_only:
            stmt = stmt.where(Author.is_spotlight.is_(True))
        stmt = stmt.order_by(Author.is_spotlight.desc(), Author.sort_order, Author.full_name)
        return list(self.db.scalars(stmt).all())

    def next_enquiry_sequence(self, year: int) -> int:
        prefix = f"CRN-PUB-{year}-"
        cnt = int(
            self.db.scalar(
                select(func.count(PublishingEnquiry.id)).where(
                    PublishingEnquiry.reference_no.like(f"{prefix}%")
                )
            )
            or 0
        )
        return cnt + 1

    def add_enquiry(self, row: PublishingEnquiry) -> PublishingEnquiry:
        self.db.add(row)
        self.db.flush()
        return row

    def get_enquiry_by_ref_and_email(self, ref: str, email: str) -> PublishingEnquiry | None:
        return self.db.scalar(
            select(PublishingEnquiry).where(
                PublishingEnquiry.reference_no == ref.strip().upper(),
                PublishingEnquiry.contact_email == email.strip().lower(),
                PublishingEnquiry.deleted_at.is_(None),
            )
        )

    def list_user_enquiries(self, user_id: int) -> list[PublishingEnquiry]:
        stmt = (
            select(PublishingEnquiry)
            .where(
                PublishingEnquiry.user_id == user_id,
                PublishingEnquiry.deleted_at.is_(None),
            )
            .order_by(PublishingEnquiry.created_at.desc(), PublishingEnquiry.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def next_registration_sequence(self, year: int) -> int:
        prefix = f"CRN-BKR-{year}-"
        cnt = int(
            self.db.scalar(
                select(func.count(BookRegistration.id)).where(
                    BookRegistration.reference_no.like(f"{prefix}%")
                )
            )
            or 0
        )
        return cnt + 1

    def add_book_registration(self, row: BookRegistration) -> BookRegistration:
        self.db.add(row)
        self.db.flush()
        return row

    def get_registration_by_ref_and_email(self, ref: str, email: str) -> BookRegistration | None:
        return self.db.scalar(
            select(BookRegistration).where(
                BookRegistration.reference_no == ref.strip().upper(),
                BookRegistration.contact_email == email.strip().lower(),
                BookRegistration.deleted_at.is_(None),
            )
        )

    def list_user_book_registrations(self, user_id: int) -> list[BookRegistration]:
        stmt = (
            select(BookRegistration)
            .where(
                BookRegistration.user_id == user_id,
                BookRegistration.deleted_at.is_(None),
            )
            .order_by(BookRegistration.created_at.desc(), BookRegistration.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    # --- Published Books Catalog (P53) ---
    def list_published_books(
        self,
        *,
        category: str | None = None,
        year: int | None = None,
        q: str | None = None,
        featured: bool | None = None,
        limit: int = 100,
    ) -> list[Book]:
        stmt = (
            select(Book)
            .options(selectinload(Book.author_links).selectinload(BookAuthor.author))
            .where(Book.status == "published", Book.deleted_at.is_(None))
        )
        if category and category.strip():
            stmt = stmt.where(Book.category == category.strip())
        if year is not None:
            stmt = stmt.where(Book.publication_year == year)
        if featured is not None:
            stmt = stmt.where(Book.is_featured.is_(featured))
        if q and q.strip():
            pat = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Book.title.ilike(pat),
                    Book.summary.ilike(pat),
                    Book.isbn.ilike(pat),
                    Book.doi.ilike(pat),
                )
            )
        stmt = stmt.order_by(
            Book.is_featured.desc(), Book.publication_year.desc(), Book.id.desc()
        ).limit(limit)
        return list(self.db.scalars(stmt).all())

    def get_published_book_by_slug(self, slug: str) -> Book | None:
        stmt = (
            select(Book)
            .options(selectinload(Book.author_links).selectinload(BookAuthor.author))
            .where(
                Book.slug == slug.strip().lower(),
                Book.status == "published",
                Book.deleted_at.is_(None),
            )
        )
        return self.db.scalar(stmt)

    def list_book_categories(self) -> list[str]:
        stmt = (
            select(Book.category)
            .where(Book.status == "published", Book.deleted_at.is_(None))
            .distinct()
            .order_by(Book.category)
        )
        return [str(c) for c in self.db.scalars(stmt).all() if c]
