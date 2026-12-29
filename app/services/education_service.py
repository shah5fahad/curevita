"""Business logic for programs, eligibility checks, applications, and certificate verification."""

from datetime import UTC, datetime
from typing import Any

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.sanitize import sanitize_html
from app.models.education import Program, ProgramApplication
from app.repositories.education import EducationRepository
from app.schemas.education import ProgramApplicationCreate
from app.services.file_service import FileService

PROGRAM_TYPES: list[dict[str, str]] = [
    {"value": "internship", "label": "Internships", "path": "/programs/internships"},
    {"value": "training", "label": "Training Programs", "path": "/programs/training"},
    {"value": "certification", "label": "Certifications", "path": "/programs/certifications"},
    {"value": "fdp", "label": "Faculty Development (FDP)", "path": "/programs/fdp"},
    {"value": "assessment", "label": "Academic Assessments", "path": "/programs/assessments"},
]
_TYPE_LABELS = {t["value"]: t["label"] for t in PROGRAM_TYPES}

QUALIFICATION_OPTIONS: list[dict[str, str]] = [
    {"value": "high_school", "label": "High School / 10+2"},
    {"value": "diploma", "label": "Diploma"},
    {"value": "ug", "label": "Undergraduate (B.Sc / B.Tech / B.Pharm)"},
    {"value": "pg", "label": "Postgraduate (M.Sc / M.Tech / M.Pharm)"},
    {"value": "phd", "label": "PhD / Research Scholar"},
    {"value": "faculty", "label": "Faculty / Academician"},
]

_QUALIFICATION_RANK: dict[str, int] = {
    "high_school": 1,
    "diploma": 2,
    "ug": 3,
    "pg": 4,
    "phd": 5,
    "faculty": 5,
}


class EducationService:
    """Orchestrates education listings, eligibility checks, applications, and P31 verification."""

    def __init__(self, db: Session, app_settings: Settings | None = None) -> None:
        self.db = db
        self.settings = app_settings or settings
        self.repo = EducationRepository(db)

    def get_program_types(self) -> list[dict[str, str]]:
        return PROGRAM_TYPES

    def get_qualification_options(self) -> list[dict[str, str]]:
        return QUALIFICATION_OPTIONS

    def serialize_program(self, prog: Program, *, include_details: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": prog.id,
            "program_type": prog.program_type,
            "type_label": _TYPE_LABELS.get(prog.program_type, prog.program_type),
            "slug": prog.slug,
            "title": prog.title,
            "summary": prog.summary,
            "duration_text": prog.duration_text,
            "fee_amount": str(prog.fee_amount) if prog.fee_amount is not None else None,
            "fee_currency": prog.fee_currency,
            "status": prog.status,
            "is_featured": prog.is_featured,
            "eligibility_text": prog.eligibility_text,
        }
        if include_details:
            data["description_html"] = sanitize_html(prog.description_html)
            data["instructions"] = prog.instructions
            data["eligibility_rules"] = prog.eligibility_rules_json or {}
            data["batches"] = [
                {
                    "id": b.id,
                    "code": b.code,
                    "title": b.title,
                    "start_date": b.start_date.isoformat() if b.start_date else "",
                    "end_date": b.end_date.isoformat() if b.end_date else "",
                    "capacity": b.capacity,
                    "status": b.status,
                }
                for b in prog.batches
            ]
        return data

    def list_programs(
        self,
        *,
        program_type: str | None = None,
        status: str | None = None,
        q: str | None = None,
    ) -> list[dict[str, Any]]:
        rows = self.repo.list_programs(program_type=program_type, status=status, q=q)
        return [self.serialize_program(p) for p in rows]

    def get_program_detail(self, slug: str) -> dict[str, Any] | None:
        prog = self.repo.get_program_by_slug(slug)
        if prog is None:
            return None
        return self.serialize_program(prog, include_details=True)

    def check_eligibility(
        self,
        program: Program,
        qualification: str,
        discipline: str = "",
    ) -> dict[str, Any]:
        """Evaluate applicant qualification and discipline against program rules."""
        rules = program.eligibility_rules_json or {}
        reasons: list[str] = []

        min_qual = str(rules.get("min_qualification") or "").strip().lower()
        applicant_rank = _QUALIFICATION_RANK.get(qualification.strip().lower(), 0)
        if min_qual and applicant_rank < _QUALIFICATION_RANK.get(min_qual, 0):
            reasons.append(f"Requires minimum qualification level: {min_qual.upper()}.")

        allowed_disciplines = [str(d).strip().lower() for d in (rules.get("disciplines") or [])]
        if allowed_disciplines and discipline.strip():
            norm_disc = discipline.strip().lower()
            if not any(
                allowed in norm_disc or norm_disc in allowed for allowed in allowed_disciplines
            ):
                reasons.append("Recommended disciplines: " + ", ".join(allowed_disciplines) + ".")

        eligible = len(reasons) == 0
        return {
            "eligible": eligible,
            "program_id": program.id,
            "program_title": program.title,
            "summary": (
                "You meet the listed eligibility criteria."
                if eligible
                else "You may not meet all standard criteria."
            ),
            "reasons": reasons,
        }

    def check_eligibility_by_id(
        self, program_id: int, qualification: str, discipline: str = ""
    ) -> dict[str, Any]:
        program = self.repo.get_program_by_id(program_id)
        if program is None:
            raise NotFoundError("Program not found.")
        return self.check_eligibility(program, qualification, discipline)

    def _next_reference_no(self) -> str:
        year = datetime.now(UTC).year
        seq = self.repo.count_applications_for_year(year) + 1
        return f"CRN-INT-{year}-{seq:05d}"

    async def submit_application(
        self,
        payload: ProgramApplicationCreate,
        *,
        user_id: int | None = None,
        cv_upload: UploadFile | None = None,
    ) -> ProgramApplication | None:
        """Validate program/batch, check eligibility, store optional CV, and save application."""
        if payload.website.strip():
            return None

        program = self.repo.get_program_by_id(payload.program_id)
        if program is None:
            raise NotFoundError("Program not found.")
        if program.status != "open":
            raise BadRequestError("Applications for this program are currently closed.")

        if payload.batch_id is not None and (
            self.repo.get_batch_for_program(payload.batch_id, program.id) is None
        ):
            raise BadRequestError("Selected batch does not belong to this program.")

        cv_file_id: int | None = None
        if cv_upload is not None and cv_upload.filename:
            rec = await FileService(self.db, app_settings=self.settings).save_upload(
                cv_upload,
                purpose="application",
                uploaded_by=user_id,
                is_public=False,
            )
            cv_file_id = rec.id

        elig = self.check_eligibility(program, payload.qualification, payload.discipline)
        app_obj = ProgramApplication(
            reference_no=self._next_reference_no(),
            program_id=program.id,
            batch_id=payload.batch_id,
            user_id=user_id,
            full_name=payload.full_name.strip(),
            email=payload.email.strip().lower(),
            mobile=payload.mobile.strip(),
            organization=payload.organization.strip(),
            qualification=payload.qualification,
            discipline=payload.discipline.strip(),
            statement=payload.statement.strip(),
            cv_file_id=cv_file_id,
            is_eligible=elig["eligible"],
            status="submitted",
        )
        self.repo.add_application(app_obj)

        # Link to unified Application Framework & create pending manual payment if fee > 0.
        from app.services.application_service import ApplicationService
        from app.services.payment_service import PaymentService

        doc_pairs = [("cv", cv_file_id)] if cv_file_id is not None else []
        unified = ApplicationService(self.db).create_application(
            form_key="internship",
            user_id=user_id,
            answers={
                "program_id": program.id,
                "program_title": program.title,
                "full_name": app_obj.full_name,
                "email": app_obj.email,
                "mobile": app_obj.mobile,
                "organization": app_obj.organization,
                "qualification": app_obj.qualification,
                "discipline": app_obj.discipline,
                "statement": app_obj.statement,
                "is_eligible": elig["eligible"],
            },
            entity_type="program_application",
            entity_id=app_obj.id,
            document_file_ids=doc_pairs,
            status="submitted",
            note=f"Program application {app_obj.reference_no} submitted.",
            commit=False,
        )
        if unified is not None:
            app_obj.application_id = unified.id

        if program.fee_amount is not None and program.fee_amount > 0:
            PaymentService(self.db).create_record(
                user_id=user_id,
                payable_type="application" if unified is not None else "enrollment",
                payable_id=unified.id if unified is not None else app_obj.id,
                amount=program.fee_amount,
                currency=program.fee_currency,
                status="pending",
                payment_method_note="Offline bank/UPI (pending verification)",
                commit=False,
            )

        self.db.commit()
        self.db.refresh(app_obj)
        return app_obj

    def verify_certificate(self, certificate_no: str) -> dict[str, Any] | None:
        """Return public-safe certificate verification result (no private user PII)."""
        cert = self.repo.get_certificate_by_no(certificate_no)
        if cert is None:
            return None
        return {
            "valid": cert.status == "valid",
            "status": cert.status,
            "certificate_no": cert.certificate_no,
            "holder_name": cert.holder_name,
            "program": cert.program_title,
            "issued_on": cert.issued_on.isoformat(),
            "revoked_reason": cert.revoked_reason if cert.status == "revoked" else "",
        }
