"""Public HTML views for external Journal references (P06, P45–P52) and Books catalog (P53)."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings
from app.core.exceptions import NotFoundError
from app.core.templates import render_template
from app.services.cms_service import CMSService
from app.services.publishing_service import PublishingService

router = APIRouter(tags=["journals-books-pages"])


# --- External Journals Directory & Lightweight Reference Pages (P06, P45–P52) ---
@router.get("/journals", response_class=HTMLResponse)
def journals_directory(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    cms = CMSService(db, app_settings=cfg)
    journals = [cms.serialize_journal(j) for j in cms.repo.list_active_journals()]
    return render_template(
        request,
        "public/journals/index.html",
        {
            "breadcrumbs": [{"label": "Journals", "url": ""}],
            "journals": journals,
        },
    )


@router.get("/journals/{code}", response_class=HTMLResponse)
def journal_reference_detail(
    code: str,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    cms = CMSService(db, app_settings=cfg)
    row = cms.repo.get_journal_by_code(code)
    if row is None:
        raise NotFoundError("Journal reference not found.")
    return render_template(
        request,
        "public/journals/detail.html",
        {
            "breadcrumbs": [
                {"label": "Journals", "url": "/journals"},
                {"label": row.code, "url": ""},
            ],
            "journal": cms.serialize_journal(row),
        },
    )


# --- Published Books Catalog (P53) ---
@router.get("/books", response_class=HTMLResponse)
def books_catalog(
    request: Request,
    category: str = "",
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = PublishingService(db, app_settings=cfg)
    return render_template(
        request,
        "public/books/list.html",
        {
            "breadcrumbs": [{"label": "Published Books", "url": ""}],
            "books": svc.list_books(category=category or None, q=q or None),
            "categories": svc.get_book_categories(),
            "selected_category": category,
            "q": q,
        },
    )


@router.get("/books/{slug}", response_class=HTMLResponse)
def book_detail(
    slug: str,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = PublishingService(db, app_settings=cfg)
    book = svc.get_book_detail(slug)
    if book is None:
        raise NotFoundError("Book not found.")
    return render_template(
        request,
        "public/books/detail.html",
        {
            "breadcrumbs": [
                {"label": "Published Books", "url": "/books"},
                {"label": book["title"], "url": ""},
            ],
            "book": book,
        },
    )
