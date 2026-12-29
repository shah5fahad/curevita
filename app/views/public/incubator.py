"""Public HTML views for Technology Business Incubator (CBAT-TBI: P16, P98–P105)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError
from app.core.templates import render_template
from app.models.identity import User
from app.services.incubator_service import (
    INCUBATOR_STAGES,
    INCUBATOR_VERTICALS,
    VALID_STAGES,
    VERTICAL_MAP,
    IncubatorService,
)

router = APIRouter(prefix="/incubator", tags=["incubator"])


@router.get("", response_model=None)
@router.get("/", response_model=None)
def incubator_index(
    request: Request,
    vertical: str = "",
    stage: str = "",
    q: str = "",
    db: Session = Depends(get_db),
) -> Response:
    svc = IncubatorService(db)
    portfolio = svc.list_public_startups(vertical=vertical, stage=stage, q=q)
    mentors = svc.list_mentors(active_only=True)[:4]
    return render_template(
        request,
        "public/incubator/index.html",
        {
            "verticals": INCUBATOR_VERTICALS,
            "vertical_map": VERTICAL_MAP,
            "stages": list(INCUBATOR_STAGES.values()),
            "portfolio": portfolio,
            "mentors": mentors,
            "selected_vertical": vertical,
            "selected_stage": stage,
            "filter_q": q.strip(),
        },
    )


@router.get("/verticals", response_model=None)
def incubator_verticals(request: Request) -> Response:
    return render_template(
        request,
        "public/incubator/verticals.html",
        {"verticals": INCUBATOR_VERTICALS},
    )


@router.get("/pre-incubation", response_model=None)
def incubator_pre(request: Request) -> Response:
    return render_template(
        request,
        "public/incubator/stage.html",
        {
            "stage": INCUBATOR_STAGES["pre_incubation"],
            "all_stages": list(INCUBATOR_STAGES.values()),
        },
    )


@router.get("/core-incubation", response_model=None)
def incubator_core(request: Request) -> Response:
    return render_template(
        request,
        "public/incubator/stage.html",
        {
            "stage": INCUBATOR_STAGES["core_incubation"],
            "all_stages": list(INCUBATOR_STAGES.values()),
        },
    )


@router.get("/scale-up", response_model=None)
def incubator_scale_up(request: Request) -> Response:
    return render_template(
        request,
        "public/incubator/stage.html",
        {"stage": INCUBATOR_STAGES["scale_up"], "all_stages": list(INCUBATOR_STAGES.values())},
    )


@router.get("/mentorship", response_model=None)
def incubator_mentorship(
    request: Request,
    vertical: str = "",
    db: Session = Depends(get_db),
) -> Response:
    mentors = IncubatorService(db).list_mentors(vertical=vertical, active_only=True)
    return render_template(
        request,
        "public/incubator/mentors.html",
        {
            "mentors": mentors,
            "verticals": INCUBATOR_VERTICALS,
            "vertical_map": VERTICAL_MAP,
            "selected_vertical": vertical,
        },
    )


@router.get("/apply", response_model=None)
def incubator_apply_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    return render_template(
        request,
        "public/incubator/apply.html",
        {
            "verticals": INCUBATOR_VERTICALS,
            "stages": VALID_STAGES,
            "stage_info": INCUBATOR_STAGES,
            "created_startup": None,
            "error": None,
        },
    )


@router.post("/apply", response_model=None)
def incubator_apply_post(
    request: Request,
    name: str = Form(default=""),
    vertical: str = Form(default=""),
    stage: str = Form(default="pre_incubation"),
    website_url: str = Form(default=""),
    summary: str = Form(default=""),
    founder_name: str = Form(default=""),
    founder_role: str = Form(default=""),
    founder_email: str = Form(default=""),
    founder_linkedin: str = Form(default=""),
    founder_bio: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    founders = []
    if founder_name.strip():
        founders.append(
            {
                "full_name": founder_name,
                "role_title": founder_role,
                "email": founder_email or user.email,
                "linkedin_url": founder_linkedin,
                "bio": founder_bio,
            }
        )
    try:
        startup = IncubatorService(db).apply_startup(
            user,
            name=name,
            vertical=vertical,
            stage=stage,
            summary=summary,
            website_url=website_url,
            founders=founders,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/incubator/apply.html",
            {
                "verticals": INCUBATOR_VERTICALS,
                "stages": VALID_STAGES,
                "stage_info": INCUBATOR_STAGES,
                "created_startup": None,
                "error": exc.message,
            },
            status_code=400,
        )
    return render_template(
        request,
        "public/incubator/apply.html",
        {
            "verticals": INCUBATOR_VERTICALS,
            "stages": VALID_STAGES,
            "stage_info": INCUBATOR_STAGES,
            "created_startup": startup,
            "error": None,
        },
    )


@router.get("/projects/new", response_model=None)
def incubator_project_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    my_startups = IncubatorService(db).list_user_startups(user)
    return render_template(
        request,
        "public/incubator/project_form.html",
        {"my_startups": my_startups, "created_project": None, "error": None},
    )


@router.post("/projects/new", response_model=None)
def incubator_project_post(
    request: Request,
    startup_id: str = Form(default=""),
    title: str = Form(default=""),
    summary: str = Form(default=""),
    ip_status: str = Form(default="Pending Assessment"),
    funding_info: str = Form(default=""),
    commercialization_stage: str = Form(default="Concept / Lab Validation"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = IncubatorService(db)
    my_startups = svc.list_user_startups(user)
    try:
        sid = int(startup_id) if startup_id.strip().isdigit() else 0
        if sid <= 0:
            raise AppError("Please select one of your startups.")
        proj = svc.submit_project(
            user,
            startup_id=sid,
            title=title,
            summary=summary,
            ip_status=ip_status,
            funding_info=funding_info,
            commercialization_stage=commercialization_stage,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/incubator/project_form.html",
            {"my_startups": my_startups, "created_project": None, "error": exc.message},
            status_code=400,
        )
    return render_template(
        request,
        "public/incubator/project_form.html",
        {"my_startups": my_startups, "created_project": proj, "error": None},
    )
