"""Public HTML views for Awards & Nominations (P08, P65–P74)."""

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import (
    get_app_settings,
    get_optional_user,
    require_login_redirect,
)
from app.core.exceptions import AppError, NotFoundError
from app.core.templates import render_template
from app.models.identity import User
from app.schemas.awards import NominationCreate
from app.services.awards_service import AwardsService

router = APIRouter(prefix="/awards", tags=["awards-pages"])


@router.get("", response_class=HTMLResponse)
def awards_index(
    request: Request,
    type: str = "",  # noqa: A002
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = AwardsService(db, app_settings=cfg)
    return render_template(
        request,
        "public/awards/index.html",
        {
            "breadcrumbs": [{"label": "Awards", "url": ""}],
            "awards": svc.list_awards(award_type=type or None),
            "selected_type": type,
        },
    )


@router.get("/categories", response_class=HTMLResponse)
def awards_categories(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = AwardsService(db, app_settings=cfg)
    return render_template(
        request,
        "public/awards/categories.html",
        {
            "breadcrumbs": [
                {"label": "Awards", "url": "/awards"},
                {"label": "Categories & Tracks", "url": ""},
            ],
            "categories": svc.list_categories_grouped(),
        },
    )


@router.get("/honorary-doctorate", response_class=HTMLResponse)
def honorary_doctorate_page(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = AwardsService(db, app_settings=cfg)
    honorary = svc.list_awards(award_type="honorary_doctorate")
    return render_template(
        request,
        "public/awards/honorary.html",
        {
            "breadcrumbs": [
                {"label": "Awards", "url": "/awards"},
                {"label": "Honorary Doctorate", "url": ""},
            ],
            "award": honorary[0] if honorary else None,
        },
    )


@router.get("/track", response_class=HTMLResponse)
def awards_track_page(
    request: Request,
    ref: str = "",
    email: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    result = None
    error = None
    if ref.strip() and email.strip():
        result = AwardsService(db, app_settings=cfg).track_nomination(ref, email)
        if result is None:
            error = "No matching nomination was found for that reference number and email."
    return render_template(
        request,
        "public/awards/track.html",
        {
            "breadcrumbs": [
                {"label": "Awards", "url": "/awards"},
                {"label": "Track Nomination", "url": ""},
            ],
            "ref": ref,
            "email": email,
            "result": result,
            "error": error,
        },
    )


@router.get("/winners", response_class=HTMLResponse)
def awards_winners_page(
    request: Request,
    year: str = "",
    award: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    parsed_year = int(year.strip()) if year.strip().isdigit() else None
    data = AwardsService(db, app_settings=cfg).list_winners(
        year=parsed_year, award_slug=award or None
    )
    return render_template(
        request,
        "public/awards/winners.html",
        {
            "breadcrumbs": [
                {"label": "Awards", "url": "/awards"},
                {"label": "Winners", "url": ""},
            ],
            "winners": data["items"],
            "years": data["years"],
            "awards": data["awards"],
            "selected_year": parsed_year,
            "selected_award": award,
        },
    )


@router.get("/{slug}", response_class=HTMLResponse)
def award_detail(
    slug: str,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    award = AwardsService(db, app_settings=cfg).get_award_detail(slug)
    if award is None:
        raise NotFoundError("Award not found.")
    return render_template(
        request,
        "public/awards/detail.html",
        {
            "breadcrumbs": [
                {"label": "Awards", "url": "/awards"},
                {"label": award["title"], "url": ""},
            ],
            "award": award,
        },
    )


@router.get("/{slug}/nominate", response_model=None)
def award_nominate_page(
    slug: str,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    award = AwardsService(db, app_settings=cfg).get_award_detail(slug)
    if award is None:
        raise NotFoundError("Award not found.")
    return render_template(
        request,
        "public/awards/nominate.html",
        {
            "breadcrumbs": [
                {"label": "Awards", "url": "/awards"},
                {"label": award["title"], "url": f"/awards/{award['slug']}"},
                {"label": "Nominate", "url": ""},
            ],
            "award": award,
            "form": {
                "nominee_type": "individual",
                "nominee_name": user.full_name,
                "nominee_email": user.email,
                "organization": user.organization,
            },
            "reference_no": None,
            "error": None,
        },
    )


@router.post("/{slug}/nominate", response_model=None)
async def award_nominate_submit(
    slug: str,
    request: Request,
    category_id: str = Form(default=""),
    nominee_type: str = Form(default="individual"),
    nominee_name: str = Form(default=""),
    nominee_email: str = Form(default=""),
    organization: str = Form(default=""),
    statement: str = Form(default=""),
    document: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = AwardsService(db, app_settings=cfg)
    award_obj = svc.repo.get_public_award_by_slug(slug)
    if award_obj is None:
        raise NotFoundError("Award not found.")
    award_data = svc.serialize_award(award_obj)
    form_data = {
        "category_id": category_id,
        "nominee_type": nominee_type,
        "nominee_name": nominee_name,
        "nominee_email": nominee_email,
        "organization": organization,
        "statement": statement,
    }
    try:
        parsed_cat = int(category_id.strip()) if category_id.strip().isdigit() else None
        payload = NominationCreate(
            category_id=parsed_cat,
            nominee_type=nominee_type,  # type: ignore[arg-type]
            nominee_name=nominee_name,
            nominee_email=nominee_email,
            organization=organization,
            statement=statement,
        )
        uploads = [document] if document is not None and document.filename else None
        nom = await svc.submit_nomination(award_obj, user, payload, uploads=uploads)
    except ValidationError as exc:
        return render_template(
            request,
            "public/awards/nominate.html",
            {
                "breadcrumbs": [
                    {"label": "Awards", "url": "/awards"},
                    {"label": award_data["title"], "url": f"/awards/{award_data['slug']}"},
                    {"label": "Nominate", "url": ""},
                ],
                "award": award_data,
                "form": form_data,
                "reference_no": None,
                "error": exc.errors()[0].get("msg", "Invalid nomination input."),
            },
            status_code=422,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/awards/nominate.html",
            {
                "breadcrumbs": [
                    {"label": "Awards", "url": "/awards"},
                    {"label": award_data["title"], "url": f"/awards/{award_data['slug']}"},
                    {"label": "Nominate", "url": ""},
                ],
                "award": award_data,
                "form": form_data,
                "reference_no": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )
    return render_template(
        request,
        "public/awards/nominate.html",
        {
            "breadcrumbs": [
                {"label": "Awards", "url": "/awards"},
                {"label": award_data["title"], "url": f"/awards/{award_data['slug']}"},
                {"label": "Nominate", "url": ""},
            ],
            "award": award_data,
            "form": {},
            "reference_no": nom.reference_no,
            "message": "Your award nomination has been submitted.",
            "error": None,
        },
    )
