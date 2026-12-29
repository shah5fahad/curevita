"""Public HTML views for Earn with Curevita (P13, P91–P97)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, NotFoundError
from app.core.templates import render_template
from app.models.identity import User
from app.services.earn_service import EARN_PROGRAMS, PROGRAM_BY_SLUG, EarnService

router = APIRouter(prefix="/earn", tags=["earn"])


@router.get("", response_model=None)
@router.get("/", response_model=None)
def earn_index(request: Request) -> Response:
    return render_template(request, "public/earn/index.html", {"programs": EARN_PROGRAMS})


@router.get("/register", response_model=None)
def earn_register_page(
    request: Request,
    program: str = "",
    user: User | None = Depends(get_optional_user),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    return render_template(
        request,
        "public/earn/register.html",
        {
            "programs": EARN_PROGRAMS,
            "selected_program": program,
            "created_affiliate": None,
            "error": None,
        },
    )


@router.post("/register", response_model=None)
def earn_register_post(
    request: Request,
    program_type: str = Form(default=""),
    notes: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    try:
        aff = EarnService(db).apply_affiliate(user, program_type=program_type, notes=notes)
    except AppError as exc:
        return render_template(
            request,
            "public/earn/register.html",
            {
                "programs": EARN_PROGRAMS,
                "selected_program": program_type,
                "created_affiliate": None,
                "error": exc.message,
            },
            status_code=400,
        )
    return render_template(
        request,
        "public/earn/register.html",
        {
            "programs": EARN_PROGRAMS,
            "selected_program": program_type,
            "created_affiliate": aff,
            "error": None,
        },
    )


@router.get("/{slug}", response_model=None)
def earn_program_detail(slug: str, request: Request) -> Response:
    spec = PROGRAM_BY_SLUG.get(slug.strip().lower())
    if spec is None:
        raise NotFoundError("Earn program page not found.")
    return render_template(
        request,
        "public/earn/detail.html",
        {"program": spec, "all_programs": EARN_PROGRAMS},
    )
