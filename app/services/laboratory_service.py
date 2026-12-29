"""Business logic for R&D and Laboratory catalog, enquiries, uploads, and tracking."""

from datetime import UTC, datetime
from typing import Any

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.exceptions import BadRequestError
from app.core.sanitize import sanitize_html
from app.models.laboratory import LabEnquiry, LabService
from app.repositories.laboratory import LaboratoryRepository
from app.schemas.laboratory import LabEnquiryCreate
from app.services.file_service import FileService

LAB_CATEGORIES: list[dict[str, str]] = [
    {"value": "rd", "label": "Research & Development"},
    {"value": "biologics", "label": "Biologics Bioanalytical"},
    {"value": "small_molecule", "label": "Small Molecule"},
    {"value": "drug_discovery", "label": "Drug Discovery & Cheminformatics"},
    {"value": "advanced_analysis", "label": "Advanced Sample Analysis"},
    {"value": "equipment_reagents", "label": "Equipment & Reagents"},
]

_CATEGORY_LABELS = {c["value"]: c["label"] for c in LAB_CATEGORIES}


class LaboratoryService:
    """Orchestrates laboratory catalog queries, enquiry creation, and tracking."""

    def __init__(self, db: Session, app_settings: Settings | None = None) -> None:
        self.db = db
        self.settings = app_settings or settings
        self.repo = LaboratoryRepository(db)

    def get_categories(self) -> list[dict[str, str]]:
        return LAB_CATEGORIES

    def serialize_service(self, svc: LabService, *, include_specs: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": svc.id,
            "category": svc.category,
            "category_label": _CATEGORY_LABELS.get(svc.category, svc.category),
            "slug": svc.slug,
            "title": svc.title,
            "summary": svc.summary,
            "sample_info": svc.sample_info,
        }
        if include_specs:
            data["specs_html"] = sanitize_html(svc.specs_html)
        return data

    def list_services(
        self,
        *,
        category: str | None = None,
        q: str | None = None,
    ) -> list[dict[str, Any]]:
        return [self.serialize_service(s) for s in self.repo.list_services(category=category, q=q)]

    def get_service_detail(self, slug: str) -> dict[str, Any] | None:
        svc = self.repo.get_service_by_slug(slug)
        if svc is None:
            return None
        return self.serialize_service(svc, include_specs=True)

    def _next_reference_no(self) -> str:
        year = datetime.now(UTC).year
        seq = self.repo.count_enquiries_for_year(year) + 1
        return f"CRN-LAB-{year}-{seq:05d}"

    async def create_enquiry(
        self,
        payload: LabEnquiryCreate,
        *,
        user_id: int | None = None,
        uploads: list[UploadFile] | None = None,
    ) -> LabEnquiry | None:
        """Validate, store optional uploads via FileService, and persist LabEnquiry."""
        if payload.website.strip():
            return None

        if (
            payload.service_id is not None
            and self.repo.get_service_by_id(payload.service_id) is None
        ):
            raise BadRequestError("Selected laboratory service was not found.", code="bad_service")

        file_ids = list(payload.file_ids)
        if uploads:
            file_svc = FileService(self.db, app_settings=self.settings)
            for up in uploads:
                if up is not None and up.filename:
                    rec = await file_svc.save_upload(
                        up,
                        purpose="enquiry",
                        uploaded_by=user_id,
                        is_public=False,
                    )
                    file_ids.append(rec.id)

        enquiry = LabEnquiry(
            reference_no=self._next_reference_no(),
            service_id=payload.service_id,
            user_id=user_id,
            full_name=payload.full_name.strip(),
            organization=payload.organization.strip(),
            email=payload.email.strip().lower(),
            mobile=payload.mobile.strip(),
            request_type=payload.request_type,
            sample_type=payload.sample_type.strip(),
            sample_count=payload.sample_count,
            description=payload.description.strip(),
            attachment_ids_json=file_ids,
            status="new",
        )
        self.repo.add_enquiry(enquiry)
        self.db.commit()
        self.db.refresh(enquiry)
        return enquiry

    def serialize_tracking(self, enquiry: LabEnquiry) -> dict[str, Any]:
        return {
            "reference_no": enquiry.reference_no,
            "service_title": enquiry.service.title if enquiry.service else "General Lab Enquiry",
            "request_type": enquiry.request_type,
            "status": enquiry.status,
            "sample_type": enquiry.sample_type,
            "sample_count": enquiry.sample_count,
            "attachment_count": len(enquiry.attachment_ids_json or []),
            "submitted_at": enquiry.created_at.strftime("%d %b %Y") if enquiry.created_at else "",
            "quotations": [
                {
                    "quote_no": q.quote_no,
                    "amount": str(q.amount),
                    "currency": q.currency,
                    "validity_date": q.validity_date.isoformat() if q.validity_date else "",
                }
                for q in enquiry.quotations
            ],
        }

    def track_enquiry(self, reference_no: str, email: str) -> dict[str, Any] | None:
        enquiry = self.repo.track_enquiry(reference_no, email)
        if enquiry is None:
            return None
        return self.serialize_tracking(enquiry)

    def list_user_enquiries(self, user_id: int) -> list[dict[str, Any]]:
        return [self.serialize_tracking(e) for e in self.repo.list_user_enquiries(user_id)]
