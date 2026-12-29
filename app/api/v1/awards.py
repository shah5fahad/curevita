"""JSON API endpoints for Awards & Nominations (/api/v1/awards/*)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings, get_current_user
from app.core.exceptions import NotFoundError
from app.models.identity import User
from app.schemas.awards import NominationCreate
from app.services.awards_service import AwardsService

router = APIRouter(prefix="/api/v1", tags=["awards"])


@router.get("/awards", summary="List public awards directory (P08/P65)")
def list_awards(
    type: str | None = None,  # noqa: A002
    year: int | None = None,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": AwardsService(db, app_settings=cfg).list_awards(award_type=type, year=year)}


@router.get("/awards/winners", summary="Published award winners (P74)")
def list_award_winners(
    year: int | None = None,
    award: str | None = None,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": AwardsService(db, app_settings=cfg).list_winners(year=year, award_slug=award)}


@router.get("/awards/nominations/track", summary="Track award nomination by ref & email (P73)")
def track_nomination(
    ref: str,
    email: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    result = AwardsService(db, app_settings=cfg).track_nomination(ref, email)
    if result is None:
        raise NotFoundError("Nomination not found.")
    return {"data": result}


@router.get("/awards/{slug}", summary="Award detail with categories, tracks & fee info (P66)")
def get_award_detail(
    slug: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    item = AwardsService(db, app_settings=cfg).get_award_detail(slug)
    if item is None:
        raise NotFoundError("Award not found.")
    return {"data": item}


@router.post(
    "/awards/{slug}/nominations",
    status_code=status.HTTP_201_CREATED,
    summary="Submit award nomination (P70, auth required)",
)
async def create_nomination(
    slug: str,
    payload: NominationCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    svc = AwardsService(db, app_settings=cfg)
    award_obj = svc.repo.get_public_award_by_slug(slug)
    if award_obj is None:
        raise NotFoundError("Award not found.")
    nom = await svc.submit_nomination(award_obj, user, payload)
    return {
        "data": {
            "reference_no": nom.reference_no,
            "status": nom.status,
            "application_id": nom.application_id,
        }
    }


@router.get("/me/nominations", summary="Current user's submitted award nominations")
def my_nominations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    rows = AwardsService(db, app_settings=cfg).repo.list_user_nominations(user.id)
    return {
        "data": [
            {
                "reference_no": r.reference_no,
                "award_title": r.award.title if r.award else "",
                "nominee_name": r.nominee_name,
                "nominee_type": r.nominee_type,
                "status": r.status,
            }
            for r in rows
        ]
    }
