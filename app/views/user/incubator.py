"""User dashboard HTML views for Incubator tracking (P106)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_crud import flash_redirect
from app.services.incubator_service import (
    VALID_MILESTONE_STATUSES,
    VERTICAL_MAP,
    IncubatorService,
)

router = APIRouter(prefix="/dashboard/incubator", tags=["user-incubator"])


@router.get("", response_model=None)
@router.get("/", response_model=None)
def user_incubator_dashboard(
    request: Request,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    startups = IncubatorService(db).list_user_startups(user)
    return render_template(
        request,
        "user/incubator.html",
        {
            "startups": startups,
            "vertical_map": VERTICAL_MAP,
            "milestone_statuses": VALID_MILESTONE_STATUSES,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/projects/{project_id}/milestones/{milestone_id}", response_model=None)
def user_incubator_milestone_update(
    project_id: int,
    milestone_id: int,
    request: Request,
    progress_pct: str = Form(default="0"),
    status: str = Form(default=""),
    notes: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    try:
        pct = int(progress_pct.strip()) if progress_pct.strip().lstrip("-").isdigit() else 0
        IncubatorService(db).update_milestone_progress(
            user,
            project_id=project_id,
            milestone_id=milestone_id,
            progress_pct=pct,
            status=status or None,
            notes=notes,
        )
    except AppError as exc:
        return flash_redirect("/dashboard/incubator", err=exc.message)
    return flash_redirect("/dashboard/incubator", msg="Milestone progress updated.")
