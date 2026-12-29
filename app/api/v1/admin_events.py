"""JSON API endpoints for ADM07 Events Management (events.manage)."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.identity import User
from app.services.admin_events_service import AdminEventsService
from app.services.events_service import EventsService

router = APIRouter(prefix="/api/v1/admin/events", tags=["admin-events-api"])


class EventSavePayload(BaseModel):
    title: str = Field(min_length=3, max_length=220)
    slug: str = Field(default="", max_length=160)
    event_type: str = "conference"
    scope: str = "national"
    mode: str = "hybrid"
    venue: str = ""
    summary: str = ""
    description_html: str = ""
    start_date: str | None = None
    end_date: str | None = None
    registration_deadline: str | None = None
    abstract_deadline: str | None = None
    fee_amount: float | None = None
    fee_currency: str = "INR"
    fee_note: str = ""
    is_free: bool = False
    status: str = "upcoming"
    is_featured: bool = False


class StatusPayload(BaseModel):
    status: str


class AttendancePayload(BaseModel):
    attendance_status: str


class SpeakerPayload(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    role_label: str = "Speaker"
    affiliation: str = ""
    bio: str = ""
    sort_order: int = 0


@router.get("", summary="List events with filters and pagination (ADM07)")
def list_events_admin(
    q: str = Query(default="", max_length=120),
    event_type: str = Query(default="", max_length=30),
    status: str = Query(default="", max_length=20),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    _actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminEventsService(db)
    res = svc.list_events(q=q, event_type=event_type, status=status, page=page, per_page=per_page)
    return {
        "data": [svc.serialize_event(ev) for ev in res.items],
        "meta": {
            "total": res.total,
            "page": res.page,
            "per_page": res.per_page,
            "total_pages": res.total_pages,
        },
    }


@router.post("", summary="Create an event (ADM07)")
def create_event_admin(
    payload: EventSavePayload,
    actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminEventsService(db)
    row = svc.save_event(actor, **payload.model_dump())
    return {"data": svc.serialize_event(row)}


@router.get("/{event_id}", summary="Get event detail with speakers & sessions (ADM07)")
def get_event_admin(
    event_id: int,
    _actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminEventsService(db)
    ev = svc.get_event_full(event_id)
    data = svc.serialize_event(ev)
    data["speakers"] = [
        {"id": s.id, "full_name": s.full_name, "role_label": s.role_label} for s in ev.speakers
    ]
    data["sessions"] = [{"id": s.id, "title": s.title, "track": s.track} for s in ev.sessions]
    return {"data": data}


@router.patch("/{event_id}", summary="Update an event (ADM07)")
def update_event_admin(
    event_id: int,
    payload: EventSavePayload,
    actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminEventsService(db)
    row = svc.save_event(actor, event_id=event_id, **payload.model_dump())
    return {"data": svc.serialize_event(row)}


@router.patch("/{event_id}/status", summary="Change event status (ADM07)")
def update_event_status_admin(
    event_id: int,
    payload: StatusPayload,
    actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminEventsService(db)
    row = svc.set_event_status(actor, event_id, payload.status)
    return {"data": svc.serialize_event(row)}


@router.delete("/{event_id}", summary="Soft-delete an event (ADM07)")
def delete_event_admin(
    event_id: int,
    actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    AdminEventsService(db).delete_event(actor, event_id)
    return {"data": {"deleted": True, "id": event_id}}


@router.post("/{event_id}/speakers", summary="Add speaker to event (ADM07)")
def add_event_speaker_admin(
    event_id: int,
    payload: SpeakerPayload,
    actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sp = AdminEventsService(db).add_speaker(actor, event_id=event_id, **payload.model_dump())
    return {"data": {"id": sp.id, "full_name": sp.full_name, "role_label": sp.role_label}}


@router.delete("/speakers/{speaker_id}", summary="Remove speaker from event (ADM07)")
def delete_event_speaker_admin(
    speaker_id: int,
    actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    AdminEventsService(db).delete_speaker(actor, speaker_id)
    return {"data": {"deleted": True, "id": speaker_id}}


@router.patch("/submissions/{submission_id}/status", summary="Review event submission (ADM07)")
def update_submission_status_admin(
    submission_id: int,
    payload: StatusPayload,
    actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = AdminEventsService(db).update_submission_status(actor, submission_id, payload.status)
    return {"data": {"id": row.id, "status": row.status}}


@router.patch("/registrations/{registration_id}/attendance", summary="Update attendance (ADM07)")
def update_attendance_admin(
    registration_id: int,
    payload: AttendancePayload,
    actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    reg = EventsService(db).update_attendance(
        registration_id, payload.attendance_status, actor=actor
    )
    return {"data": {"id": reg.id, "attendance_status": reg.attendance_status}}


@router.post("/registrations/{registration_id}/certificate", summary="Issue event cert (ADM07)")
def issue_event_cert_admin(
    registration_id: int,
    actor: User = Depends(require_permission("events.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cert = EventsService(db).issue_event_certificate(registration_id, actor=actor)
    return {"data": {"certificate_no": cert.certificate_no, "status": cert.status}}
