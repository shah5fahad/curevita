"""JSON API endpoints for ADM08 Internships & Programs (programs.manage)."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.identity import User
from app.services.admin_internships_service import AdminInternshipsService

router = APIRouter(prefix="/api/v1/admin/programs", tags=["admin-internships-api"])


class ProgramPayload(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    slug: str = ""
    program_type: str = "internship"
    summary: str = ""
    description_html: str = ""
    eligibility_text: str = ""
    duration_text: str = ""
    fee_amount: float | None = None
    fee_currency: str = "INR"
    fee_note: str = ""
    instructions: str = ""
    status: str = "open"
    is_featured: bool = False


class BatchPayload(BaseModel):
    code: str = Field(min_length=2, max_length=50)
    title: str = Field(min_length=2, max_length=150)
    start_date: str | None = None
    end_date: str | None = None
    capacity: int = Field(default=50, ge=1, le=5000)
    status: str = "upcoming"


class ApplicationStatusPayload(BaseModel):
    status: str
    batch_id: int | None = None


class RevokeCertPayload(BaseModel):
    reason: str = Field(min_length=3, max_length=255)


@router.get("", summary="List programs (ADM08)")
def list_programs_admin(
    q: str = Query(default="", max_length=120),
    program_type: str = Query(default="", max_length=30),
    status: str = Query(default="", max_length=20),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    _actor: User = Depends(require_permission("programs.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminInternshipsService(db)
    res = svc.list_programs(
        q=q, program_type=program_type, status=status, page=page, per_page=per_page
    )
    return {
        "data": [svc.serialize_program(p) for p in res.items],
        "meta": {"total": res.total, "page": res.page, "total_pages": res.total_pages},
    }


@router.post("", summary="Create a program (ADM08)")
def create_program_admin(
    payload: ProgramPayload,
    actor: User = Depends(require_permission("programs.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminInternshipsService(db)
    row = svc.save_program(actor, **payload.model_dump())
    return {"data": svc.serialize_program(row)}


@router.patch("/{program_id}", summary="Update a program (ADM08)")
def update_program_admin(
    program_id: int,
    payload: ProgramPayload,
    actor: User = Depends(require_permission("programs.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminInternshipsService(db)
    row = svc.save_program(actor, program_id=program_id, **payload.model_dump())
    return {"data": svc.serialize_program(row)}


@router.delete("/{program_id}", summary="Soft-delete a program (ADM08)")
def delete_program_admin(
    program_id: int,
    actor: User = Depends(require_permission("programs.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    AdminInternshipsService(db).delete_program(actor, program_id)
    return {"data": {"deleted": True, "id": program_id}}


@router.post("/{program_id}/batches", summary="Create batch for program (ADM08)")
def create_batch_admin(
    program_id: int,
    payload: BatchPayload,
    actor: User = Depends(require_permission("programs.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    b = AdminInternshipsService(db).create_batch(
        actor, program_id=program_id, **payload.model_dump()
    )
    return {"data": {"id": b.id, "code": b.code, "status": b.status}}


@router.patch("/applications/{application_id}/status", summary="Update enrollment status (ADM08)")
def update_application_status_admin(
    application_id: int,
    payload: ApplicationStatusPayload,
    actor: User = Depends(require_permission("programs.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = AdminInternshipsService(db).update_application(
        actor, application_id, status=payload.status, batch_id=payload.batch_id
    )
    return {"data": {"id": row.id, "status": row.status, "batch_id": row.batch_id}}


@router.post("/applications/{application_id}/certificate", summary="Issue certificate (ADM08)")
def issue_certificate_admin(
    application_id: int,
    actor: User = Depends(require_permission("programs.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cert = AdminInternshipsService(db).issue_certificate(actor, application_id)
    return {"data": {"id": cert.id, "certificate_no": cert.certificate_no, "status": cert.status}}


@router.post("/certificates/{certificate_id}/revoke", summary="Revoke certificate (ADM08)")
def revoke_certificate_admin(
    certificate_id: int,
    payload: RevokeCertPayload,
    actor: User = Depends(require_permission("programs.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cert = AdminInternshipsService(db).revoke_certificate(actor, certificate_id, payload.reason)
    return {"data": {"id": cert.id, "certificate_no": cert.certificate_no, "status": cert.status}}
