"""Business logic for Writing & Publishing services, packages, authors, enquiries & books."""

from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.exceptions import AppError, BadRequestError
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

BOOK_PROPOSAL_ALLOWED_EXTENSIONS: frozenset[str] = frozenset({"doc", "docx"})
BOOK_PROPOSAL_MAX_BYTES: int = 400 * 1024 * 1024  # 400 MB
PAYMENT_PROOF_ALLOWED_EXTENSIONS: frozenset[str] = frozenset({"pdf", "jpg", "jpeg", "png"})
PAYMENT_PROOF_MAX_BYTES: int = 5 * 1024 * 1024  # 5 MB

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
        proposal_file: UploadFile | None = None,
        payment_proof_file: UploadFile | None = None,
        uploads: list[UploadFile] | None = None,
        require_documents: bool = False,
    ) -> BookRegistration | None:
        if payload.website.strip():
            return None

        if proposal_file is None and uploads:
            proposal_file = uploads[0]

        has_proposal = bool(proposal_file is not None and proposal_file.filename)
        has_payment_proof = bool(payment_proof_file is not None and payment_proof_file.filename)

        if require_documents:
            if not has_proposal:
                raise BadRequestError(
                    "Please upload your Proposal / Table of Contents / Sample Chapter (DOC or DOCX)."
                )
            if not has_payment_proof:
                raise BadRequestError(
                    "Please upload your Payment Proof (PDF, JPG, or PNG)."
                )

        if has_proposal and proposal_file is not None:
            prop_ext = Path(proposal_file.filename or "").suffix.lower().lstrip(".")
            if prop_ext not in BOOK_PROPOSAL_ALLOWED_EXTENSIONS:
                raise AppError(
                    "Proposal / Sample Chapter must be a DOC or DOCX file.",
                    code="unsupported_media_type",
                    status_code=415,
                )

        if has_payment_proof and payment_proof_file is not None:
            proof_ext = Path(payment_proof_file.filename or "").suffix.lower().lstrip(".")
            if proof_ext not in PAYMENT_PROOF_ALLOWED_EXTENSIONS:
                raise AppError(
                    "Payment Proof must be a PDF, JPG, or PNG file.",
                    code="unsupported_media_type",
                    status_code=415,
                )

        fs = FileService(self.db, app_settings=self.settings)
        proposal_rec = None
        proof_rec = None
        if has_proposal and proposal_file is not None:
            proposal_rec = await fs.save_upload(
                proposal_file,
                purpose="enquiry",
                uploaded_by=user.id,
                allowed_extensions=set(BOOK_PROPOSAL_ALLOWED_EXTENSIONS),
                max_bytes=BOOK_PROPOSAL_MAX_BYTES,
                is_public=False,
            )

        if has_payment_proof and payment_proof_file is not None:
            try:
                proof_rec = await fs.save_upload(
                    payment_proof_file,
                    purpose="receipt",
                    uploaded_by=user.id,
                    allowed_extensions=set(PAYMENT_PROOF_ALLOWED_EXTENSIONS),
                    max_bytes=PAYMENT_PROOF_MAX_BYTES,
                    is_public=False,
                )
            except Exception:
                if proposal_rec is not None:
                    fs.soft_delete(proposal_rec.id, user)
                raise

        proposal_file_id = proposal_rec.id if proposal_rec is not None else None
        payment_proof_file_id = proof_rec.id if proof_rec is not None else None
        file_ids = [fid for fid in (proposal_file_id, payment_proof_file_id) if fid is not None]

        authors_list = [a.model_dump(mode="json") for a in payload.authors]
        co_authors_text = (
            ", ".join(a["name"].strip() for a in authors_list if a.get("name", "").strip())
            if authors_list
            else payload.co_authors.strip()
        )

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
            co_authors=co_authors_text,
            authors_json=authors_list,
            synopsis=payload.synopsis.strip(),
            package_slug=payload.package_slug.strip(),
            proposal_file_id=proposal_file_id,
            payment_proof_file_id=payment_proof_file_id,
            attachment_ids_json=file_ids,
            contact_email=user.email.strip().lower(),
            status="submitted",
        )
        self.repo.add_book_registration(reg)

        from app.services.application_service import ApplicationService

        doc_links: list[tuple[str, int]] = []
        if proposal_file_id is not None:
            doc_links.append(("book_proposal", proposal_file_id))
        if payment_proof_file_id is not None:
            doc_links.append(("payment_proof", payment_proof_file_id))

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
                "authors": authors_list,
                "package_slug": reg.package_slug,
            },
            entity_type="book_registration",
            entity_id=reg.id,
            document_file_ids=doc_links,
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
