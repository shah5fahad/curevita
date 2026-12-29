"""JSON API endpoints for CurevitaHelp (P11, P77–P83)."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.identity import User
from app.services.help_service import CurevitaHelpService

router = APIRouter(prefix="/api/v1/help", tags=["curevita-help-api"])


class InstitutionSubmitPayload(BaseModel):
    name: str = Field(min_length=3, max_length=220)
    institution_type: str = "university"
    state: str = ""
    city: str = ""
    website_url: str = ""
    contact_email: str = ""
    description: str = ""


class AdEnquiryPayload(BaseModel):
    organization: str = Field(min_length=2, max_length=200)
    contact_name: str = Field(min_length=2, max_length=150)
    email: str = Field(min_length=3, max_length=255)
    phone: str = ""
    plan_id: int | None = None
    message: str = ""


@router.get("/opportunities", summary="List active CurevitaHelp opportunities (P77–P79)")
def list_help_opportunities(
    type: str = Query(default="", max_length=30),
    q: str = Query(default="", max_length=120),
    location: str = Query(default="", max_length=100),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = CurevitaHelpService(db)
    res = svc.list_opportunities(
        opportunity_type=type, q=q, location=location, page=page, per_page=per_page
    )
    return {
        "data": [svc.serialize_opportunity(o) for o in res.items],
        "meta": {"total": res.total, "page": res.page, "total_pages": res.total_pages},
    }


@router.get("/opportunities/{slug}", summary="Get CurevitaHelp opportunity details")
def get_help_opportunity(slug: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    svc = CurevitaHelpService(db)
    return {"data": svc.serialize_opportunity(svc.get_opportunity_by_slug(slug))}


@router.get("/institutions", summary="Search approved institutional directory (P80)")
def list_help_institutions(
    type: str = Query(default="", max_length=60),
    state: str = Query(default="", max_length=100),
    q: str = Query(default="", max_length=120),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = CurevitaHelpService(db)
    res = svc.list_institutions(
        institution_type=type, state=state, q=q, page=page, per_page=per_page
    )
    return {
        "data": [svc.serialize_institution(i) for i in res.items],
        "meta": {"total": res.total, "page": res.page, "total_pages": res.total_pages},
    }


@router.get("/institutions/{slug}", summary="Get institutional profile (P81)")
def get_help_institution(slug: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    svc = CurevitaHelpService(db)
    return {"data": svc.serialize_institution(svc.get_institution_by_slug(slug))}


@router.post("/institutions", summary="Submit institutional listing for review (P82)")
def submit_help_institution(
    payload: InstitutionSubmitPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = CurevitaHelpService(db)
    row = svc.submit_institution(user, **payload.model_dump())
    return {"data": svc.serialize_institution(row)}


@router.get("/plans", summary="List informational membership/promotional plans (P83)")
def list_help_plans(db: Session = Depends(get_db)) -> dict[str, Any]:
    svc = CurevitaHelpService(db)
    return {"data": [svc.serialize_plan(p) for p in svc.list_plans(active_only=True)]}


@router.post("/advertisement-enquiries", summary="Submit advertisement/plan enquiry (P83)")
def submit_ad_enquiry(
    payload: AdEnquiryPayload,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = CurevitaHelpService(db).submit_ad_enquiry(**payload.model_dump())
    return {
        "data": {
            "id": row.id,
            "reference_no": row.reference_no,
            "status": row.status,
        }
    }
