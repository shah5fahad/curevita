"""Admin Books & Authors service (ADM13): manual ISBN/DOI, purchase links, author links."""

import json
import re
from typing import Any

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.identity import User
from app.models.publishing import Author, Book, BookAuthor
from app.services.admin_crud import (
    PaginatedResult,
    apply_search,
    change_status_with_audit,
    paginate_query,
)
from app.services.audit_service import AuditService

VALID_BOOK_STATUSES: tuple[str, ...] = ("draft", "published")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str, fallback: str = "item") -> str:
    return _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")[:180] or fallback


def _parse_purchase_links(raw: str | list[dict[str, str]]) -> list[dict[str, str]]:
    if isinstance(raw, list):
        items = raw
    else:
        cleaned = (raw or "").strip()
        if not cleaned:
            return []
        try:
            loaded = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise BadRequestError("Purchase links must be valid JSON array.") from exc
        if not isinstance(loaded, list):
            raise BadRequestError("Purchase links JSON must be an array of {label, url} objects.")
        items = loaded

    out: list[dict[str, str]] = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        label = str(entry.get("label", "")).strip()[:80]
        url = str(entry.get("url", "")).strip()[:500]
        if not label or not url:
            continue
        if not (url.startswith("https://") or url.startswith("http://")):
            raise BadRequestError("Purchase link URLs must start with https:// or http://.")
        out.append({"label": label, "url": url})
    return out


class AdminBooksService:
    """Provides ADM13 CRUD for books (manual ISBN/DOI, purchase links) and authors."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    # --- Authors ---
    def list_authors(self, *, q: str = "") -> list[Author]:
        stmt = select(Author).where(Author.deleted_at.is_(None))
        stmt = apply_search(stmt, q, (Author.full_name, Author.organization, Author.orcid))
        stmt = stmt.order_by(Author.sort_order, Author.full_name.asc())
        return list(self.db.scalars(stmt).all())

    def get_author(self, author_id: int) -> Author:
        row = self.db.scalar(
            select(Author).where(Author.id == author_id, Author.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Author not found.")
        return row

    def save_author(
        self,
        actor: User,
        *,
        author_id: int | None = None,
        full_name: str,
        slug: str = "",
        designation: str = "",
        organization: str = "",
        bio: str = "",
        orcid: str = "",
        is_spotlight: bool = False,
        is_active: bool = True,
        sort_order: int = 0,
    ) -> Author:
        clean_name = (full_name or "").strip()
        if len(clean_name) < 2:
            raise BadRequestError("Author name must be at least 2 characters.")
        clean_slug = _slugify(slug or clean_name, fallback="author")[:150]
        dup = select(Author).where(Author.slug == clean_slug)
        if author_id is not None:
            dup = dup.where(Author.id != author_id)
        if self.db.scalar(dup) is not None:
            raise ConflictError(f"An author with slug '{clean_slug}' already exists.")

        if author_id is None:
            row = Author(
                full_name=clean_name[:150],
                slug=clean_slug,
                designation=designation.strip()[:150],
                organization=organization.strip()[:200],
                bio=bio.strip(),
                orcid=orcid.strip()[:50],
                is_spotlight=is_spotlight,
                is_active=is_active,
                sort_order=sort_order,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.author.create"
        else:
            row = self.get_author(author_id)
            row.full_name = clean_name[:150]
            row.slug = clean_slug
            row.designation = designation.strip()[:150]
            row.organization = organization.strip()[:200]
            row.bio = bio.strip()
            row.orcid = orcid.strip()[:50]
            row.is_spotlight = is_spotlight
            row.is_active = is_active
            row.sort_order = sort_order
            action = "admin.author.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="author",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_author(self, actor: User, author_id: int) -> None:
        row = self.get_author(author_id)
        row.soft_delete()
        self.audit.record(
            action="admin.author.delete",
            actor=actor,
            entity_type="author",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()

    # --- Books ---
    def list_books(
        self,
        *,
        q: str = "",
        status: str = "",
        page: int = 1,
        per_page: int = 25,
    ) -> PaginatedResult:
        stmt = (
            select(Book)
            .options(selectinload(Book.author_links).selectinload(BookAuthor.author))
            .where(Book.deleted_at.is_(None))
        )
        if status in VALID_BOOK_STATUSES:
            stmt = stmt.where(Book.status == status)
        stmt = apply_search(stmt, q, (Book.title, Book.isbn, Book.doi, Book.category))
        stmt = stmt.order_by(Book.is_featured.desc(), Book.id.desc())
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def get_book(self, book_id: int) -> Book:
        row = self.db.scalar(
            select(Book)
            .options(selectinload(Book.author_links).selectinload(BookAuthor.author))
            .where(Book.id == book_id, Book.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Book not found.")
        return row

    def save_book(
        self,
        actor: User,
        *,
        book_id: int | None = None,
        title: str,
        slug: str = "",
        category: str = "General",
        isbn: str = "",
        doi: str = "",
        publisher: str = "Curevita Research",
        publication_year: int | None = None,
        format_label: str = "Paperback / eBook",
        summary: str = "",
        price_display: str = "",
        purchase_links: str | list[dict[str, str]] = "[]",
        author_ids: list[int] | None = None,
        is_featured: bool = False,
        status: str = "published",
    ) -> Book:
        clean_title = (title or "").strip()
        if len(clean_title) < 2:
            raise BadRequestError("Book title must be at least 2 characters.")
        if status not in VALID_BOOK_STATUSES:
            raise BadRequestError("Invalid book status.")
        clean_slug = _slugify(slug or clean_title, fallback="book")
        parsed_links = _parse_purchase_links(purchase_links)

        dup = select(Book).where(Book.slug == clean_slug)
        if book_id is not None:
            dup = dup.where(Book.id != book_id)
        if self.db.scalar(dup) is not None:
            raise ConflictError(f"A book with slug '{clean_slug}' already exists.")

        if book_id is None:
            row = Book(
                title=clean_title[:250],
                slug=clean_slug,
                category=(category or "General").strip()[:80],
                isbn=isbn.strip()[:40],
                doi=doi.strip()[:120],
                publisher=(publisher or "Curevita Research").strip()[:180],
                publication_year=publication_year,
                format=(format_label or "Paperback / eBook").strip()[:60],
                summary=summary.strip(),
                price_display=price_display.strip()[:60],
                purchase_links_json=parsed_links,
                is_featured=is_featured,
                status=status,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.book.create"
        else:
            row = self.get_book(book_id)
            row.title = clean_title[:250]
            row.slug = clean_slug
            row.category = (category or "General").strip()[:80]
            row.isbn = isbn.strip()[:40]
            row.doi = doi.strip()[:120]
            row.publisher = (publisher or "Curevita Research").strip()[:180]
            row.publication_year = publication_year
            row.format = (format_label or "Paperback / eBook").strip()[:60]
            row.summary = summary.strip()
            row.price_display = price_display.strip()[:60]
            row.purchase_links_json = parsed_links
            row.is_featured = is_featured
            row.status = status
            action = "admin.book.update"

        if author_ids is not None:
            valid_ids = [
                aid
                for aid in author_ids
                if self.db.scalar(
                    select(Author.id).where(Author.id == aid, Author.deleted_at.is_(None))
                )
                is not None
            ]
            self.db.execute(delete(BookAuthor).where(BookAuthor.book_id == row.id))
            for order_idx, aid in enumerate(dict.fromkeys(valid_ids), start=1):
                self.db.execute(
                    insert(BookAuthor).values(book_id=row.id, author_id=aid, author_order=order_idx)
                )

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="book",
            entity_id=row.id,
            change_summary={"slug": row.slug, "isbn": row.isbn, "status": row.status},
            commit=False,
        )
        self.db.commit()
        return self.get_book(row.id)

    def set_book_status(self, actor: User, book_id: int, status: str) -> Book:
        row = self.get_book(book_id)
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_BOOK_STATUSES,
            entity_type="book",
            action="admin.book.status",
            extra_summary={"slug": row.slug},
        )
        return row

    def delete_book(self, actor: User, book_id: int) -> None:
        row = self.get_book(book_id)
        row.soft_delete()
        self.audit.record(
            action="admin.book.delete",
            actor=actor,
            entity_type="book",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()

    @staticmethod
    def serialize_book(b: Book) -> dict[str, Any]:
        return {
            "id": b.id,
            "slug": b.slug,
            "title": b.title,
            "category": b.category,
            "isbn": b.isbn,
            "doi": b.doi,
            "publisher": b.publisher,
            "publication_year": b.publication_year,
            "format": b.format,
            "price_display": b.price_display,
            "purchase_links": b.purchase_links_json or [],
            "authors": [
                {"id": lk.author.id, "full_name": lk.author.full_name}
                for lk in b.author_links
                if lk.author is not None
            ],
            "is_featured": b.is_featured,
            "status": b.status,
        }

    @staticmethod
    def serialize_author(a: Author) -> dict[str, Any]:
        return {
            "id": a.id,
            "slug": a.slug,
            "full_name": a.full_name,
            "designation": a.designation,
            "organization": a.organization,
            "orcid": a.orcid,
            "is_spotlight": a.is_spotlight,
            "is_active": a.is_active,
        }
