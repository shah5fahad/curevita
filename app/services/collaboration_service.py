"""Business logic for institutional collaborations, MoU tiers, and enquiries (P12, P84–P90)."""

from datetime import UTC, datetime
from typing import Any

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.models.collaboration import CollaborationEnquiry
from app.repositories.collaboration import CollaborationRepository
from app.schemas.collaboration import CollaborationEnquiryCreate
from app.services.file_service import FileService

COLLABORATION_CATEGORIES: list[dict[str, Any]] = [
    {
        "key": "academic",
        "title": "Academic Collaboration",
        "subtitle": "Universities, colleges, research departments, and student chapters.",
        "path": "/collaboration/academic",
        "benefits": [
            "Joint internships, workshops, and Faculty Development Programs",
            "Co-hosted national and international conferences",
            "Guest lectures, mentorship, and curriculum enrichment",
            "Academic publishing and book chapter collaboration",
        ],
    },
    {
        "key": "hospital",
        "title": "Hospital & Clinical Collaboration",
        "subtitle": "Hospitals, medical colleges, and diagnostic centers.",
        "path": "/collaboration/hospital",
        "benefits": [
            "Clinical and translational research partnerships",
            "Continuing medical education (CME) and symposia",
            "Bioanalytical and diagnostic workflow collaboration",
            "Joint publications and case-report mentoring",
        ],
    },
    {
        "key": "laboratory",
        "title": "Laboratory Collaboration",
        "subtitle": "Analytical testing labs, CROs, and instrumentation centers.",
        "path": "/collaboration/laboratory",
        "benefits": [
            "Shared analytical capacity and method validation",
            "Inter-laboratory quality assurance programs",
            "Industrial visits and hands-on student training",
            "Joint R&D proposals and equipment utilization",
        ],
    },
    {
        "key": "industry",
        "title": "Industry Partnerships",
        "subtitle": "Biotech, pharma, agritech, healthcare, and AI startups & enterprises.",
        "path": "/collaboration/industry",
        "benefits": [
            "Contract R&D and bioanalytical study execution",
            "Incubation & commercialization support (CBAT-TBI)",
            "Talent pipeline through curated internships",
            "Sponsored events, awards, and technical showcases",
        ],
    },
    {
        "key": "mou",
        "title": "Institutional MoU",
        "subtitle": "Formal Memoranda of Understanding with tiered partnership benefits.",
        "path": "/collaboration/mou",
        "benefits": [
            "Structured multi-year academic and research framework",
            "Dedicated institutional point of contact",
            "Priority access to conferences, training, and labs",
            "Co-branding across Curevita Research initiatives",
        ],
    },
]

_CATEGORIES_BY_KEY = {c["key"]: c for c in COLLABORATION_CATEGORIES}

MOU_TIERS: list[dict[str, Any]] = [
    {
        "key": "standard",
        "name": "Standard Academic",
        "summary": "Entry-level MoU for departments and colleges initiating joint programs.",
        "highlights": [
            "Annual guest lecture / webinar",
            "Internship access for students",
            "Certificate of association",
        ],
    },
    {
        "key": "silver",
        "name": "Silver Institutional",
        "summary": "Active partnership supporting regular training, FDP, and publishing.",
        "highlights": [
            "Co-hosted workshop or FDP per year",
            "Faculty & scholar orientation sessions",
            "Institutional listing on Curevita portal",
        ],
    },
    {
        "key": "gold",
        "name": "Gold Research Partner",
        "summary": "Deep R&D, conference, and laboratory collaboration across departments.",
        "highlights": [
            "Joint conference / symposium track",
            "Collaborative R&D & lab access priority",
            "Dedicated institutional coordinator",
        ],
    },
    {
        "key": "strategic",
        "name": "Strategic Alliance",
        "summary": "Multi-year flagship alliance for universities, hospitals, and enterprises.",
        "highlights": [
            "Custom multi-year research roadmap",
            "Incubator & IP/patent mentoring access",
            "Executive advisory council representation",
        ],
    },
]

COLLABORATION_TYPE_OPTIONS: list[dict[str, str]] = [
    {"value": "academic", "label": "Academic (College / University)"},
    {"value": "hospital", "label": "Hospital / Medical College"},
    {"value": "laboratory", "label": "Laboratory / CRO"},
    {"value": "industry", "label": "Industry Partner"},
    {"value": "diagnostic_center", "label": "Diagnostic Center"},
    {"value": "mou", "label": "Institutional MoU Request"},
]

MOU_TIER_OPTIONS: list[dict[str, str]] = [
    {"value": t["key"], "label": t["name"]} for t in MOU_TIERS
]


class CollaborationService:
    """Provides collaboration info, MoU tiers, enquiries with uploads, and tracking."""

    def __init__(self, db: Session, app_settings: Settings | None = None) -> None:
        self.db = db
        self.settings = app_settings or settings
        self.repo = CollaborationRepository(db)

    def get_overview(self) -> dict[str, Any]:
        return {
            "categories": COLLABORATION_CATEGORIES,
            "tiers": MOU_TIERS,
        }

    def get_category(self, key: str) -> dict[str, Any] | None:
        return _CATEGORIES_BY_KEY.get(key.strip().lower())

    def _next_reference_no(self) -> str:
        year = datetime.now(UTC).year
        seq = self.repo.count_for_year(year) + 1
        return f"CRN-COL-{year}-{seq:05d}"

    async def create_enquiry(
        self,
        payload: CollaborationEnquiryCreate,
        *,
        user_id: int | None = None,
        uploads: list[UploadFile] | None = None,
    ) -> CollaborationEnquiry | None:
        if payload.website.strip():
            return None

        file_ids: list[int] = []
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

        enquiry = CollaborationEnquiry(
            reference_no=self._next_reference_no(),
            user_id=user_id,
            collaboration_type=payload.collaboration_type,
            institution_name=payload.institution_name.strip(),
            contact_name=payload.contact_name.strip(),
            designation=payload.designation.strip(),
            email=payload.email.strip().lower(),
            mobile=payload.mobile.strip(),
            city_state=payload.city_state.strip(),
            tier=payload.tier.strip().lower(),
            proposal_text=payload.proposal_text.strip(),
            attachment_ids_json=file_ids,
            status="new",
        )
        self.repo.add(enquiry)

        from app.services.application_service import ApplicationService

        unified = ApplicationService(self.db).create_application(
            form_key="collaboration",
            user_id=user_id,
            answers={
                "collaboration_type": enquiry.collaboration_type,
                "institution_name": enquiry.institution_name,
                "contact_name": enquiry.contact_name,
                "designation": enquiry.designation,
                "email": enquiry.email,
                "mobile": enquiry.mobile,
                "city_state": enquiry.city_state,
                "tier": enquiry.tier,
                "proposal_text": enquiry.proposal_text,
            },
            entity_type="collaboration_enquiry",
            entity_id=enquiry.id,
            document_file_ids=[("proposal_document", fid) for fid in file_ids],
            status="submitted",
            note=f"Collaboration enquiry {enquiry.reference_no} submitted.",
            commit=False,
        )
        if unified is not None:
            enquiry.application_id = unified.id

        self.db.commit()
        self.db.refresh(enquiry)
        return enquiry

    def track_enquiry(self, reference_no: str, email: str) -> dict[str, Any] | None:
        row = self.repo.track(reference_no, email)
        if row is None:
            return None
        return {
            "reference_no": row.reference_no,
            "collaboration_type": row.collaboration_type,
            "institution_name": row.institution_name,
            "tier": row.tier,
            "status": row.status,
            "attachment_count": len(row.attachment_ids_json or []),
            "submitted_at": row.created_at.strftime("%d %b %Y") if row.created_at else "",
        }
