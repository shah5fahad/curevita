"""Admin Publications service (ADM10): packages, publishing enquiries, book registrations."""

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.identity import User
from app.models.platform import UploadedFile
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


def _fmt_dt(dt: Any) -> str:
    if dt is None:
        return "—"
    return dt.strftime("%d %b %Y, %H:%M")


def _fmt_size(num_bytes: int | None) -> str:
    if not num_bytes or num_bytes <= 0:
        return "0 B"
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _serialize_admin_file(rec: UploadedFile, label: str) -> dict[str, Any]:
    return {
        "id": rec.id,
        "label": label,
        "original_name": rec.original_name,
        "mime_type": rec.mime_type,
        "size_label": _fmt_size(rec.size_bytes),
        "download_url": f"/admin/publications/files/{rec.id}/download",
    }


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

    def build_rich_view_context(
        self,
        *,
        enquiries: list[PublishingEnquiry],
        book_registrations: list[BookRegistration],
        packages: list[PublicationPackage],
    ) -> dict[str, Any]:
        file_ids: set[int] = set()
        for e in enquiries:
            for fid in e.file_ids_json or []:
                if isinstance(fid, int):
                    file_ids.add(fid)
        for r in book_registrations:
            if r.proposal_file_id is not None:
                file_ids.add(r.proposal_file_id)
            if r.payment_proof_file_id is not None:
                file_ids.add(r.payment_proof_file_id)
            for fid in r.attachment_ids_json or []:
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

        # Count references per package slug (across all active records in view)
        pkg_enq_counts: dict[str, int] = {}
        for e in enquiries:
            slug = str((e.services_json or {}).get("preferred_package") or "").strip().lower()
            if slug:
                pkg_enq_counts[slug] = pkg_enq_counts.get(slug, 0) + 1
        pkg_reg_counts: dict[str, int] = {}
        for r in book_registrations:
            slug = (r.package_slug or "").strip().lower()
            if slug:
                pkg_reg_counts[slug] = pkg_reg_counts.get(slug, 0) + 1

        enquiry_items: list[dict[str, Any]] = []
        for e in enquiries:
            applicant = dict(e.applicant_json or {})
            services_meta = dict(e.services_json or {})
            research = dict(e.research_json or {})
            additional = dict(e.additional_json or {})
            declaration = dict(e.declaration_json or {})
            raw_services = [
                str(s).strip()
                for s in (services_meta.get("selected_services") or [])
                if str(s).strip()
            ]
            docs: list[dict[str, Any]] = []
            seen: set[int] = set()
            for idx, fid in enumerate(e.file_ids_json or [], start=1):
                if isinstance(fid, int) and fid not in seen and fid in files_by_id:
                    seen.add(fid)
                    docs.append(
                        _serialize_admin_file(files_by_id[fid], f"Supporting Document #{idx}")
                    )
            enquiry_items.append(
                {
                    "id": e.id,
                    "reference_no": e.reference_no,
                    "title": str(research.get("working_title") or "Untitled Enquiry"),
                    "contact_email": e.contact_email,
                    "status": e.status,
                    "application_id": e.application_id,
                    "user_id": e.user_id,
                    "created_at_label": _fmt_dt(e.created_at),
                    "updated_at_label": _fmt_dt(e.updated_at),
                    "applicant": {
                        "full_name": str(applicant.get("full_name") or ""),
                        "email": str(applicant.get("email") or e.contact_email or ""),
                        "mobile": str(applicant.get("mobile") or ""),
                        "designation": str(applicant.get("designation") or ""),
                        "organization": str(applicant.get("organization") or ""),
                        "country": str(applicant.get("country") or ""),
                    },
                    "services": {
                        "selected_labels": [s.replace("-", " ").title() for s in raw_services],
                        "preferred_package": str(services_meta.get("preferred_package") or "")
                        .replace("-", " ")
                        .title(),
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
                    "declaration": {
                        "accepted": bool(declaration.get("accepted", False)),
                        "accepted_at": str(declaration.get("accepted_at") or ""),
                        "offline_fee_acknowledged": bool(
                            declaration.get("offline_fee_acknowledged", False)
                        ),
                    },
                    "documents": docs,
                }
            )

        book_reg_items: list[dict[str, Any]] = []
        for r in book_registrations:
            docs = []
            seen = set()
            if r.proposal_file_id is not None and r.proposal_file_id in files_by_id:
                seen.add(r.proposal_file_id)
                docs.append(
                    _serialize_admin_file(
                        files_by_id[r.proposal_file_id], "Proposal / Sample Chapter"
                    )
                )
            if r.payment_proof_file_id is not None and r.payment_proof_file_id in files_by_id:
                seen.add(r.payment_proof_file_id)
                docs.append(
                    _serialize_admin_file(files_by_id[r.payment_proof_file_id], "Payment Proof")
                )
            for idx, fid in enumerate(r.attachment_ids_json or [], start=1):
                if isinstance(fid, int) and fid not in seen and fid in files_by_id:
                    seen.add(fid)
                    docs.append(_serialize_admin_file(files_by_id[fid], f"Attachment #{idx}"))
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
                for a in (r.authors_json or [])
                if isinstance(a, dict)
            ]
            book_reg_items.append(
                {
                    "id": r.id,
                    "reference_no": r.reference_no,
                    "working_title": r.working_title,
                    "subtitle": r.subtitle,
                    "genre_subject": r.genre_subject,
                    "format": r.format.title(),
                    "estimated_pages": r.estimated_pages,
                    "language": r.language,
                    "package_label": r.package_slug.replace("-", " ").title()
                    if r.package_slug
                    else "",
                    "package_slug": r.package_slug,
                    "synopsis": r.synopsis,
                    "co_authors": r.co_authors,
                    "authors": authors,
                    "contact_email": r.contact_email,
                    "status": r.status,
                    "user_id": r.user_id,
                    "application_id": r.application_id,
                    "created_at_label": _fmt_dt(r.created_at),
                    "updated_at_label": _fmt_dt(r.updated_at),
                    "documents": docs,
                }
            )

        package_items = [
            {
                "id": p.id,
                "name": p.name,
                "slug": p.slug,
                "tagline": p.tagline,
                "price_amount": p.price_amount,
                "currency": p.currency,
                "price_display": (
                    f"{p.currency} {float(p.price_amount):,.2f}"
                    if p.price_amount is not None
                    else "Custom Quotation"
                ),
                "features": list(p.features_json or []),
                "is_featured": p.is_featured,
                "is_active": p.is_active,
                "sort_order": p.sort_order,
                "enquiries_count": pkg_enq_counts.get(p.slug.lower(), 0),
                "registrations_count": pkg_reg_counts.get(p.slug.lower(), 0),
                "created_at_label": _fmt_dt(p.created_at),
                "updated_at_label": _fmt_dt(p.updated_at),
            }
            for p in packages
        ]

        return {
            "enquiry_items": enquiry_items,
            "book_reg_items": book_reg_items,
            "package_items": package_items,
        }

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
