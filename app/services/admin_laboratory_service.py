"""Admin Laboratory service (ADM09): lab services CRUD, enquiries review, and quotations."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.sanitize import sanitize_html
from app.models.base import utcnow
from app.models.identity import User
from app.models.laboratory import LabEnquiry, LabService, Quotation
from app.services.admin_crud import (
    PaginatedResult,
    apply_search,
    change_status_with_audit,
    paginate_query,
)
from app.services.audit_service import AuditService

VALID_LAB_CATEGORIES: tuple[str, ...] = (
    "rd",
    "biologics",
    "small_molecule",
    "drug_discovery",
    "advanced_analysis",
    "equipment_reagents",
)
VALID_ENQUIRY_STATUSES: tuple[str, ...] = ("new", "in_progress", "quoted", "resolved", "closed")

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    return _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")[:120] or "lab-service"


def _parse_date(raw: str | None) -> date | None:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError as exc:
        raise BadRequestError("Invalid validity date format (expected YYYY-MM-DD).") from exc


def _parse_amount(raw: str | Decimal | float) -> Decimal:
    try:
        val = Decimal(str(raw).strip())
    except InvalidOperation as exc:
        raise BadRequestError("Quotation amount must be a valid number.") from exc
    if val <= 0:
        raise BadRequestError("Quotation amount must be greater than zero.")
    return val.quantize(Decimal("0.01"))


class AdminLaboratoryService:
    """Provides ADM09 CRUD for lab services, enquiry tracking, and quotation issuance."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    # --- Lab Services ---
    def list_services(self, *, category: str = "", q: str = "") -> list[LabService]:
        stmt = select(LabService).where(LabService.deleted_at.is_(None))
        if category in VALID_LAB_CATEGORIES:
            stmt = stmt.where(LabService.category == category)
        stmt = apply_search(stmt, q, (LabService.title, LabService.slug, LabService.summary))
        stmt = stmt.order_by(LabService.sort_order, LabService.id.desc())
        return list(self.db.scalars(stmt).all())

    def get_service(self, service_id: int) -> LabService:
        row = self.db.scalar(
            select(LabService).where(LabService.id == service_id, LabService.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Laboratory service not found.")
        return row

    def save_service(
        self,
        actor: User,
        *,
        service_id: int | None = None,
        category: str,
        title: str,
        slug: str = "",
        summary: str = "",
        specs_html: str = "",
        sample_info: str = "",
        sort_order: int = 0,
        is_active: bool = True,
    ) -> LabService:
        if category not in VALID_LAB_CATEGORIES:
            raise BadRequestError("Invalid laboratory category.")
        clean_title = (title or "").strip()
        if len(clean_title) < 3:
            raise BadRequestError("Service title must be at least 3 characters.")
        clean_slug = _slugify(slug or clean_title)

        dup = select(LabService).where(LabService.slug == clean_slug)
        if service_id is not None:
            dup = dup.where(LabService.id != service_id)
        if self.db.scalar(dup) is not None:
            raise ConflictError(f"A lab service with slug '{clean_slug}' already exists.")

        sanitized_specs = sanitize_html(specs_html or "")
        if service_id is None:
            row = LabService(
                category=category,
                slug=clean_slug,
                title=clean_title[:200],
                summary=summary.strip(),
                specs_html=sanitized_specs,
                sample_info=sample_info.strip(),
                sort_order=sort_order,
                is_active=is_active,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.lab_service.create"
        else:
            row = self.get_service(service_id)
            row.category = category
            row.slug = clean_slug
            row.title = clean_title[:200]
            row.summary = summary.strip()
            row.specs_html = sanitized_specs
            row.sample_info = sample_info.strip()
            row.sort_order = sort_order
            row.is_active = is_active
            action = "admin.lab_service.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="lab_service",
            entity_id=row.id,
            change_summary={"slug": row.slug, "category": row.category},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_service(self, actor: User, service_id: int) -> None:
        row = self.get_service(service_id)
        row.soft_delete()
        self.audit.record(
            action="admin.lab_service.delete",
            actor=actor,
            entity_type="lab_service",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()

    # --- Enquiries & Quotations ---
    def list_enquiries(
        self,
        *,
        q: str = "",
        status: str = "",
        page: int = 1,
        per_page: int = 25,
    ) -> PaginatedResult:
        stmt = (
            select(LabEnquiry)
            .options(selectinload(LabEnquiry.service), selectinload(LabEnquiry.quotations))
            .where(LabEnquiry.deleted_at.is_(None))
        )
        if status in VALID_ENQUIRY_STATUSES:
            stmt = stmt.where(LabEnquiry.status == status)
        stmt = apply_search(
            stmt,
            q,
            (
                LabEnquiry.reference_no,
                LabEnquiry.full_name,
                LabEnquiry.email,
                LabEnquiry.organization,
            ),
        )
        stmt = stmt.order_by(LabEnquiry.created_at.desc(), LabEnquiry.id.desc())
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def get_enquiry(self, enquiry_id: int) -> LabEnquiry:
        row = self.db.scalar(
            select(LabEnquiry)
            .options(selectinload(LabEnquiry.service), selectinload(LabEnquiry.quotations))
            .where(LabEnquiry.id == enquiry_id, LabEnquiry.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Laboratory enquiry not found.")
        return row

    def update_enquiry_status(self, actor: User, enquiry_id: int, status: str) -> LabEnquiry:
        row = self.get_enquiry(enquiry_id)
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_ENQUIRY_STATUSES,
            entity_type="lab_enquiry",
            action="admin.lab_enquiry.status",
            extra_summary={"reference_no": row.reference_no},
        )
        return row

    def issue_quotation(
        self,
        actor: User,
        enquiry_id: int,
        *,
        amount: str | Decimal | float,
        currency: str = "INR",
        validity_date: str | None = None,
        notes: str = "",
    ) -> Quotation:
        enquiry = self.get_enquiry(enquiry_id)
        parsed_amount = _parse_amount(amount)
        clean_curr = (currency or "INR").strip().upper()[:10] or "INR"

        year = utcnow().year
        prefix = f"CRN-QT-{year}-"
        cnt = int(
            self.db.scalar(
                select(func.count(Quotation.id)).where(Quotation.quote_no.like(f"{prefix}%"))
            )
            or 0
        )
        quote_no = f"{prefix}{cnt + 1:05d}"

        qt = Quotation(
            enquiry_id=enquiry.id,
            quote_no=quote_no,
            amount=parsed_amount,
            currency=clean_curr,
            validity_date=_parse_date(validity_date),
            notes=(notes or "").strip(),
            issued_by=actor.id,
        )
        self.db.add(qt)
        enquiry.status = "quoted"
        self.db.flush()
        self.audit.record(
            action="admin.quotation.issue",
            actor=actor,
            entity_type="quotation",
            entity_id=qt.id,
            change_summary={
                "quote_no": qt.quote_no,
                "enquiry_id": enquiry.id,
                "amount": str(parsed_amount),
                "currency": clean_curr,
            },
            commit=False,
        )
        self.db.commit()
        self.db.refresh(qt)
        return qt

    @staticmethod
    def serialize_service(s: LabService) -> dict[str, Any]:
        return {
            "id": s.id,
            "category": s.category,
            "slug": s.slug,
            "title": s.title,
            "summary": s.summary,
            "is_active": s.is_active,
            "sort_order": s.sort_order,
        }
