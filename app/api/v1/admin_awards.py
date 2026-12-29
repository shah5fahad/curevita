"""JSON API endpoints for ADM14 Awards & ADM15 Nominations Review."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.identity import User
from app.services.admin_awards_service import AdminAwardsService

router = APIRouter(prefix="/api/v1/admin", tags=["admin-awards-api"])


class AwardPayload(BaseModel):
    title: str = Field(min_length=3, max_length=220)
    slug: str = ""
    year: int = Field(ge=2000, le=2100)
    award_type: str = "research"
    summary: str = ""
    eligibility_html: str = ""
    guidelines_html: str = ""
    fee_amount: float | None = None
    fee_currency: str = "INR"
    fee_note: str = ""
    nomination_deadline: str | None = None
    status: str = "open"
    is_featured: bool = False


class CategoryPayload(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    subject_track: str = ""
    description: str = ""
    sort_order: int = 0


class NominationStatusPayload(BaseModel):
    status: str
    note: str = ""


class WinnerPayload(BaseModel):
    citation: str = ""


@router.get("/awards", summary="List awards and categories (ADM14)")
def list_awards_admin(
    q: str = Query(default="", max_length=120),
    award_type: str = Query(default="", max_length=30),
    status: str = Query(default="", max_length=20),
    _actor: User = Depends(require_permission("awards.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminAwardsService(db)
    return {
        "data": [
            svc.serialize_award(a)
            for a in svc.list_awards(q=q, award_type=award_type, status=status)
        ]
    }


@router.post("/awards", summary="Create award (ADM14)")
def create_award_admin(
    payload: AwardPayload,
    actor: User = Depends(require_permission("awards.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminAwardsService(db)
    row = svc.save_award(actor, **payload.model_dump())
    return {"data": svc.serialize_award(row)}


@router.patch("/awards/{award_id}", summary="Update award (ADM14)")
def update_award_admin(
    award_id: int,
    payload: AwardPayload,
    actor: User = Depends(require_permission("awards.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminAwardsService(db)
    row = svc.save_award(actor, award_id=award_id, **payload.model_dump())
    return {"data": svc.serialize_award(row)}


@router.delete("/awards/{award_id}", summary="Soft-delete award (ADM14)")
def delete_award_admin(
    award_id: int,
    actor: User = Depends(require_permission("awards.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    AdminAwardsService(db).delete_award(actor, award_id)
    return {"data": {"deleted": True, "id": award_id}}


@router.post("/awards/{award_id}/categories", summary="Add award category (ADM14)")
def add_award_category_admin(
    award_id: int,
    payload: CategoryPayload,
    actor: User = Depends(require_permission("awards.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cat = AdminAwardsService(db).add_category(actor, award_id=award_id, **payload.model_dump())
    return {"data": {"id": cat.id, "name": cat.name, "subject_track": cat.subject_track}}


# --- ADM15 Nominations ---
@router.get("/nominations", summary="List award nominations (ADM15)")
def list_nominations_admin(
    q: str = Query(default="", max_length=120),
    status: str = Query(default="", max_length=24),
    _actor: User = Depends(require_permission("nominations.review")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = AdminAwardsService(db).list_nominations(q=q, status=status)
    return {
        "data": [
            {
                "id": n.id,
                "reference_no": n.reference_no,
                "nominee_name": n.nominee_name,
                "nominee_email": n.nominee_email,
                "status": n.status,
                "award_title": n.award.title if n.award else "",
            }
            for n in res.items
        ],
        "meta": {"total": res.total, "page": res.page, "total_pages": res.total_pages},
    }


@router.patch("/nominations/{nomination_id}/status", summary="Review nomination (ADM15)")
def update_nomination_status_admin(
    nomination_id: int,
    payload: NominationStatusPayload,
    actor: User = Depends(require_permission("nominations.review")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = AdminAwardsService(db).update_nomination_status(
        actor, nomination_id, status=payload.status, note=payload.note
    )
    return {"data": {"id": row.id, "status": row.status}}


@router.post("/nominations/{nomination_id}/publish-winner", summary="Publish winner (ADM15)")
def publish_winner_admin(
    nomination_id: int,
    payload: WinnerPayload,
    actor: User = Depends(require_permission("nominations.review")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    w = AdminAwardsService(db).publish_winner_from_nomination(
        actor, nomination_id, citation=payload.citation
    )
    return {"data": {"id": w.id, "winner_name": w.winner_name, "is_published": w.is_published}}
