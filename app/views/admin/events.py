"""Admin HTML views for ADM07 Events Management (CRUD, registrations, submissions, speakers)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_crud import build_csv_response, flash_redirect
from app.services.admin_events_service import (
    VALID_EVENT_MODES,
    VALID_EVENT_SCOPES,
    VALID_EVENT_STATUSES,
    VALID_EVENT_TYPES,
    VALID_SUBMISSION_STATUSES,
    AdminEventsService,
)
from app.services.events_service import VALID_ATTENDANCE, EventsService

router = APIRouter(prefix="/admin/events", tags=["admin-events"])


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "events.manage" in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to manage events.")


def _to_int(raw: str, default: int = 0) -> int:
    try:
        return int(raw.strip())
    except (ValueError, AttributeError):
        return default


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_events_index(
    request: Request,
    q: str = "",
    event_type: str = "",
    status: str = "",
    event_id: int | None = None,
    new: int = 0,
    edit: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    svc = AdminEventsService(db)
    paged = svc.list_events(q=q, event_type=event_type, status=status, page=1, per_page=100)
    events = paged.items
    editing = svc.get_event_full(edit) if edit else None
    selected = None
    if editing is not None:
        selected = editing
    elif event_id:
        selected = svc.get_event_full(event_id)
    elif events and not new:
        selected = svc.get_event_full(events[0].id)

    registrations = svc.list_registration_rows(selected.id) if selected else []
    submissions = svc.list_submission_rows(selected.id) if selected else []
    return render_template(
        request,
        "admin/events.html",
        {
            "events": events,
            "selected_event": selected,
            "editing": editing,
            "show_create_form": bool(new),
            "registrations": registrations,
            "submissions": submissions,
            "attendance_options": VALID_ATTENDANCE,
            "event_types": VALID_EVENT_TYPES,
            "event_scopes": VALID_EVENT_SCOPES,
            "event_modes": VALID_EVENT_MODES,
            "event_statuses": VALID_EVENT_STATUSES,
            "submission_statuses": VALID_SUBMISSION_STATUSES,
            "filter_q": q.strip(),
            "selected_type": event_type,
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("", response_model=None)
def admin_event_save(
    request: Request,
    event_id: str = Form(default=""),
    title: str = Form(default=""),
    slug: str = Form(default=""),
    event_type: str = Form(default="conference"),
    scope: str = Form(default="national"),
    mode: str = Form(default="hybrid"),
    venue: str = Form(default=""),
    summary: str = Form(default=""),
    description_html: str = Form(default=""),
    start_date: str = Form(default=""),
    end_date: str = Form(default=""),
    registration_deadline: str = Form(default=""),
    abstract_deadline: str = Form(default=""),
    fee_amount: str = Form(default=""),
    fee_currency: str = Form(default="INR"),
    fee_note: str = Form(default=""),
    is_free: str = Form(default=""),
    status: str = Form(default="upcoming"),
    is_featured: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(event_id) if event_id.strip().isdigit() else None
        row = AdminEventsService(db).save_event(
            user,
            event_id=parsed_id,
            title=title,
            slug=slug,
            event_type=event_type,
            scope=scope,
            mode=mode,
            venue=venue,
            summary=summary,
            description_html=description_html,
            start_date=start_date or None,
            end_date=end_date or None,
            registration_deadline=registration_deadline or None,
            abstract_deadline=abstract_deadline or None,
            fee_amount=fee_amount,
            fee_currency=fee_currency,
            fee_note=fee_note,
            is_free=is_free.lower() in ("1", "true", "on", "yes"),
            status=status,
            is_featured=is_featured.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return flash_redirect("/admin/events", err=exc.message)
    return flash_redirect(f"/admin/events?event_id={row.id}", msg="Event saved successfully.")


@router.post("/{event_id}/delete", response_model=None)
def admin_event_delete(
    event_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminEventsService(db).delete_event(user, event_id)
    return flash_redirect("/admin/events", msg="Event deleted.")


@router.post("/registrations/{registration_id}/attendance", response_model=None)
def admin_event_attendance_update(
    registration_id: int,
    request: Request,
    attendance_status: str = Form(default="attended"),
    event_id: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    EventsService(db).update_attendance(registration_id, attendance_status, actor=user)
    target = f"/admin/events?event_id={event_id}" if event_id.strip().isdigit() else "/admin/events"
    return flash_redirect(target, msg=f"Attendance updated to {attendance_status}.")


@router.post("/registrations/{registration_id}/certificate", response_model=None)
def admin_event_certificate_issue(
    registration_id: int,
    request: Request,
    event_id: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    cert = EventsService(db).issue_event_certificate(registration_id, actor=user)
    target = f"/admin/events?event_id={event_id}" if event_id.strip().isdigit() else "/admin/events"
    return flash_redirect(target, msg=f"Issued certificate {cert.certificate_no}.")


@router.post("/{event_id}/certificates/bulk", response_model=None)
def admin_event_certificates_bulk(
    event_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    issued = AdminEventsService(db).issue_bulk_certificates(user, event_id)
    return flash_redirect(
        f"/admin/events?event_id={event_id}",
        msg=f"Issued {issued} certificate(s) for attended participants.",
    )


@router.post("/submissions/{submission_id}/status", response_model=None)
def admin_event_submission_status(
    submission_id: int,
    request: Request,
    status: str = Form(default="under_review"),
    event_id: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    target = f"/admin/events?event_id={event_id}" if event_id.strip().isdigit() else "/admin/events"
    try:
        row = AdminEventsService(db).update_submission_status(user, submission_id, status)
    except AppError as exc:
        return flash_redirect(target, err=exc.message)
    return flash_redirect(target, msg=f"Submission {row.reference_no} marked {row.status}.")


@router.post("/{event_id}/speakers", response_model=None)
def admin_event_speaker_add(
    event_id: int,
    request: Request,
    full_name: str = Form(default=""),
    role_label: str = Form(default="Speaker"),
    affiliation: str = Form(default=""),
    bio: str = Form(default=""),
    sort_order: str = Form(default="0"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminEventsService(db).add_speaker(
            user,
            event_id=event_id,
            full_name=full_name,
            role_label=role_label,
            affiliation=affiliation,
            bio=bio,
            sort_order=_to_int(sort_order, 0),
        )
    except AppError as exc:
        return flash_redirect(f"/admin/events?event_id={event_id}", err=exc.message)
    return flash_redirect(f"/admin/events?event_id={event_id}", msg="Speaker added.")


@router.post("/speakers/{speaker_id}/delete", response_model=None)
def admin_event_speaker_delete(
    speaker_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    sp = AdminEventsService(db).delete_speaker(user, speaker_id)
    return flash_redirect(f"/admin/events?event_id={sp.event_id}", msg="Speaker removed.")


@router.post("/{event_id}/sessions", response_model=None)
def admin_event_session_add(
    event_id: int,
    request: Request,
    title: str = Form(default=""),
    track: str = Form(default=""),
    speaker_name: str = Form(default=""),
    session_start: str = Form(default=""),
    sort_order: str = Form(default="0"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminEventsService(db).add_session(
            user,
            event_id=event_id,
            title=title,
            track=track,
            speaker_name=speaker_name,
            session_start=session_start or None,
            sort_order=_to_int(sort_order, 0),
        )
    except AppError as exc:
        return flash_redirect(f"/admin/events?event_id={event_id}", err=exc.message)
    return flash_redirect(f"/admin/events?event_id={event_id}", msg="Session added.")


@router.post("/sessions/{session_id}/delete", response_model=None)
def admin_event_session_delete(
    session_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    s = AdminEventsService(db).delete_session(user, session_id)
    return flash_redirect(f"/admin/events?event_id={s.event_id}", msg="Session removed.")


@router.get("/{event_id}/registrations/export", response_model=None)
def admin_event_registrations_export(
    event_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    regs = AdminEventsService(db).list_registration_rows(event_id)
    rows = [
        [
            r.reference_no,
            r.participant_name,
            r.participant_email,
            r.organization,
            r.ticket_type,
            r.attendance_status,
            r.certificate_no,
        ]
        for r in regs
    ]
    return build_csv_response(
        ["reference_no", "name", "email", "organization", "ticket_type", "attendance", "cert_no"],
        rows,
        filename=f"event-{event_id}-registrations.csv",
    )


@router.get("/{event_id}/submissions/export", response_model=None)
def admin_event_submissions_export(
    event_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    subs = AdminEventsService(db).list_submission_rows(event_id)
    rows = [
        [
            s.reference_no,
            s.submission_type,
            s.title,
            s.presenting_author,
            s.track,
            s.presentation_type,
            s.status,
        ]
        for s in subs
    ]
    return build_csv_response(
        ["reference_no", "type", "title", "author", "track", "presentation", "status"],
        rows,
        filename=f"event-{event_id}-submissions.csv",
    )
