"""JSON API endpoints for Conferences & Events (/api/v1/events/*)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings, get_current_user
from app.core.exceptions import NotFoundError
from app.models.identity import User
from app.schemas.events import EventRegisterRequest, EventSubmissionCreate
from app.services.events_service import EventsService

router = APIRouter(prefix="/api/v1", tags=["events"])


@router.get("/events", summary="List public conferences, workshops, webinars & FDPs")
def list_events(
    type: str | None = None,  # noqa: A002
    scope: str | None = None,
    status_filter: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    types = (type.strip().lower(),) if type and type.strip() else None
    return {
        "data": EventsService(db, app_settings=cfg).list_events(
            event_types=types, scope=scope, status=status_filter, q=q
        )
    }


@router.get("/events/gallery", summary="Event gallery items (P64)")
def list_gallery(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": EventsService(db, app_settings=cfg).list_gallery()}


@router.get("/events/{slug}", summary="Event detail with schedule, speakers & fee info")
def get_event_detail(
    slug: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    item = EventsService(db, app_settings=cfg).get_event_detail(slug)
    if item is None:
        raise NotFoundError("Event not found.")
    return {"data": item}


@router.post(
    "/events/{slug}/register",
    status_code=status.HTTP_201_CREATED,
    summary="Register authenticated user for an event (P58)",
)
def register_event(
    slug: str,
    payload: EventRegisterRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    svc = EventsService(db, app_settings=cfg)
    event_obj = svc.repo.get_public_event_by_slug(slug)
    if event_obj is None:
        raise NotFoundError("Event not found.")
    reg = svc.register_for_event(event_obj, user, payload)
    return {
        "data": {
            "reference_no": reg.reference_no,
            "attendance_status": reg.attendance_status,
            "application_id": reg.application_id,
        }
    }


@router.post(
    "/events/{slug}/submissions",
    status_code=status.HTTP_201_CREATED,
    summary="Submit abstract, event paper, or speaker application (P59–P61)",
)
async def submit_event_entry(
    slug: str,
    payload: EventSubmissionCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    svc = EventsService(db, app_settings=cfg)
    event_obj = svc.repo.get_public_event_by_slug(slug)
    if event_obj is None:
        raise NotFoundError("Event not found.")
    sub = await svc.create_submission(event_obj, user, payload)
    return {"data": {"reference_no": sub.reference_no, "status": sub.status}}


@router.get("/me/event-registrations", summary="Current user's event registrations")
def my_event_registrations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    rows = EventsService(db, app_settings=cfg).repo.list_user_registrations(user.id)
    return {
        "data": [
            {
                "reference_no": r.reference_no,
                "event_title": r.event.title if r.event else "",
                "attendance_status": r.attendance_status,
                "certificate_no": r.certificate_no,
            }
            for r in rows
        ]
    }


@router.get("/me/event-submissions", summary="Current user's event abstracts/papers/speakers")
def my_event_submissions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    rows = EventsService(db, app_settings=cfg).repo.list_user_submissions(user.id)
    return {
        "data": [
            {
                "reference_no": r.reference_no,
                "submission_type": r.submission_type,
                "title": r.title,
                "status": r.status,
                "event_title": r.event.title if r.event else "",
            }
            for r in rows
        ]
    }
