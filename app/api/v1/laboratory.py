"""JSON API endpoints for R&D and Laboratory Solutions (/api/v1/lab/*)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings, get_current_user, get_optional_user
from app.core.exceptions import NotFoundError
from app.models.identity import User
from app.schemas.laboratory import LabEnquiryCreate
from app.services.laboratory_service import LaboratoryService

router = APIRouter(prefix="/api/v1", tags=["laboratory"])


@router.get("/lab/categories", summary="Laboratory service categories")
def list_lab_categories(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": LaboratoryService(db, app_settings=cfg).get_categories()}


@router.get("/lab/services", summary="Laboratory service catalog (P03)")
def list_lab_services(
    category: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": LaboratoryService(db, app_settings=cfg).list_services(category=category, q=q)}


@router.get("/lab/services/{slug}", summary="Laboratory service details (P18–P23)")
def get_lab_service(
    slug: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    item = LaboratoryService(db, app_settings=cfg).get_service_detail(slug)
    if item is None:
        raise NotFoundError("Laboratory service not found.")
    return {"data": item}


@router.post(
    "/lab/enquiries",
    status_code=status.HTTP_201_CREATED,
    summary="Submit a laboratory enquiry or quotation request (P24)",
)
async def create_lab_enquiry(
    payload: LabEnquiryCreate,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    enquiry = await LaboratoryService(db, app_settings=cfg).create_enquiry(
        payload,
        user_id=user.id if user is not None else None,
    )
    if enquiry is None:
        return {"data": {"status": "new"}}
    return {"data": {"reference_no": enquiry.reference_no, "status": enquiry.status}}


@router.get("/lab/enquiries/track", summary="Track laboratory enquiry by reference and email")
def track_lab_enquiry(
    ref: str,
    email: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    result = LaboratoryService(db, app_settings=cfg).track_enquiry(ref, email)
    if result is None:
        raise NotFoundError("Laboratory enquiry not found.")
    return {"data": result}


@router.get("/me/lab-enquiries", summary="List authenticated user's laboratory enquiries")
def list_my_lab_enquiries(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": LaboratoryService(db, app_settings=cfg).list_user_enquiries(user.id)}
