"""JSON API endpoints for ADM09 Laboratory Management (laboratory.manage)."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.identity import User
from app.services.admin_laboratory_service import AdminLaboratoryService

router = APIRouter(prefix="/api/v1/admin/laboratory", tags=["admin-laboratory-api"])


class LabServicePayload(BaseModel):
    category: str
    title: str = Field(min_length=3, max_length=200)
    slug: str = ""
    summary: str = ""
    specs_html: str = ""
    sample_info: str = ""
    sort_order: int = 0
    is_active: bool = True


class EnquiryStatusPayload(BaseModel):
    status: str


class QuotationPayload(BaseModel):
    amount: float = Field(gt=0)
    currency: str = "INR"
    validity_date: str | None = None
    notes: str = ""


@router.get("/services", summary="List lab services (ADM09)")
def list_lab_services_admin(
    category: str = Query(default="", max_length=40),
    q: str = Query(default="", max_length=120),
    _actor: User = Depends(require_permission("laboratory.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminLaboratoryService(db)
    return {"data": [svc.serialize_service(s) for s in svc.list_services(category=category, q=q)]}


@router.post("/services", summary="Create lab service (ADM09)")
def create_lab_service_admin(
    payload: LabServicePayload,
    actor: User = Depends(require_permission("laboratory.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminLaboratoryService(db)
    row = svc.save_service(actor, **payload.model_dump())
    return {"data": svc.serialize_service(row)}


@router.patch("/services/{service_id}", summary="Update lab service (ADM09)")
def update_lab_service_admin(
    service_id: int,
    payload: LabServicePayload,
    actor: User = Depends(require_permission("laboratory.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminLaboratoryService(db)
    row = svc.save_service(actor, service_id=service_id, **payload.model_dump())
    return {"data": svc.serialize_service(row)}


@router.delete("/services/{service_id}", summary="Soft-delete lab service (ADM09)")
def delete_lab_service_admin(
    service_id: int,
    actor: User = Depends(require_permission("laboratory.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    AdminLaboratoryService(db).delete_service(actor, service_id)
    return {"data": {"deleted": True, "id": service_id}}


@router.get("/enquiries", summary="List lab enquiries (ADM09)")
def list_lab_enquiries_admin(
    q: str = Query(default="", max_length=120),
    status: str = Query(default="", max_length=20),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=25, ge=1, le=100),
    _actor: User = Depends(require_permission("laboratory.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = AdminLaboratoryService(db).list_enquiries(
        q=q, status=status, page=page, per_page=per_page
    )
    return {
        "data": [
            {
                "id": e.id,
                "reference_no": e.reference_no,
                "full_name": e.full_name,
                "email": e.email,
                "organization": e.organization,
                "request_type": e.request_type,
                "status": e.status,
                "quotations_count": len(e.quotations),
            }
            for e in res.items
        ],
        "meta": {"total": res.total, "page": res.page, "total_pages": res.total_pages},
    }


@router.patch("/enquiries/{enquiry_id}/status", summary="Update lab enquiry status (ADM09)")
def update_lab_enquiry_status_admin(
    enquiry_id: int,
    payload: EnquiryStatusPayload,
    actor: User = Depends(require_permission("laboratory.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = AdminLaboratoryService(db).update_enquiry_status(actor, enquiry_id, payload.status)
    return {"data": {"id": row.id, "status": row.status}}


@router.post("/enquiries/{enquiry_id}/quotations", summary="Issue quotation (ADM09)")
def issue_quotation_admin(
    enquiry_id: int,
    payload: QuotationPayload,
    actor: User = Depends(require_permission("laboratory.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    qt = AdminLaboratoryService(db).issue_quotation(actor, enquiry_id, **payload.model_dump())
    return {
        "data": {
            "id": qt.id,
            "quote_no": qt.quote_no,
            "amount": float(qt.amount),
            "currency": qt.currency,
        }
    }
