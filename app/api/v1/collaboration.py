"""JSON API endpoints for Collaboration & MoUs (/api/v1/collaboration/*)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings, get_optional_user
from app.core.exceptions import NotFoundError
from app.models.identity import User
from app.schemas.collaboration import CollaborationEnquiryCreate
from app.services.collaboration_service import CollaborationService

router = APIRouter(prefix="/api/v1/collaboration", tags=["collaboration"])


@router.get("", summary="Collaboration overview, categories, and MoU tiers (P12)")
def get_collaboration_overview(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": CollaborationService(db, app_settings=cfg).get_overview()}


@router.get("/enquiries/track", summary="Track collaboration enquiry by reference and email")
def track_collaboration_enquiry(
    ref: str,
    email: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    result = CollaborationService(db, app_settings=cfg).track_enquiry(ref, email)
    if result is None:
        raise NotFoundError("Collaboration enquiry not found.")
    return {"data": result}


@router.get("/{category_key}", summary="Collaboration category details (P85–P89)")
def get_collaboration_category(
    category_key: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    category = CollaborationService(db, app_settings=cfg).get_category(category_key)
    if category is None:
        raise NotFoundError("Collaboration category not found.")
    return {"data": category}


@router.post(
    "/enquiries",
    status_code=status.HTTP_201_CREATED,
    summary="Submit a partnership enquiry or MoU request (P90)",
)
async def create_collaboration_enquiry(
    payload: CollaborationEnquiryCreate,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    enquiry = await CollaborationService(db, app_settings=cfg).create_enquiry(
        payload,
        user_id=user.id if user is not None else None,
    )
    if enquiry is None:
        return {"data": {"status": "new"}}
    return {"data": {"reference_no": enquiry.reference_no, "status": enquiry.status}}
