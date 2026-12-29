"""Admin HTML views for ADM20 Technology Business Incubator management (cms.manage)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_crud import build_csv_response, flash_redirect
from app.services.incubator_service import (
    INCUBATOR_VERTICALS,
    VALID_PROJECT_STATUSES,
    VALID_STAGES,
    VALID_STARTUP_STATUSES,
    VERTICAL_MAP,
    IncubatorService,
)

router = APIRouter(prefix="/admin/incubator", tags=["admin-incubator"])


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "cms.manage" in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to manage the incubator.")


def _to_bool(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "on", "yes")


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_incubator_index(
    request: Request,
    q: str = "",
    vertical: str = "",
    stage: str = "",
    status: str = "",
    edit_mentor: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    svc = IncubatorService(db)
    startups = svc.list_all_startups(vertical=vertical, stage=stage, status=status, q=q)
    mentors = svc.list_mentors(active_only=False)
    projects = svc.list_all_projects()
    editing_mentor = (
        next((m for m in mentors if m.id == edit_mentor), None) if edit_mentor else None
    )
    return render_template(
        request,
        "admin/incubator.html",
        {
            "startups": startups,
            "mentors": mentors,
            "projects": projects,
            "editing_mentor": editing_mentor,
            "verticals": INCUBATOR_VERTICALS,
            "vertical_map": VERTICAL_MAP,
            "vertical_options": [
                {"value": v["key"], "label": v["name"]} for v in INCUBATOR_VERTICALS
            ],
            "stage_options": [
                {"value": s, "label": s.replace("_", " ").title()} for s in VALID_STAGES
            ],
            "startup_status_options": [
                {"value": s, "label": s.title()} for s in VALID_STARTUP_STATUSES
            ],
            "stages": VALID_STAGES,
            "startup_statuses": VALID_STARTUP_STATUSES,
            "project_statuses": VALID_PROJECT_STATUSES,
            "filter_q": q.strip(),
            "selected_vertical": vertical,
            "selected_stage": stage,
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/startups/{startup_id}/update", response_model=None)
def admin_startup_update(
    startup_id: int,
    request: Request,
    status: str = Form(default="applied"),
    stage: str = Form(default="pre_incubation"),
    is_public: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        row = IncubatorService(db).update_startup_admin(
            user,
            startup_id=startup_id,
            status=status,
            stage=stage,
            is_public=_to_bool(is_public),
        )
    except AppError as exc:
        return flash_redirect("/admin/incubator", err=exc.message)
    return flash_redirect("/admin/incubator", msg=f"Startup '{row.name}' updated.")


@router.post("/startups/{startup_id}/delete", response_model=None)
def admin_startup_delete(
    startup_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        IncubatorService(db).delete_startup(user, startup_id)
    except AppError as exc:
        return flash_redirect("/admin/incubator", err=exc.message)
    return flash_redirect("/admin/incubator", msg="Startup removed.")


@router.post("/mentors", response_model=None)
def admin_mentor_save(
    request: Request,
    mentor_id: str = Form(default=""),
    full_name: str = Form(default=""),
    expertise: str = Form(default=""),
    vertical: str = Form(default=""),
    affiliation: str = Form(default=""),
    bio: str = Form(default=""),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(mentor_id) if mentor_id.strip().isdigit() else None
        IncubatorService(db).save_mentor(
            user,
            mentor_id=parsed_id,
            full_name=full_name,
            expertise=expertise,
            vertical=vertical,
            affiliation=affiliation,
            bio=bio,
            is_active=_to_bool(is_active),
        )
    except AppError as exc:
        return flash_redirect("/admin/incubator", err=exc.message)
    return flash_redirect("/admin/incubator", msg="Mentor saved.")


@router.post("/mentors/{mentor_id}/delete", response_model=None)
def admin_mentor_delete(
    mentor_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        IncubatorService(db).delete_mentor(user, mentor_id)
    except AppError as exc:
        return flash_redirect("/admin/incubator", err=exc.message)
    return flash_redirect("/admin/incubator", msg="Mentor deleted.")


@router.post("/projects/{project_id}/update", response_model=None)
def admin_project_update(
    project_id: int,
    request: Request,
    ip_status: str = Form(default=""),
    funding_info: str = Form(default=""),
    commercialization_stage: str = Form(default=""),
    status: str = Form(default="active"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        row = IncubatorService(db).update_project_tracking(
            user,
            project_id=project_id,
            ip_status=ip_status,
            funding_info=funding_info,
            commercialization_stage=commercialization_stage,
            status=status,
        )
    except AppError as exc:
        return flash_redirect("/admin/incubator", err=exc.message)
    return flash_redirect("/admin/incubator", msg=f"Project '{row.title}' updated.")


@router.post("/projects/{project_id}/mentors", response_model=None)
def admin_project_assign_mentor(
    project_id: int,
    request: Request,
    mentor_id: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        mid = int(mentor_id) if mentor_id.strip().isdigit() else 0
        if mid <= 0:
            raise AppError("Please select a mentor.")
        IncubatorService(db).assign_mentor(user, project_id, mid)
    except AppError as exc:
        return flash_redirect("/admin/incubator", err=exc.message)
    return flash_redirect("/admin/incubator", msg="Mentor assigned to project.")


@router.post("/projects/{project_id}/mentors/{mentor_id}/remove", response_model=None)
def admin_project_unassign_mentor(
    project_id: int,
    mentor_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    IncubatorService(db).remove_mentor_assignment(user, project_id, mentor_id)
    return flash_redirect("/admin/incubator", msg="Mentor unassigned.")


@router.post("/projects/{project_id}/milestones", response_model=None)
def admin_project_add_milestone(
    project_id: int,
    request: Request,
    title: str = Form(default=""),
    due_date: str = Form(default=""),
    notes: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        IncubatorService(db).add_milestone(
            user,
            project_id=project_id,
            title=title,
            due_date=due_date or None,
            notes=notes,
        )
    except AppError as exc:
        return flash_redirect("/admin/incubator", err=exc.message)
    return flash_redirect("/admin/incubator", msg="Milestone added.")


@router.post("/milestones/{milestone_id}/delete", response_model=None)
def admin_milestone_delete(
    milestone_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        IncubatorService(db).delete_milestone(user, milestone_id)
    except AppError as exc:
        return flash_redirect("/admin/incubator", err=exc.message)
    return flash_redirect("/admin/incubator", msg="Milestone deleted.")


@router.get("/startups/export", response_model=None)
def admin_startups_export(
    request: Request,
    vertical: str = "",
    stage: str = "",
    status: str = "",
    q: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    items = IncubatorService(db).list_all_startups(
        vertical=vertical, stage=stage, status=status, q=q
    )
    rows = [
        [
            s.slug,
            s.name,
            VERTICAL_MAP.get(s.vertical, {}).get("name", s.vertical),
            s.stage,
            s.status,
            "Yes" if s.is_public else "No",
            ", ".join(f.full_name for f in (s.founders or [])),
        ]
        for s in items
    ]
    return build_csv_response(
        ["Slug", "Name", "Vertical", "Stage", "Status", "Public", "Founders"],
        rows,
        filename="incubator-startups.csv",
    )
