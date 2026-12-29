"""JSON API endpoints for ADM10 Publications Management (publishing.manage)."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.identity import User
from app.services.admin_publications_service import AdminPublicationsService

router = APIRouter(prefix="/api/v1/admin/publications", tags=["admin-publications-api"])


class PackagePayload(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    slug: str = ""
    tagline: str = ""
    price_amount: float | None = None
    currency: str = "INR"
    features: list[str] = Field(default_factory=list)
    sort_order: int = 0
    is_featured: bool = False
    is_active: bool = True


class StatusPayload(BaseModel):
    status: str


@router.get("/packages", summary="List publication packages (ADM10)")
def list_packages_admin(
    _actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminPublicationsService(db)
    return {"data": [svc.serialize_package(p) for p in svc.list_packages()]}


@router.post("/packages", summary="Create publication package (ADM10)")
def create_package_admin(
    payload: PackagePayload,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminPublicationsService(db)
    row = svc.save_package(actor, **payload.model_dump())
    return {"data": svc.serialize_package(row)}


@router.patch("/packages/{package_id}", summary="Update publication package (ADM10)")
def update_package_admin(
    package_id: int,
    payload: PackagePayload,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminPublicationsService(db)
    row = svc.save_package(actor, package_id=package_id, **payload.model_dump())
    return {"data": svc.serialize_package(row)}


@router.delete("/packages/{package_id}", summary="Soft-delete publication package (ADM10)")
def delete_package_admin(
    package_id: int,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    AdminPublicationsService(db).delete_package(actor, package_id)
    return {"data": {"deleted": True, "id": package_id}}


@router.get("/enquiries", summary="List publishing enquiries (ADM10)")
def list_enquiries_admin(
    q: str = Query(default="", max_length=120),
    status: str = Query(default="", max_length=20),
    _actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = AdminPublicationsService(db).list_enquiries(q=q, status=status)
    return {
        "data": [
            {
                "id": e.id,
                "reference_no": e.reference_no,
                "contact_email": e.contact_email,
                "status": e.status,
            }
            for e in res.items
        ],
        "meta": {"total": res.total, "page": res.page, "total_pages": res.total_pages},
    }


@router.patch("/enquiries/{enquiry_id}/status", summary="Update enquiry status (ADM10)")
def update_enquiry_status_admin(
    enquiry_id: int,
    payload: StatusPayload,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = AdminPublicationsService(db).update_enquiry_status(actor, enquiry_id, payload.status)
    return {"data": {"id": row.id, "status": row.status}}


@router.patch("/book-registrations/{reg_id}/status", summary="Update book reg status (ADM10)")
def update_book_reg_status_admin(
    reg_id: int,
    payload: StatusPayload,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = AdminPublicationsService(db).update_book_reg_status(actor, reg_id, payload.status)
    return {"data": {"id": row.id, "status": row.status}}
