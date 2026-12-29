"""Public HTML views for Conferences & Events (P07, P54–P64)."""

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
from app.schemas.events import EventRegisterRequest, EventSubmissionCreate
from app.services.events_service import EventsService

router = APIRouter(prefix="/events", tags=["events-pages"])


def _render_list(
    request: Request,
    db: Session,
    cfg: Settings,
    *,
    heading: str,
    subtitle: str,
    event_types: tuple[str, ...] | None = None,
    scope: str = "",
    status: str = "",
    q: str = "",
    active_tab: str = "all",
) -> HTMLResponse:
    svc = EventsService(db, app_settings=cfg)
    events = svc.list_events(
        event_types=event_types,
        scope=scope or None,
        status=status or None,
        q=q or None,
    )
    return render_template(
        request,
        "public/events/list.html",
        {
            "breadcrumbs": [{"label": heading, "url": ""}],
            "heading": heading,
            "subtitle": subtitle,
            "events": events,
            "scope": scope,
            "status": status,
            "q": q,
            "active_tab": active_tab,
        },
    )


@router.get("", response_class=HTMLResponse)
def events_list(
    request: Request,
    type: str = "",  # noqa: A002
    scope: str = "",
    status: str = "",
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    types = (type.strip().lower(),) if type.strip() else None
    return _render_list(
        request,
        db,
        cfg,
        heading="Conferences & Events",
        subtitle="National and international conferences, workshops, webinars, seminars, and FDPs.",
        event_types=types,
        scope=scope,
        status=status,
        q=q,
        active_tab=type.strip().lower() or "all",
    )


@router.get("/workshops", response_class=HTMLResponse)
def workshops_list(
    request: Request,
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    return _render_list(
        request,
        db,
        cfg,
        heading="Workshops & Hands-On Sessions",
        subtitle="Practical skill-building workshops hosted by Curevita Research.",
        event_types=("workshop",),
        q=q,
        active_tab="workshop",
    )


@router.get("/webinars", response_class=HTMLResponse)
def webinars_list(
    request: Request,
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    return _render_list(
        request,
        db,
        cfg,
        heading="Webinars & Seminars",
        subtitle="Online seminars, expert talks, and live scientific discussions.",
        event_types=("webinar", "seminar"),
        q=q,
        active_tab="webinar",
    )


@router.get("/gallery", response_class=HTMLResponse)
def events_gallery(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    items = EventsService(db, app_settings=cfg).list_gallery()
    return render_template(
        request,
        "public/events/gallery.html",
        {
            "breadcrumbs": [
                {"label": "Events", "url": "/events"},
                {"label": "Event Gallery", "url": ""},
            ],
            "items": items,
        },
    )


@router.get("/{slug}", response_class=HTMLResponse)
def event_detail(
    slug: str,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = EventsService(db, app_settings=cfg)
    event = svc.get_event_detail(slug)
    if event is None:
        raise NotFoundError("Event not found.")
    return render_template(
        request,
        "public/events/detail.html",
        {
            "breadcrumbs": [
                {"label": "Events", "url": "/events"},
                {"label": event["title"], "url": ""},
            ],
            "event": event,
        },
    )


@router.get("/{slug}/register", response_model=None)
def event_register_page(
    slug: str,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = EventsService(db, app_settings=cfg)
    event = svc.get_event_detail(slug)
    if event is None:
        raise NotFoundError("Event not found.")
    existing = svc.repo.get_user_registration(event["id"], user.id)
    return render_template(
        request,
        "public/events/register.html",
        {
            "breadcrumbs": [
                {"label": "Events", "url": "/events"},
                {"label": event["title"], "url": f"/events/{event['slug']}"},
                {"label": "Register", "url": ""},
            ],
            "event": event,
            "existing_ref": existing.reference_no if existing else None,
            "form": {
                "participant_name": user.full_name,
                "organization": user.organization,
                "ticket_type": "delegate",
            },
            "reference_no": None,
            "error": None,
        },
    )


@router.post("/{slug}/register", response_model=None)
def event_register_submit(
    slug: str,
    request: Request,
    ticket_type: str = Form(default="delegate"),
    participant_name: str = Form(default=""),
    organization: str = Form(default=""),
    referral_code: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = EventsService(db, app_settings=cfg)
    event_obj = svc.repo.get_public_event_by_slug(slug)
    if event_obj is None:
        raise NotFoundError("Event not found.")
    event_data = svc.serialize_event(event_obj)
    try:
        payload = EventRegisterRequest(
            ticket_type=ticket_type,
            participant_name=participant_name,
            organization=organization,
            referral_code=referral_code,
        )
        reg = svc.register_for_event(event_obj, user, payload)
    except AppError as exc:
        return render_template(
            request,
            "public/events/register.html",
            {
                "breadcrumbs": [
                    {"label": "Events", "url": "/events"},
                    {"label": event_data["title"], "url": f"/events/{event_data['slug']}"},
                    {"label": "Register", "url": ""},
                ],
                "event": event_data,
                "existing_ref": None,
                "form": {
                    "ticket_type": ticket_type,
                    "participant_name": participant_name,
                    "organization": organization,
                    "referral_code": referral_code,
                },
                "reference_no": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )
    return render_template(
        request,
        "public/events/register.html",
        {
            "breadcrumbs": [
                {"label": "Events", "url": "/events"},
                {"label": event_data["title"], "url": f"/events/{event_data['slug']}"},
                {"label": "Register", "url": ""},
            ],
            "event": event_data,
            "existing_ref": None,
            "form": {},
            "reference_no": reg.reference_no,
            "message": "Your event registration has been recorded.",
            "error": None,
        },
    )


def _render_submission_page(
    request: Request,
    db: Session,
    cfg: Settings,
    slug: str,
    submission_type: str,
    user: User | None,
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = EventsService(db, app_settings=cfg)
    event = svc.get_event_detail(slug)
    if event is None:
        raise NotFoundError("Event not found.")
    titles = {
        "abstract": "Abstract Submission (P59)",
        "paper": "Event Paper Submission (P60)",
        "speaker": "Speaker Registration (P61)",
    }
    return render_template(
        request,
        "public/events/submit.html",
        {
            "breadcrumbs": [
                {"label": "Events", "url": "/events"},
                {"label": event["title"], "url": f"/events/{event['slug']}"},
                {"label": titles[submission_type], "url": ""},
            ],
            "event": event,
            "submission_type": submission_type,
            "page_title": titles[submission_type],
            "form": {
                "presenting_author": user.full_name,
                "presentation_type": "keynote" if submission_type == "speaker" else "oral",
            },
            "reference_no": None,
            "error": None,
        },
    )


async def _handle_submission_post(
    request: Request,
    db: Session,
    cfg: Settings,
    slug: str,
    submission_type: str,
    user: User | None,
    *,
    title: str,
    presenting_author: str,
    co_authors: str,
    track: str,
    presentation_type: str,
    abstract_text: str,
    keywords: str,
    document: UploadFile | None,
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = EventsService(db, app_settings=cfg)
    event_obj = svc.repo.get_public_event_by_slug(slug)
    if event_obj is None:
        raise NotFoundError("Event not found.")
    event_data = svc.serialize_event(event_obj)
    titles = {
        "abstract": "Abstract Submission (P59)",
        "paper": "Event Paper Submission (P60)",
        "speaker": "Speaker Registration (P61)",
    }
    form_data = {
        "title": title,
        "presenting_author": presenting_author,
        "co_authors": co_authors,
        "track": track,
        "presentation_type": presentation_type,
        "abstract_text": abstract_text,
        "keywords": keywords,
    }
    try:
        payload = EventSubmissionCreate(
            submission_type=submission_type,  # type: ignore[arg-type]
            title=title,
            presenting_author=presenting_author,
            co_authors=co_authors,
            track=track,
            presentation_type=presentation_type,  # type: ignore[arg-type]
            abstract_text=abstract_text,
            keywords=keywords,
        )
        sub = await svc.create_submission(event_obj, user, payload, upload=document)
    except ValidationError as exc:
        return render_template(
            request,
            "public/events/submit.html",
            {
                "breadcrumbs": [
                    {"label": "Events", "url": "/events"},
                    {"label": event_data["title"], "url": f"/events/{event_data['slug']}"},
                    {"label": titles[submission_type], "url": ""},
                ],
                "event": event_data,
                "submission_type": submission_type,
                "page_title": titles[submission_type],
                "form": form_data,
                "reference_no": None,
                "error": exc.errors()[0].get("msg", "Invalid submission."),
            },
            status_code=422,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/events/submit.html",
            {
                "breadcrumbs": [
                    {"label": "Events", "url": "/events"},
                    {"label": event_data["title"], "url": f"/events/{event_data['slug']}"},
                    {"label": titles[submission_type], "url": ""},
                ],
                "event": event_data,
                "submission_type": submission_type,
                "page_title": titles[submission_type],
                "form": form_data,
                "reference_no": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )
    return render_template(
        request,
        "public/events/submit.html",
        {
            "breadcrumbs": [
                {"label": "Events", "url": "/events"},
                {"label": event_data["title"], "url": f"/events/{event_data['slug']}"},
                {"label": titles[submission_type], "url": ""},
            ],
            "event": event_data,
            "submission_type": submission_type,
            "page_title": titles[submission_type],
            "form": {},
            "reference_no": sub.reference_no,
            "message": "Your submission has been received.",
            "error": None,
        },
    )


@router.get("/{slug}/abstract", response_model=None)
def event_abstract_page(
    slug: str,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    return _render_submission_page(request, db, cfg, slug, "abstract", user)


@router.post("/{slug}/abstract", response_model=None)
async def event_abstract_submit(
    slug: str,
    request: Request,
    title: str = Form(default=""),
    presenting_author: str = Form(default=""),
    co_authors: str = Form(default=""),
    track: str = Form(default=""),
    presentation_type: str = Form(default="oral"),
    abstract_text: str = Form(default=""),
    keywords: str = Form(default=""),
    document: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    return await _handle_submission_post(
        request,
        db,
        cfg,
        slug,
        "abstract",
        user,
        title=title,
        presenting_author=presenting_author,
        co_authors=co_authors,
        track=track,
        presentation_type=presentation_type,
        abstract_text=abstract_text,
        keywords=keywords,
        document=document,
    )


@router.get("/{slug}/paper", response_model=None)
def event_paper_page(
    slug: str,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    return _render_submission_page(request, db, cfg, slug, "paper", user)


@router.post("/{slug}/paper", response_model=None)
async def event_paper_submit(
    slug: str,
    request: Request,
    title: str = Form(default=""),
    presenting_author: str = Form(default=""),
    co_authors: str = Form(default=""),
    track: str = Form(default=""),
    presentation_type: str = Form(default="oral"),
    abstract_text: str = Form(default=""),
    keywords: str = Form(default=""),
    document: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    return await _handle_submission_post(
        request,
        db,
        cfg,
        slug,
        "paper",
        user,
        title=title,
        presenting_author=presenting_author,
        co_authors=co_authors,
        track=track,
        presentation_type=presentation_type,
        abstract_text=abstract_text,
        keywords=keywords,
        document=document,
    )


@router.get("/{slug}/speaker", response_model=None)
def event_speaker_page(
    slug: str,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    return _render_submission_page(request, db, cfg, slug, "speaker", user)


@router.post("/{slug}/speaker", response_model=None)
async def event_speaker_submit(
    slug: str,
    request: Request,
    title: str = Form(default=""),
    presenting_author: str = Form(default=""),
    co_authors: str = Form(default=""),
    track: str = Form(default=""),
    presentation_type: str = Form(default="keynote"),
    abstract_text: str = Form(default=""),
    keywords: str = Form(default=""),
    document: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    return await _handle_submission_post(
        request,
        db,
        cfg,
        slug,
        "speaker",
        user,
        title=title,
        presenting_author=presenting_author,
        co_authors=co_authors,
        track=track,
        presentation_type=presentation_type,
        abstract_text=abstract_text,
        keywords=keywords,
        document=document,
    )
