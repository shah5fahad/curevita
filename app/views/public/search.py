"""Public HTML view for unified SQLite FTS5 global search (`/search`)."""

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings
from app.core.templates import render_template
from app.services.search_service import SearchService

router = APIRouter(tags=["public-search"])


@router.get("/search", response_class=HTMLResponse)
def global_search_page(
    request: Request,
    q: str = "",
    type: str = "",  # noqa: A002
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    result = SearchService(db).search(q=q, entity_type=type or None, page=page, page_size=12)
    extra_params: dict[str, str] = {}
    if result["query"]:
        extra_params["q"] = result["query"]
    if result["entity_type"]:
        extra_params["type"] = result["entity_type"]
    query_suffix = f"&{urlencode(extra_params)}" if extra_params else ""

    return render_template(
        request,
        "public/search.html",
        {
            "breadcrumbs": [{"label": "Search", "url": ""}],
            "seo": {
                "title": (
                    f"Search: {result['query']} | {cfg.app_name}"
                    if result["query"]
                    else f"Search | {cfg.app_name}"
                ),
                "description": (
                    "Search Curevita Research news, programs, internships, books, and events."
                ),
                "canonical_url": f"{cfg.site_url.rstrip('/')}/search",
                "og_title": f"Search | {cfg.app_name}",
                "og_description": "Search Curevita Research platform content.",
                "og_image_url": "",
                "noindex": True,
            },
            "search": result,
            "query_suffix": query_suffix,
        },
    )
