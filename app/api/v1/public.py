"""Public JSON API endpoints for site settings, navigation, CMS, journals, contact, newsletter."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings
from app.core.exceptions import NotFoundError
from app.schemas.cms import ContactMessageCreate, NewsletterSubscribeRequest
from app.services.cms_service import CMSService
from app.services.search_service import SearchService

router = APIRouter(prefix="/api/v1", tags=["public"])


@router.get("/site/settings", summary="Public site settings including journals_site_url")
def get_site_settings(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": CMSService(db, app_settings=cfg).get_public_site_settings()}


@router.get("/navigation", summary="Database-driven navigation menus")
def get_navigation(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": CMSService(db, app_settings=cfg).get_navigation_menus()}


@router.get("/banners", summary="Active homepage banners")
def get_banners(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": CMSService(db, app_settings=cfg).get_active_banners()}


@router.get("/pages/{slug}", summary="Published CMS page with sections and SEO metadata")
def get_cms_page(
    slug: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    page = CMSService(db, app_settings=cfg).get_published_page(slug)
    if page is None:
        raise NotFoundError("Page not found.")
    return {"data": page}


@router.get("/journals", summary="External journal reference links (curevitajournals.com)")
def list_journals(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    cms = CMSService(db, app_settings=cfg)
    journals = [cms.serialize_journal(j) for j in cms.repo.list_active_journals()]
    return {"data": journals}


@router.get("/journals/{code}", summary="Single external journal reference by code")
def get_journal(
    code: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    cms = CMSService(db, app_settings=cfg)
    journal = cms.repo.get_journal_by_code(code)
    if journal is None:
        raise NotFoundError("Journal not found.")
    return {"data": cms.serialize_journal(journal)}


@router.post(
    "/contact",
    status_code=status.HTTP_201_CREATED,
    summary="Submit a Contact Us message",
)
def submit_contact(
    payload: ContactMessageCreate,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    msg = CMSService(db, app_settings=cfg).create_contact_message(payload)
    if msg is None:
        # Silent success for honeypot-caught bot submissions.
        return {"data": {"status": "new"}}
    return {"data": {"id": msg.id, "status": msg.status}}


@router.post(
    "/newsletter/subscribe",
    status_code=status.HTTP_201_CREATED,
    summary="Subscribe email to newsletter",
)
def subscribe_newsletter(
    payload: NewsletterSubscribeRequest,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    sub, created = CMSService(db, app_settings=cfg).subscribe_newsletter(payload.email)
    return {"data": {"email": sub.email, "status": sub.status, "created": created}}


@router.post(
    "/newsletter/unsubscribe",
    summary="Unsubscribe email from newsletter",
)
def unsubscribe_newsletter(
    payload: NewsletterSubscribeRequest,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    updated = CMSService(db, app_settings=cfg).unsubscribe_newsletter(payload.email)
    return {"data": {"email": payload.email, "status": "unsubscribed", "updated": updated}}


@router.get("/search", summary="Global SQLite FTS5 search across news, programs, books, events")
def global_search(
    q: str = "",
    type: str | None = None,  # noqa: A002
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=12, ge=1, le=50),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    result = SearchService(db).search(q=q, entity_type=type, page=page, page_size=page_size)
    return {
        "data": result["items"],
        "meta": {
            **result["meta"],
            "query": result["query"],
            "entity_type": result["entity_type"],
            "counts_by_type": result["counts_by_type"],
        },
    }


@router.get("/home", summary="Aggregated homepage data (P01)")
def get_home_data(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": CMSService(db, app_settings=cfg).get_home_data()}


@router.get("/news/categories", summary="News categories")
def list_news_categories(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": CMSService(db, app_settings=cfg).get_news_categories()}


@router.get("/news", summary="Published news and notifications list (P10/P75)")
def list_news(
    category: str | None = None,
    q: str | None = None,
    featured: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    result = CMSService(db, app_settings=cfg).list_news_paginated(
        category=category,
        q=q,
        featured=featured,
        page=page,
        page_size=page_size,
    )
    return {"data": result["items"], "meta": result["meta"]}


@router.get("/news/{slug}", summary="Published news detail (P76)")
def get_news_detail(
    slug: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    item = CMSService(db, app_settings=cfg).get_news_detail(slug)
    if item is None:
        raise NotFoundError("News announcement not found.")
    return {"data": item}


@router.get("/testimonials", summary="Approved testimonials (P14)")
def list_testimonials(
    category: str | None = None,
    featured: bool | None = None,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    items = CMSService(db, app_settings=cfg).list_testimonials(category=category, featured=featured)
    return {"data": items}


@router.get("/about/leadership", summary="Leadership and advisory council profiles (P02)")
def get_about_leadership(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": CMSService(db, app_settings=cfg).get_leadership_grouped()}


@router.get("/about/achievements", summary="Organizational achievements (P02)")
def get_about_achievements(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": CMSService(db, app_settings=cfg).get_achievements()}
