"""Admin Publications service (ADM10): packages, publishing enquiries, book registrations."""

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.identity import User
from app.models.publishing import BookRegistration, PublicationPackage, PublishingEnquiry
from app.services.admin_crud import (
    PaginatedResult,
    apply_search,
    change_status_with_audit,
    paginate_query,
)
from app.services.audit_service import AuditService

VALID_PUB_ENQUIRY_STATUSES: tuple[str, ...] = (
    "new",
    "in_progress",
    "quoted",
    "resolved",
    "closed",
)
VALID_BOOK_REG_STATUSES: tuple[str, ...] = (
    "submitted",
    "under_review",
    "approved",
    "rejected",
    "completed",
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    return _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")[:120] or "package"


def _parse_price(raw: str | Decimal | float | None) -> Decimal | None:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    try:
        val = Decimal(str(raw).strip())
    except InvalidOperation as exc:
        raise BadRequestError("Package price must be a valid number.") from exc
    if val < 0:
        raise BadRequestError("Package price cannot be negative.")
    return val.quantize(Decimal("0.01"))


def _parse_features(raw: str | list[str]) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return [line.strip() for line in (raw or "").splitlines() if line.strip()]


class AdminPublicationsService:
    """Provides ADM10 management for packages, publishing enquiries, and book registrations."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    # --- Packages ---
    def list_packages(self) -> list[PublicationPackage]:
        stmt = (
            select(PublicationPackage)
            .where(PublicationPackage.deleted_at.is_(None))
            .order_by(PublicationPackage.sort_order, PublicationPackage.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def get_package(self, package_id: int) -> PublicationPackage:
        row = self.db.scalar(
            select(PublicationPackage).where(
                PublicationPackage.id == package_id, PublicationPackage.deleted_at.is_(None)
            )
        )
        if row is None:
            raise NotFoundError("Publication package not found.")
        return row

    def save_package(
        self,
        actor: User,
        *,
        package_id: int | None = None,
        name: str,
        slug: str = "",
        tagline: str = "",
        price_amount: str | Decimal | float | None = None,
        currency: str = "INR",
        features: str | list[str] = "",
        sort_order: int = 0,
        is_featured: bool = False,
        is_active: bool = True,
    ) -> PublicationPackage:
        clean_name = (name or "").strip()
        if len(clean_name) < 2:
            raise BadRequestError("Package name must be at least 2 characters.")
        clean_slug = _slugify(slug or clean_name)

        dup = select(PublicationPackage).where(PublicationPackage.slug == clean_slug)
        if package_id is not None:
            dup = dup.where(PublicationPackage.id != package_id)
        if self.db.scalar(dup) is not None:
            raise ConflictError(f"A package with slug '{clean_slug}' already exists.")

        parsed_price = _parse_price(price_amount)
        parsed_features = _parse_features(features)
        clean_curr = (currency or "INR").strip().upper()[:10] or "INR"

        if package_id is None:
            row = PublicationPackage(
                name=clean_name[:150],
                slug=clean_slug,
                tagline=tagline.strip()[:250],
                price_amount=parsed_price,
                currency=clean_curr,
                features_json=parsed_features,
                sort_order=sort_order,
                is_featured=is_featured,
                is_active=is_active,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.pub_package.create"
        else:
            row = self.get_package(package_id)
            row.name = clean_name[:150]
            row.slug = clean_slug
            row.tagline = tagline.strip()[:250]
            row.price_amount = parsed_price
            row.currency = clean_curr
            row.features_json = parsed_features
            row.sort_order = sort_order
            row.is_featured = is_featured
            row.is_active = is_active
            action = "admin.pub_package.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="publication_package",
            entity_id=row.id,
            change_summary={"slug": row.slug, "is_active": row.is_active},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_package(self, actor: User, package_id: int) -> None:
        row = self.get_package(package_id)
        row.soft_delete()
        self.audit.record(
            action="admin.pub_package.delete",
            actor=actor,
            entity_type="publication_package",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()

    # --- Publishing Enquiries ---
    def list_enquiries(
        self,
        *,
        q: str = "",
        status: str = "",
        page: int = 1,
        per_page: int = 25,
    ) -> PaginatedResult:
        stmt = select(PublishingEnquiry).where(PublishingEnquiry.deleted_at.is_(None))
        if status in VALID_PUB_ENQUIRY_STATUSES:
            stmt = stmt.where(PublishingEnquiry.status == status)
        stmt = apply_search(
            stmt, q, (PublishingEnquiry.reference_no, PublishingEnquiry.contact_email)
        )
        stmt = stmt.order_by(PublishingEnquiry.created_at.desc(), PublishingEnquiry.id.desc())
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def update_enquiry_status(self, actor: User, enquiry_id: int, status: str) -> PublishingEnquiry:
        row = self.db.scalar(
            select(PublishingEnquiry).where(
                PublishingEnquiry.id == enquiry_id, PublishingEnquiry.deleted_at.is_(None)
            )
        )
        if row is None:
            raise NotFoundError("Publishing enquiry not found.")
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_PUB_ENQUIRY_STATUSES,
            entity_type="publishing_enquiry",
            action="admin.publishing_enquiry.status",
            extra_summary={"reference_no": row.reference_no},
        )
        return row

    # --- Book Registrations ---
    def list_book_registrations(
        self,
        *,
        q: str = "",
        status: str = "",
        page: int = 1,
        per_page: int = 25,
    ) -> PaginatedResult:
        stmt = select(BookRegistration).where(BookRegistration.deleted_at.is_(None))
        if status in VALID_BOOK_REG_STATUSES:
            stmt = stmt.where(BookRegistration.status == status)
        stmt = apply_search(
            stmt,
            q,
            (
                BookRegistration.reference_no,
                BookRegistration.working_title,
                BookRegistration.contact_email,
            ),
        )
        stmt = stmt.order_by(BookRegistration.created_at.desc(), BookRegistration.id.desc())
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def update_book_reg_status(self, actor: User, reg_id: int, status: str) -> BookRegistration:
        row = self.db.scalar(
            select(BookRegistration).where(
                BookRegistration.id == reg_id, BookRegistration.deleted_at.is_(None)
            )
        )
        if row is None:
            raise NotFoundError("Book registration not found.")
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_BOOK_REG_STATUSES,
            entity_type="book_registration",
            action="admin.book_registration.status",
            extra_summary={"reference_no": row.reference_no},
        )
        return row

    @staticmethod
    def serialize_package(p: PublicationPackage) -> dict[str, Any]:
        return {
            "id": p.id,
            "slug": p.slug,
            "name": p.name,
            "tagline": p.tagline,
            "price_amount": float(p.price_amount) if p.price_amount is not None else None,
            "currency": p.currency,
            "features": p.features_json or [],
            "is_featured": p.is_featured,
            "is_active": p.is_active,
            "sort_order": p.sort_order,
        }
