"""JSON API endpoints for Programs, Eligibility Checks, and Certificate Verification."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings
from app.core.exceptions import NotFoundError
from app.schemas.education import EligibilityCheckRequest
from app.services.education_service import EducationService

router = APIRouter(prefix="/api/v1", tags=["education"])


@router.get("/programs", summary="List education and certification programs (P04)")
def list_programs(
    type: str | None = None,
    status: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {
        "data": EducationService(db, app_settings=cfg).list_programs(
            program_type=type, status=status, q=q
        )
    }


@router.get("/programs/{slug}", summary="Program details with batches and fee info")
def get_program(
    slug: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    item = EducationService(db, app_settings=cfg).get_program_detail(slug)
    if item is None:
        raise NotFoundError("Program not found.")
    return {"data": item}


@router.post("/programs/{program_id}/eligibility-check", summary="Check applicant eligibility")
def check_eligibility(
    program_id: int,
    payload: EligibilityCheckRequest,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    result = EducationService(db, app_settings=cfg).check_eligibility_by_id(
        program_id, payload.qualification, payload.discipline
    )
    return {"data": result}


@router.get("/certificates/verify/{certificate_no}", summary="Verify certificate (P31)")
def verify_certificate(
    certificate_no: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    result = EducationService(db, app_settings=cfg).verify_certificate(certificate_no)
    if result is None:
        raise NotFoundError("Certificate not found.", code="certificate_not_found")
    return {"data": result}
