"""Public informational HTML views: Home (P01), About (P02), News (P10/P75-76), Testimonials."""

from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings, get_optional_user
from app.core.exceptions import NotFoundError
from app.core.templates import render_template
from app.models.identity import User
from app.schemas.cms import NewsletterSubscribeRequest
from app.services.cms_service import CMSService
from app.services.file_service import FileService

router = APIRouter(tags=["public-pages"])


@router.get("/", response_class=HTMLResponse)
def home_page(
    request: Request,
    subscribed: str = "",
    newsletter_error: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    cms = CMSService(db, app_settings=cfg)
    data = cms.get_home_data()
    message = (
        "Thank you for subscribing to Curevita Research updates." if subscribed == "1" else None
    )
    error = "Please enter a valid email address to subscribe." if newsletter_error == "1" else None
    return render_template(
        request,
        "public/home.html",
        {
            **data,
            "message": message,
            "error": error,
        },
    )


@router.post("/newsletter/subscribe")
def newsletter_form_submit(
    email: str = Form(default=""),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> RedirectResponse:
    try:
        payload = NewsletterSubscribeRequest(email=email)
    except ValidationError:
        return RedirectResponse(url="/?newsletter_error=1#newsletter", status_code=303)
    CMSService(db, app_settings=cfg).subscribe_newsletter(payload.email)
    return RedirectResponse(url="/?subscribed=1#newsletter", status_code=303)


@router.get("/newsletter/unsubscribe", response_class=HTMLResponse)
def newsletter_unsubscribe_page(request: Request) -> HTMLResponse:
    return render_template(
        request,
        "public/newsletter_unsubscribe.html",
        {
            "breadcrumbs": [{"label": "Newsletter Unsubscribe", "url": ""}],
            "message": None,
            "error": None,
        },
    )


@router.post("/newsletter/unsubscribe", response_class=HTMLResponse)
def newsletter_unsubscribe_submit(
    request: Request,
    email: str = Form(default=""),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    try:
        payload = NewsletterSubscribeRequest(email=email)
    except ValidationError:
        return render_template(
            request,
            "public/newsletter_unsubscribe.html",
            {
                "breadcrumbs": [{"label": "Newsletter Unsubscribe", "url": ""}],
                "message": None,
                "error": "Please enter a valid email address.",
            },
            status_code=400,
        )
    CMSService(db, app_settings=cfg).unsubscribe_newsletter(payload.email)
    return render_template(
        request,
        "public/newsletter_unsubscribe.html",
        {
            "breadcrumbs": [{"label": "Newsletter Unsubscribe", "url": ""}],
            "message": (
                "If that email was subscribed, it has been unsubscribed from future newsletters."
            ),
            "error": None,
        },
    )


@router.get("/about", response_class=HTMLResponse)
def about_page(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    cms = CMSService(db, app_settings=cfg)
    return render_template(
        request,
        "public/about.html",
        {
            "breadcrumbs": [{"label": "About Us", "url": ""}],
            "leadership": cms.get_leadership_grouped(),
            "achievements": cms.get_achievements(),
        },
    )


@router.get("/about/founder-photo/{file_id}")
def founder_photo_serve(
    file_id: int,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> FileResponse:
    file_rec, disk_path = FileService(db, app_settings=cfg).get_download_target(file_id, None)
    if not file_rec.is_public or file_rec.purpose != "profile_photo":
        raise NotFoundError("Photo not found.")
    return FileResponse(
        path=disk_path,
        media_type=file_rec.mime_type,
        headers={
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=86400",
        },
    )


@router.get("/news", response_class=HTMLResponse)
def news_list_page(
    request: Request,
    category: str = "",
    q: str = "",
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    cms = CMSService(db, app_settings=cfg)
    result = cms.list_news_paginated(
        category=category or None,
        q=q or None,
        page=page,
        page_size=9,
    )
    cat_options = [{"value": c["slug"], "label": c["name"]} for c in cms.get_news_categories()]
    extra_params: dict[str, str] = {}
    if q:
        extra_params["q"] = q
    if category:
        extra_params["category"] = category
    query_suffix = f"&{urlencode(extra_params)}" if extra_params else ""

    return render_template(
        request,
        "public/news/list.html",
        {
            "breadcrumbs": [{"label": "News & Notifications", "url": ""}],
            "news_items": result["items"],
            "meta": result["meta"],
            "q": q,
            "selected_category": category,
            "category_options": cat_options,
            "query_suffix": query_suffix,
        },
    )


@router.get("/news/{slug}", response_class=HTMLResponse)
def news_detail_page(
    slug: str,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    cms = CMSService(db, app_settings=cfg)
    item = cms.get_news_detail(slug)
    if item is None:
        raise NotFoundError("News announcement not found.")
    share_url = f"{cfg.site_url.rstrip('/')}/news/{item['slug']}"
    return render_template(
        request,
        "public/news/detail.html",
        {
            "breadcrumbs": [
                {"label": "News & Notifications", "url": "/news"},
                {"label": item["title"], "url": ""},
            ],
            "item": item,
            "share_url": share_url,
            "encoded_share_url": quote(share_url, safe=""),
            "encoded_title": quote(item["title"], safe=""),
            "seo": cms.get_seo_meta(
                f"/news/{item['slug']}",
                default_title=f"{item['title']} | {cfg.app_name}",
                default_description=item["summary"],
            ),
        },
    )


@router.get("/news/{slug}/attachment")
def news_attachment_download(
    slug: str,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> FileResponse:
    cms = CMSService(db, app_settings=cfg)
    item = cms.repo.get_published_news_by_slug(slug)
    if item is None or item.attachment_file_id is None:
        raise NotFoundError("Attachment not found.")
    file_rec, disk_path = FileService(db, app_settings=cfg).get_download_target(
        item.attachment_file_id, user
    )
    return FileResponse(
        path=disk_path,
        media_type=file_rec.mime_type,
        filename=file_rec.original_name,
        headers={
            "Content-Disposition": f'attachment; filename="{file_rec.original_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/testimonials", response_class=HTMLResponse)
def testimonials_page(
    request: Request,
    category: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    cms = CMSService(db, app_settings=cfg)
    items = cms.list_testimonials(category=category or None)
    categories = cms.get_testimonial_categories()
    return render_template(
        request,
        "public/testimonials.html",
        {
            "breadcrumbs": [{"label": "Testimonials", "url": ""}],
            "testimonials": items,
            "categories": categories,
            "selected_category": category,
        },
    )
