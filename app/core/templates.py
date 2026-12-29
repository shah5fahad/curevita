"""Shared Jinja2 template engine with autoescape and default navigation context."""

from collections.abc import Mapping
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_db

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.autoescape = True

# Verified default navigation fallback (Phase 2 CMS DB-driven menus override this via provider).
DEFAULT_NAVIGATION: dict[str, list[dict[str, Any]]] = {
    "primary": [
        {"label": "Home", "url": "/", "open_in_new_tab": False, "children": []},
        {
            "label": "About",
            "url": "/about",
            "open_in_new_tab": False,
            "children": [
                {"label": "About Us", "url": "/about", "open_in_new_tab": False},
                {"label": "CurevitaHelp", "url": "/curevitahelp", "open_in_new_tab": False},
                {"label": "Testimonials", "url": "/testimonials", "open_in_new_tab": False},
                {"label": "Contact Us", "url": "/contact", "open_in_new_tab": False},
            ],
        },
        {
            "label": "Programs",
            "url": "/programs",
            "open_in_new_tab": False,
            "children": [
                {"label": "Internships & Certifications", "url": "/programs", "open_in_new_tab": False},
                {"label": "Apply Hub", "url": "/apply", "open_in_new_tab": False},
                {"label": "Earn with Curevita", "url": "/earn", "open_in_new_tab": False},
                {"label": "Verify Certificate", "url": "/certificates/verify", "open_in_new_tab": False},
            ],
        },
        {
            "label": "Research",
            "url": "/laboratory",
            "open_in_new_tab": False,
            "children": [
                {"label": "R&D & Lab Solutions", "url": "/laboratory", "open_in_new_tab": False},
                {"label": "Technology Business Incubator", "url": "/incubator", "open_in_new_tab": False},
                {"label": "Collaboration & MoU", "url": "/collaboration", "open_in_new_tab": False},
                {"label": "Free Facilities", "url": "/free", "open_in_new_tab": False},
            ],
        },
        {
            "label": "Publications",
            "url": "/publishing",
            "open_in_new_tab": False,
            "children": [
                {"label": "Writing & Publication", "url": "/publishing", "open_in_new_tab": False},
                {"label": "Books & Catalog", "url": "/books", "open_in_new_tab": False},
                {"label": "Curevita Journals", "url": "/journals", "open_in_new_tab": False},
                {"label": "Shop Books & Journals", "url": "/shop", "open_in_new_tab": False},
            ],
        },
        {
            "label": "Events",
            "url": "/events",
            "open_in_new_tab": False,
            "children": [
                {"label": "Conferences & Events", "url": "/events", "open_in_new_tab": False},
                {"label": "Latest News", "url": "/news", "open_in_new_tab": False},
                {"label": "Awards", "url": "/awards", "open_in_new_tab": False},
            ],
        },
        {"label": "Gallery", "url": "/events/gallery", "open_in_new_tab": False, "children": []},
        {"label": "Apply Now", "url": "/apply", "open_in_new_tab": False, "is_cta": True},
    ],
    "secondary": [
        {"label": "CurevitaHelp", "url": "/curevitahelp", "open_in_new_tab": False},
        {"label": "Collaboration", "url": "/collaboration", "open_in_new_tab": False},
        {"label": "Earn with Curevita", "url": "/earn", "open_in_new_tab": False},
        {"label": "Testimonials", "url": "/testimonials", "open_in_new_tab": False},
        {"label": "Shop Books & Journals", "url": "/shop", "open_in_new_tab": False},
        {"label": "Technology Business Incubator", "url": "/incubator", "open_in_new_tab": False},
        {"label": "Free Facilities", "url": "/free", "open_in_new_tab": False},
    ],
    "utility": [
        {"label": "Contact Us", "url": "/contact", "open_in_new_tab": False},
        {"label": "User Login", "url": "/auth/login", "open_in_new_tab": False},
        {"label": "Register", "url": "/auth/register", "open_in_new_tab": False},
    ],
}

# Verified live external journal links (2026-12-23; FHIMA uses slug `fhim`).
DEFAULT_JOURNAL_LINKS: list[dict[str, str]] = [
    {
        "code": "FHIMA",
        "name": "Health Innovations & Medical Advances",
        "url": "https://curevitajournals.com/fhim/home",
    },
    {
        "code": "FERI",
        "name": "Environmental Revolutionary Innovation",
        "url": "https://curevitajournals.com/feri/home",
    },
    {
        "code": "CRIN",
        "name": "Curevita Research International Nexus",
        "url": "https://curevitajournals.com/crin/home",
    },
    {
        "code": "CIBDI",
        "name": "BioData Intelligence",
        "url": "https://curevitajournals.com/cibdi/home",
    },
    {
        "code": "FAAI",
        "name": "Agri & Animal Innovation",
        "url": "https://curevitajournals.com/faai/home",
    },
]


def _resolve_template_user(request: Request) -> Any:
    """Return the authenticated user for templates without adding DB work on anonymous requests."""
    if hasattr(request.state, "user"):
        return request.state.user

    app_settings = getattr(request.app.state, "settings", settings)
    raw_token = request.cookies.get(app_settings.session_cookie_name)
    if not raw_token:
        return None

    db_dep = request.app.dependency_overrides.get(get_db, get_db)
    db_gen = db_dep()
    db = next(db_gen)
    try:
        from app.services.auth_service import AuthService

        sender = getattr(request.app.state, "auth_email_sender", None)
        session_row = AuthService(
            db, app_settings=app_settings, email_sender=sender
        ).resolve_session(raw_token)
        user = session_row.user if session_row is not None else None
        request.state.user = user
        return user
    finally:
        with suppress(StopIteration):
            next(db_gen)


def _resolve_template_cms_context(
    request: Request,
) -> tuple[Any, Any, dict[str, Any], dict[str, Any]]:
    """Load DB-driven menus, journal links, public settings, and SEO meta with safe fallback."""
    from sqlalchemy.exc import SQLAlchemyError

    from app.services.cms_service import CMSService

    app_settings = getattr(request.app.state, "settings", settings)
    nav_menus = getattr(request.state, "nav_menus", None)
    footer_journals = getattr(request.state, "footer_journals", None)
    site_settings: dict[str, Any] = {}
    seo_meta: dict[str, Any] = {
        "title": app_settings.app_name,
        "description": (
            "Curevita Research – research services, academic publishing, internships, "
            "conferences, awards, and innovation."
        ),
        "canonical_url": f"{app_settings.site_url.rstrip('/')}{request.url.path}",
        "og_title": app_settings.app_name,
        "og_description": "",
        "og_image_url": "",
        "noindex": False,
    }

    db_dep = request.app.dependency_overrides.get(get_db, get_db)
    db_gen = db_dep()
    db = next(db_gen)
    try:
        cms = CMSService(db, app_settings=app_settings)
        if nav_menus is None:
            db_menus = cms.get_navigation_menus()
            if db_menus:
                merged = dict(DEFAULT_NAVIGATION)
                merged.update({k: v for k, v in db_menus.items() if v})
                nav_menus = merged
        if footer_journals is None:
            db_journals = cms.get_journal_links_summary()
            if db_journals:
                footer_journals = db_journals
        site_settings = cms.get_public_site_settings()
        seo_meta = cms.get_seo_meta(request.url.path)
    except SQLAlchemyError:
        pass
    finally:
        with suppress(StopIteration):
            next(db_gen)

    return (
        nav_menus or DEFAULT_NAVIGATION,
        footer_journals or DEFAULT_JOURNAL_LINKS,
        site_settings,
        seo_meta,
    )


def build_template_context(
    request: Request,
    context: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble base template globals merged with view-specific context."""
    from app.services.auth_service import STAFF_ROLES

    app_settings = getattr(request.app.state, "settings", settings)
    current_user = _resolve_template_user(request)
    is_staff = bool(
        current_user is not None and (STAFF_ROLES & set(getattr(current_user, "role_names", ())))
    )
    nav_menus, footer_journals, site_settings, seo_meta = _resolve_template_cms_context(request)
    base: dict[str, Any] = {
        "app_name": site_settings.get("site_name") or app_settings.app_name,
        "journals_site_url": site_settings.get("journals_site_url")
        or app_settings.journals_site_url,
        "site_settings": site_settings,
        "seo": seo_meta,
        "csrf_token": getattr(request.state, "csrf_token", ""),
        "request_id": getattr(request.state, "request_id", ""),
        "current_year": datetime.now(UTC).year,
        "current_path": request.url.path,
        "nav_menus": nav_menus,
        "footer_journals": footer_journals,
        "current_user": current_user,
        "is_staff_user": is_staff,
        "flash_messages": getattr(request.state, "flash_messages", []),
        "breadcrumbs": [],
    }
    if context:
        base.update(context)
    return base


def render_template(
    request: Request,
    name: str,
    context: Mapping[str, Any] | None = None,
    *,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> HTMLResponse:
    """Render a Jinja2 template with standard Curevita context variables."""
    return templates.TemplateResponse(
        request=request,
        name=name,
        context=build_template_context(request, context),
        status_code=status_code,
        headers=headers,
    )
