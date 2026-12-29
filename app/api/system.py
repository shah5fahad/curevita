"""System endpoints: /health, /sitemap.xml, and /robots.txt."""

import logging
from xml.sax.saxutils import escape as xml_escape

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import check_db_connection, get_db
from app.core.dependencies import get_app_settings
from app.core.exceptions import get_request_id
from app.services.cms_service import CMSService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["system"])


@router.get("/health", summary="Application and SQLite health check")
def health_check(request: Request) -> JSONResponse:
    """Return service and database readiness status."""
    req_id = get_request_id(request)
    try:
        db_ok = check_db_connection()
    except Exception:
        logger.exception("Database health check failed")
        db_ok = False

    if db_ok:
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "ok", "database": "ok", "request_id": req_id},
        )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "degraded", "database": "error", "request_id": req_id},
    )


@router.get("/sitemap.xml", summary="Dynamic XML sitemap")
def sitemap_xml(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    entries = CMSService(db, app_settings=cfg).build_sitemap_entries()
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for item in entries:
        lines.append("  <url>")
        lines.append(f"    <loc>{xml_escape(item['loc'])}</loc>")
        if "lastmod" in item:
            lines.append(f"    <lastmod>{xml_escape(item['lastmod'])}</lastmod>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return Response(content="\n".join(lines), media_type="application/xml")


@router.get("/robots.txt", response_class=PlainTextResponse, summary="Crawler directives")
def robots_txt(cfg: Settings = Depends(get_app_settings)) -> PlainTextResponse:
    sitemap_url = f"{cfg.site_url.rstrip('/')}/sitemap.xml"
    body = (
        "User-agent: *\n"
        "Disallow: /admin/\n"
        "Disallow: /dashboard/\n"
        "Disallow: /auth/\n"
        "Disallow: /api/\n"
        f"Sitemap: {sitemap_url}\n"
    )
    return PlainTextResponse(content=body)
