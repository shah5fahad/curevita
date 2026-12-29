"""Business logic for Writing & Publishing services, packages, authors, enquiries & books."""

from typing import Any

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.exceptions import BadRequestError
from app.core.sanitize import sanitize_html
from app.models.base import utcnow
from app.models.identity import User
from app.models.publishing import (
    Author,
    Book,
    BookRegistration,
    PublicationPackage,
    PublicationService,
    PublishingEnquiry,
)
from app.repositories.publishing import PublishingRepository
from app.schemas.publishing import BookRegistrationCreate, PublishingEnquiryCreate
from app.services.file_service import FileService

BOOK_FORMAT_OPTIONS: list[dict[str, str]] = [
    {"value": "paperback", "label": "Paperback (Print)"},
    {"value": "hardcover", "label": "Hardcover (Print)"},
    {"value": "ebook", "label": "eBook (PDF / EPUB)"},
    {"value": "audiobook", "label": "Audio Book"},
    {"value": "multiformat", "label": "Multiformat (Print + eBook + Audio)"},
]


def _format_price(amount: Any, currency: str) -> str:
    if amount is None:
        return "Custom Quotation"
    return f"{currency} {float(amount):,.0f}"


class PublishingService:
    """Provides service catalog, packages, author spotlight, P42 enquiries, and P43 books."""

    def __init__(self, db: Session, app_settings: Settings | None = None) -> None:
        self.db = db
        self.settings = app_settings or settings
        self.repo = PublishingRepository(db)

    def serialize_service(
        self, row: PublicationService, *, include_details: bool = False
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": row.id,
            "slug": row.slug,
            "title": row.title,
            "category": row.category,
            "category_label": row.category.replace("_", " ").title(),
            "summary": row.summary,
            "turnaround_text": row.turnaround_text,
            "url": f"/publishing/{row.slug}",
        }
        if include_details:
            data["details_html"] = sanitize_html(row.details_html)
        return data

    def serialize_package(self, row: PublicationPackage) -> dict[str, Any]:
        return {
            "id": row.id,
            "slug": row.slug,
            "name": row.name,
            "tagline": row.tagline,
            "price_amount": float(row.price_amount) if row.price_amount is not None else None,
            "currency": row.currency,
            "price_display": _format_price(row.price_amount, row.currency),
            "features": list(row.features_json or []),
            "is_featured": row.is_featured,
            "payment_note": "Informational fee only — collected offline after quotation approval.",
        }

    def serialize_author(self, row: Author) -> dict[str, Any]:
        return {
            "id": row.id,
            "slug": row.slug,
            "full_name": row.full_name,
            "designation": row.designation,
            "organization": row.organization,
            "bio": row.bio,
            "orcid": row.orcid,
            "books_count": row.books_count,
            "is_spotlight": row.is_spotlight,
        }

    def list_services(self, *, category: str | None = None) -> list[dict[str, Any]]:
        return [
            self.serialize_service(s) for s in self.repo.list_active_services(category=category)
        ]

    def get_service_detail(self, slug: str) -> dict[str, Any] | None:
        row = self.repo.get_service_by_slug(slug)
        if row is None:
            return None
        return self.serialize_service(row, include_details=True)

    def list_packages(self) -> list[dict[str, Any]]:
        return [self.serialize_package(p) for p in self.repo.list_active_packages()]

    def list_authors(self, *, spotlight_only: bool = False) -> list[dict[str, Any]]:
        return [
            self.serialize_author(a) for a in self.repo.list_authors(spotlight_only=spotlight_only)
        ]

    async def create_enquiry(
        self,
        payload: PublishingEnquiryCreate,
        *,
        user_id: int | None = None,
        uploads: list[UploadFile] | None = None,
    ) -> PublishingEnquiry | None:
        if payload.website.strip():
            return None
        if not payload.declaration_accepted:
            raise BadRequestError("Please accept the declaration to submit your enquiry.")

        file_ids: list[int] = []
        if uploads:
            fs = FileService(self.db, app_settings=self.settings)
            for upload in uploads[:3]:
                if upload and upload.filename:
                    rec = await fs.save_upload(
                        upload,
                        purpose="enquiry",
                        uploaded_by=user_id,
                        is_public=False,
                    )
                    file_ids.append(rec.id)

        year = utcnow().year
        seq = self.repo.next_enquiry_sequence(year)
        ref_no = f"CRN-PUB-{year}-{seq:05d}"

        enquiry = PublishingEnquiry(
            reference_no=ref_no,
            user_id=user_id,
            applicant_json={
                "full_name": payload.full_name.strip(),
                "email": payload.email,
                "mobile": payload.mobile.strip(),
                "designation": payload.designation.strip(),
                "organization": payload.organization.strip(),
                "country": payload.country.strip(),
            },
            services_json={
                "selected_services": [s.strip() for s in payload.selected_services if s.strip()],
                "preferred_package": payload.preferred_package.strip(),
            },
            research_json={
                "working_title": payload.working_title.strip(),
                "discipline": payload.discipline.strip(),
                "word_count": payload.word_count,
                "target_timeline": payload.target_timeline.strip(),
                "research_summary": payload.research_summary.strip(),
            },
            additional_json={
                "formatting_style": payload.formatting_style.strip(),
                "target_audience": payload.target_audience.strip(),
                "special_requirements": payload.special_requirements.strip(),
            },
            file_ids_json=file_ids,
            declaration_json={
                "accepted": True,
                "accepted_at": utcnow().isoformat(),
                "offline_fee_acknowledged": True,
            },
            contact_email=payload.email,
            status="new",
        )
        self.repo.add_enquiry(enquiry)

        from app.services.application_service import ApplicationService

        unified = ApplicationService(self.db).create_application(
            form_key="publishing_enquiry",
            user_id=user_id,
            answers={
                "applicant": enquiry.applicant_json,
                "services": enquiry.services_json,
                "research": enquiry.research_json,
                "additional": enquiry.additional_json,
            },
            entity_type="publishing_enquiry",
            entity_id=enquiry.id,
            document_file_ids=[("manuscript_doc", fid) for fid in file_ids],
            status="submitted",
            note=f"Publishing enquiry {enquiry.reference_no} submitted.",
            commit=False,
        )
        if unified is not None:
            enquiry.application_id = unified.id

        self.db.commit()
        self.db.refresh(enquiry)
        return enquiry

    async def create_book_registration(
        self,
        payload: BookRegistrationCreate,
        *,
        user: User,
        uploads: list[UploadFile] | None = None,
    ) -> BookRegistration | None:
        if payload.website.strip():
            return None

        file_ids: list[int] = []
        if uploads:
            fs = FileService(self.db, app_settings=self.settings)
            for upload in uploads[:2]:
                if upload and upload.filename:
                    rec = await fs.save_upload(
                        upload,
                        purpose="enquiry",
                        uploaded_by=user.id,
                        is_public=False,
                    )
                    file_ids.append(rec.id)

        year = utcnow().year
        seq = self.repo.next_registration_sequence(year)
        ref_no = f"CRN-BKR-{year}-{seq:05d}"

        reg = BookRegistration(
            reference_no=ref_no,
            user_id=user.id,
            working_title=payload.working_title.strip(),
            subtitle=payload.subtitle.strip(),
            genre_subject=payload.genre_subject.strip(),
            format=payload.format,
            estimated_pages=payload.estimated_pages,
            language=payload.language.strip() or "English",
            co_authors=payload.co_authors.strip(),
            synopsis=payload.synopsis.strip(),
            package_slug=payload.package_slug.strip(),
            attachment_ids_json=file_ids,
            contact_email=user.email.strip().lower(),
            status="submitted",
        )
        self.repo.add_book_registration(reg)

        from app.services.application_service import ApplicationService

        unified = ApplicationService(self.db).create_application(
            form_key="book_registration",
            user_id=user.id,
            answers={
                "working_title": reg.working_title,
                "subtitle": reg.subtitle,
                "genre_subject": reg.genre_subject,
                "format": reg.format,
                "estimated_pages": reg.estimated_pages,
                "language": reg.language,
                "co_authors": reg.co_authors,
                "package_slug": reg.package_slug,
            },
            entity_type="book_registration",
            entity_id=reg.id,
            document_file_ids=[("book_proposal", fid) for fid in file_ids],
            status="submitted",
            note=f"Book registration {reg.reference_no} submitted.",
            commit=False,
        )
        if unified is not None:
            reg.application_id = unified.id

        self.db.commit()
        self.db.refresh(reg)
        return reg

    def track_reference(self, ref: str, email: str) -> dict[str, Any] | None:
        clean_ref = ref.strip().upper()
        if clean_ref.startswith("CRN-BKR-"):
            reg = self.repo.get_registration_by_ref_and_email(clean_ref, email)
            if reg is None:
                return None
            return {
                "record_type": "book_registration",
                "record_type_label": "Book Publication Registration",
                "reference_no": reg.reference_no,
                "title": reg.working_title,
                "detail": reg.format.title(),
                "status": reg.status,
                "attachments_count": len(reg.attachment_ids_json or []),
                "submitted_at": reg.created_at.strftime("%d %b %Y"),
            }

        enq = self.repo.get_enquiry_by_ref_and_email(clean_ref, email)
        if enq is None:
            return None
        return {
            "record_type": "publishing_enquiry",
            "record_type_label": "Writing & Publishing Enquiry",
            "reference_no": enq.reference_no,
            "title": str((enq.research_json or {}).get("working_title") or "Publishing Enquiry"),
            "detail": ", ".join((enq.services_json or {}).get("selected_services") or [])
            or "General",
            "status": enq.status,
            "attachments_count": len(enq.file_ids_json or []),
            "submitted_at": enq.created_at.strftime("%d %b %Y"),
        }

    def list_user_enquiries(self, user_id: int) -> list[dict[str, Any]]:
        rows = self.repo.list_user_enquiries(user_id)
        return [
            {
                "reference_no": r.reference_no,
                "title": str((r.research_json or {}).get("working_title") or ""),
                "status": r.status,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    def list_user_book_registrations(self, user_id: int) -> list[dict[str, Any]]:
        rows = self.repo.list_user_book_registrations(user_id)
        return [
            {
                "reference_no": r.reference_no,
                "working_title": r.working_title,
                "format": r.format,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    # --- Published Books Catalog (P53) ---
    def serialize_book(self, row: Book) -> dict[str, Any]:
        authors = [
            link.author.full_name
            for link in row.author_links
            if link.author is not None and link.author.deleted_at is None
        ]
        safe_links = [
            {"label": str(lnk.get("label") or "Buy"), "url": str(lnk.get("url") or "")}
            for lnk in (row.purchase_links_json or [])
            if isinstance(lnk, dict) and str(lnk.get("url") or "").startswith("https://")
        ]
        return {
            "id": row.id,
            "slug": row.slug,
            "title": row.title,
            "category": row.category,
            "isbn": row.isbn,
            "doi": row.doi,
            "publisher": row.publisher,
            "publication_year": row.publication_year,
            "format": row.format,
            "summary": row.summary,
            "price_display": row.price_display,
            "authors": authors,
            "purchase_links": safe_links,
            "is_featured": row.is_featured,
            "url": f"/books/{row.slug}",
        }

    def list_books(
        self,
        *,
        category: str | None = None,
        year: int | None = None,
        q: str | None = None,
        featured: bool | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        rows = self.repo.list_published_books(
            category=category, year=year, q=q, featured=featured, limit=limit
        )
        return [self.serialize_book(b) for b in rows]

    def get_book_detail(self, slug: str) -> dict[str, Any] | None:
        row = self.repo.get_published_book_by_slug(slug)
        if row is None:
            return None
        return self.serialize_book(row)

    def get_book_categories(self) -> list[str]:
        return self.repo.list_book_categories()
