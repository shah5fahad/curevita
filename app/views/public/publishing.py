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
from app.schemas.publishing import BookAuthorEntry, BookRegistrationCreate, PublishingEnquiryCreate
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


def _empty_author_entry() -> dict[str, object]:
    return {
        "name": "",
        "organization": "",
        "orcid": "",
        "email": "",
        "whatsapp": "",
        "mailing_address": "",
        "short_profile": "",
        "is_corresponding": False,
    }


def _collect_author_entries(
    names: list[str],
    organizations: list[str],
    orcids: list[str],
    emails: list[str],
    whatsapps: list[str],
    mailing_addresses: list[str],
    short_profiles: list[str],
    corresponding_idx: int | None = None,
) -> list[dict[str, object]]:
    total = max(
        len(names),
        len(organizations),
        len(orcids),
        len(emails),
        len(whatsapps),
        len(mailing_addresses),
        len(short_profiles),
        0,
    )

    def _at(items: list[str], idx: int) -> str:
        return items[idx].strip() if idx < len(items) else ""

    rows: list[dict[str, object]] = []
    for i in range(total):
        entry: dict[str, object] = {
            "name": _at(names, i),
            "organization": _at(organizations, i),
            "orcid": _at(orcids, i),
            "email": _at(emails, i),
            "whatsapp": _at(whatsapps, i),
            "mailing_address": _at(mailing_addresses, i),
            "short_profile": _at(short_profiles, i),
            "is_corresponding": corresponding_idx is not None and i == corresponding_idx,
        }
        if any(entry[k] for k in entry if k != "is_corresponding"):
            rows.append(entry)
    return rows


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
            "form": {
                "format": "paperback",
                "language": "English",
                "package_slug": package,
                "authors": [],
            },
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
    author_name: list[str] = Form(default=[]),
    author_organization: list[str] = Form(default=[]),
    author_orcid: list[str] = Form(default=[]),
    author_email: list[str] = Form(default=[]),
    author_whatsapp: list[str] = Form(default=[]),
    author_mailing_address: list[str] = Form(default=[]),
    author_profile: list[str] = Form(default=[]),
    corresponding_author_index: str = Form(default=""),
    synopsis: str = Form(default=""),
    package_slug: str = Form(default=""),
    website: str = Form(default=""),
    document: UploadFile | None = File(default=None),
    payment_proof: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = PublishingService(db, app_settings=cfg)
    packages = svc.list_packages()
    corr_idx: int | None = None
    if corresponding_author_index.strip().isdigit():
        corr_idx = int(corresponding_author_index.strip())

    raw_authors = _collect_author_entries(
        author_name,
        author_organization,
        author_orcid,
        author_email,
        author_whatsapp,
        author_mailing_address,
        author_profile,
        corresponding_idx=corr_idx,
    )
    form_data = {
        "working_title": working_title,
        "subtitle": subtitle,
        "genre_subject": genre_subject,
        "format": book_format,
        "estimated_pages": estimated_pages,
        "language": language,
        "authors": raw_authors,
        "synopsis": synopsis,
        "package_slug": package_slug,
    }
    try:
        if not raw_authors:
            raise ValueError("Please add at least one author with all required details.")
        if len(raw_authors) > 5:
            raise ValueError("You can add a maximum of 5 authors.")
        if sum(1 for a in raw_authors if a.get("is_corresponding")) != 1:
            raise ValueError("Please select exactly one corresponding author.")
        parsed_authors = [BookAuthorEntry(**entry) for entry in raw_authors]  # type: ignore[arg-type]
        parsed_pages = int(estimated_pages.strip()) if estimated_pages.strip() else None
        payload = BookRegistrationCreate(
            working_title=working_title,
            subtitle=subtitle,
            genre_subject=genre_subject,
            format=book_format,  # type: ignore[arg-type]
            estimated_pages=parsed_pages,
            language=language,
            authors=parsed_authors,
            synopsis=synopsis,
            package_slug=package_slug,
            website=website,
        )
        reg = await svc.create_book_registration(
            payload,
            user=user,
            proposal_file=document,
            payment_proof_file=payment_proof,
            require_documents=True,
        )
    except (ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            first = exc.errors()[0]
            loc = ".".join(str(p) for p in first.get("loc", ()))
            raw_msg = str(first.get("msg", "Invalid registration details."))
            msg = f"{loc.replace('_', ' ').title()}: {raw_msg}" if loc else raw_msg
        else:
            msg = (
                str(exc)
                if "author" in str(exc).lower()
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
            "form": {"authors": []},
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
