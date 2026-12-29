"""Public HTML views for Writing & Publishing (P05, P32–P44)."""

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
from app.schemas.publishing import BookRegistrationCreate, PublishingEnquiryCreate
from app.services.publishing_service import BOOK_FORMAT_OPTIONS, PublishingService

router = APIRouter(prefix="/publishing", tags=["publishing-pages"])


@router.get("", response_class=HTMLResponse)
def publishing_index(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = PublishingService(db, app_settings=cfg)
    return render_template(
        request,
        "public/publishing/index.html",
        {
            "breadcrumbs": [{"label": "Writing & Publishing", "url": ""}],
            "services": svc.list_services(),
            "packages": svc.list_packages()[:3],
            "spotlight_authors": svc.list_authors(spotlight_only=True)[:3],
        },
    )


@router.get("/packages", response_class=HTMLResponse)
def publishing_packages_page(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = PublishingService(db, app_settings=cfg)
    return render_template(
        request,
        "public/publishing/packages.html",
        {
            "breadcrumbs": [
                {"label": "Writing & Publishing", "url": "/publishing"},
                {"label": "Packages & Pricing", "url": ""},
            ],
            "packages": svc.list_packages(),
        },
    )


@router.get("/authors", response_class=HTMLResponse)
def publishing_authors_page(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = PublishingService(db, app_settings=cfg)
    return render_template(
        request,
        "public/publishing/authors.html",
        {
            "breadcrumbs": [
                {"label": "Writing & Publishing", "url": "/publishing"},
                {"label": "Author Spotlight", "url": ""},
            ],
            "authors": svc.list_authors(),
        },
    )


@router.get("/guidelines", response_class=HTMLResponse)
def publishing_guidelines_page(request: Request) -> HTMLResponse:
    return render_template(
        request,
        "public/publishing/guidelines.html",
        {
            "breadcrumbs": [
                {"label": "Writing & Publishing", "url": "/publishing"},
                {"label": "Publication Guidelines", "url": ""},
            ],
        },
    )


@router.get("/enquiry", response_class=HTMLResponse)
def publishing_enquiry_page(
    request: Request,
    service: str = "",
    package: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = PublishingService(db, app_settings=cfg)
    selected = [service] if service else []
    form = {
        "full_name": user.full_name if user else "",
        "email": user.email if user else "",
        "mobile": user.mobile if user else "",
        "organization": user.organization if user else "",
        "country": user.country if user else "India",
        "preferred_package": package,
        "selected_services": selected,
    }
    return render_template(
        request,
        "public/publishing/enquiry.html",
        {
            "breadcrumbs": [
                {"label": "Writing & Publishing", "url": "/publishing"},
                {"label": "Enquiry Form", "url": ""},
            ],
            "services": svc.list_services(),
            "packages": svc.list_packages(),
            "form": form,
            "reference_no": None,
            "error": None,
        },
    )


@router.post("/enquiry", response_model=None)
async def publishing_enquiry_submit(
    request: Request,
    full_name: str = Form(default=""),
    email: str = Form(default=""),
    mobile: str = Form(default=""),
    designation: str = Form(default=""),
    organization: str = Form(default=""),
    country: str = Form(default="India"),
    selected_services: list[str] = Form(default=[]),
    preferred_package: str = Form(default=""),
    working_title: str = Form(default=""),
    discipline: str = Form(default=""),
    word_count: str = Form(default=""),
    target_timeline: str = Form(default=""),
    research_summary: str = Form(default=""),
    formatting_style: str = Form(default=""),
    target_audience: str = Form(default=""),
    special_requirements: str = Form(default=""),
    declaration_accepted: str = Form(default=""),
    website: str = Form(default=""),
    document: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    svc = PublishingService(db, app_settings=cfg)
    services = svc.list_services()
    packages = svc.list_packages()
    form_data = {
        "full_name": full_name,
        "email": email,
        "mobile": mobile,
        "designation": designation,
        "organization": organization,
        "country": country,
        "selected_services": selected_services,
        "preferred_package": preferred_package,
        "working_title": working_title,
        "discipline": discipline,
        "word_count": word_count,
        "target_timeline": target_timeline,
        "research_summary": research_summary,
        "formatting_style": formatting_style,
        "target_audience": target_audience,
        "special_requirements": special_requirements,
    }
    try:
        parsed_words = int(word_count.strip()) if word_count.strip() else None
        payload = PublishingEnquiryCreate(
            full_name=full_name,
            email=email,
            mobile=mobile,
            designation=designation,
            organization=organization,
            country=country,
            selected_services=selected_services,
            preferred_package=preferred_package,
            working_title=working_title,
            discipline=discipline,
            word_count=parsed_words,
            target_timeline=target_timeline,
            research_summary=research_summary,
            formatting_style=formatting_style,
            target_audience=target_audience,
            special_requirements=special_requirements,
            declaration_accepted=declaration_accepted.lower() in ("1", "true", "on", "yes"),
            website=website,
        )
        uploads = [document] if document is not None and document.filename else None
        enquiry = await svc.create_enquiry(
            payload,
            user_id=user.id if user is not None else None,
            uploads=uploads,
        )
    except (ValidationError, ValueError) as exc:
        msg = (
            exc.errors()[0].get("msg", "Invalid enquiry input.")
            if isinstance(exc, ValidationError)
            else "Enter a valid numeric word count."
        )
        return render_template(
            request,
            "public/publishing/enquiry.html",
            {
                "breadcrumbs": [
                    {"label": "Writing & Publishing", "url": "/publishing"},
                    {"label": "Enquiry Form", "url": ""},
                ],
                "services": services,
                "packages": packages,
                "form": form_data,
                "reference_no": None,
                "error": msg,
            },
            status_code=422,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/publishing/enquiry.html",
            {
                "breadcrumbs": [
                    {"label": "Writing & Publishing", "url": "/publishing"},
                    {"label": "Enquiry Form", "url": ""},
                ],
                "services": services,
                "packages": packages,
                "form": form_data,
                "reference_no": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )

    return render_template(
        request,
        "public/publishing/enquiry.html",
        {
            "breadcrumbs": [
                {"label": "Writing & Publishing", "url": "/publishing"},
                {"label": "Enquiry Form", "url": ""},
            ],
            "services": services,
            "packages": packages,
            "form": {},
            "reference_no": enquiry.reference_no if enquiry else "RECEIVED",
            "message": "Your writing and publishing enquiry has been submitted.",
            "error": None,
        },
    )


@router.get("/book-registration", response_model=None)
def book_registration_page(
    request: Request,
    package: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = PublishingService(db, app_settings=cfg)
    return render_template(
        request,
        "public/publishing/book_registration.html",
        {
            "breadcrumbs": [
                {"label": "Writing & Publishing", "url": "/publishing"},
                {"label": "Book Publication Registration", "url": ""},
            ],
            "format_options": BOOK_FORMAT_OPTIONS,
            "packages": svc.list_packages(),
            "form": {"format": "paperback", "language": "English", "package_slug": package},
            "reference_no": None,
            "error": None,
        },
    )


@router.post("/book-registration", response_model=None)
async def book_registration_submit(
    request: Request,
    working_title: str = Form(default=""),
    subtitle: str = Form(default=""),
    genre_subject: str = Form(default=""),
    book_format: str = Form(default="paperback"),
    estimated_pages: str = Form(default=""),
    language: str = Form(default="English"),
    co_authors: str = Form(default=""),
    synopsis: str = Form(default=""),
    package_slug: str = Form(default=""),
    website: str = Form(default=""),
    document: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = PublishingService(db, app_settings=cfg)
    packages = svc.list_packages()
    form_data = {
        "working_title": working_title,
        "subtitle": subtitle,
        "genre_subject": genre_subject,
        "format": book_format,
        "estimated_pages": estimated_pages,
        "language": language,
        "co_authors": co_authors,
        "synopsis": synopsis,
        "package_slug": package_slug,
    }
    try:
        parsed_pages = int(estimated_pages.strip()) if estimated_pages.strip() else None
        payload = BookRegistrationCreate(
            working_title=working_title,
            subtitle=subtitle,
            genre_subject=genre_subject,
            format=book_format,  # type: ignore[arg-type]
            estimated_pages=parsed_pages,
            language=language,
            co_authors=co_authors,
            synopsis=synopsis,
            package_slug=package_slug,
            website=website,
        )
        uploads = [document] if document is not None and document.filename else None
        reg = await svc.create_book_registration(payload, user=user, uploads=uploads)
    except (ValidationError, ValueError) as exc:
        msg = (
            exc.errors()[0].get("msg", "Invalid registration details.")
            if isinstance(exc, ValidationError)
            else "Enter a valid number for estimated pages."
        )
        return render_template(
            request,
            "public/publishing/book_registration.html",
            {
                "breadcrumbs": [
                    {"label": "Writing & Publishing", "url": "/publishing"},
                    {"label": "Book Publication Registration", "url": ""},
                ],
                "format_options": BOOK_FORMAT_OPTIONS,
                "packages": packages,
                "form": form_data,
                "reference_no": None,
                "error": msg,
            },
            status_code=422,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/publishing/book_registration.html",
            {
                "breadcrumbs": [
                    {"label": "Writing & Publishing", "url": "/publishing"},
                    {"label": "Book Publication Registration", "url": ""},
                ],
                "format_options": BOOK_FORMAT_OPTIONS,
                "packages": packages,
                "form": form_data,
                "reference_no": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )

    return render_template(
        request,
        "public/publishing/book_registration.html",
        {
            "breadcrumbs": [
                {"label": "Writing & Publishing", "url": "/publishing"},
                {"label": "Book Publication Registration", "url": ""},
            ],
            "format_options": BOOK_FORMAT_OPTIONS,
            "packages": packages,
            "form": {},
            "reference_no": reg.reference_no if reg else "RECEIVED",
            "message": "Your book publication registration has been submitted.",
            "error": None,
        },
    )


@router.get("/track", response_class=HTMLResponse)
def publishing_track_page(
    request: Request,
    ref: str = "",
    email: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    result = None
    error = None
    if ref.strip() and email.strip():
        result = PublishingService(db, app_settings=cfg).track_reference(ref, email)
        if result is None:
            error = "No matching enquiry or book registration was found for that reference & email."
    return render_template(
        request,
        "public/publishing/track.html",
        {
            "breadcrumbs": [
                {"label": "Writing & Publishing", "url": "/publishing"},
                {"label": "Track Enquiry", "url": ""},
            ],
            "ref": ref,
            "email": email,
            "result": result,
            "error": error,
        },
    )


@router.get("/{slug}", response_class=HTMLResponse)
def publishing_service_detail(
    slug: str,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = PublishingService(db, app_settings=cfg)
    item = svc.get_service_detail(slug)
    if item is None:
        raise NotFoundError("Publishing service not found.")
    related = [s for s in svc.list_services() if s["slug"] != item["slug"]][:4]
    return render_template(
        request,
        "public/publishing/service.html",
        {
            "breadcrumbs": [
                {"label": "Writing & Publishing", "url": "/publishing"},
                {"label": item["title"], "url": ""},
            ],
            "service": item,
            "related_services": related,
        },
    )
