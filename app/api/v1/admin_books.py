"""JSON API endpoints for ADM13 Books & Authors (publishing.manage)."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.identity import User
from app.services.admin_books_service import AdminBooksService

router = APIRouter(prefix="/api/v1/admin", tags=["admin-books-api"])


class AuthorPayload(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    slug: str = ""
    designation: str = ""
    organization: str = ""
    bio: str = ""
    orcid: str = ""
    is_spotlight: bool = False
    is_active: bool = True
    sort_order: int = 0


class BookPayload(BaseModel):
    title: str = Field(min_length=2, max_length=250)
    slug: str = ""
    category: str = "General"
    isbn: str = ""
    doi: str = ""
    publisher: str = "Curevita Research"
    publication_year: int | None = None
    format_label: str = "Paperback / eBook"
    summary: str = ""
    price_display: str = ""
    purchase_links: list[dict[str, str]] = Field(default_factory=list)
    author_ids: list[int] | None = None
    is_featured: bool = False
    status: str = "published"


class StatusPayload(BaseModel):
    status: str


@router.get("/books", summary="List books (ADM13)")
def list_books_admin(
    q: str = Query(default="", max_length=120),
    status: str = Query(default="", max_length=20),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=25, ge=1, le=100),
    _actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminBooksService(db)
    res = svc.list_books(q=q, status=status, page=page, per_page=per_page)
    return {
        "data": [svc.serialize_book(b) for b in res.items],
        "meta": {"total": res.total, "page": res.page, "total_pages": res.total_pages},
    }


@router.post("/books", summary="Create book with manual ISBN/DOI (ADM13)")
def create_book_admin(
    payload: BookPayload,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminBooksService(db)
    row = svc.save_book(actor, **payload.model_dump())
    return {"data": svc.serialize_book(row)}


@router.patch("/books/{book_id}", summary="Update book (ADM13)")
def update_book_admin(
    book_id: int,
    payload: BookPayload,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminBooksService(db)
    row = svc.save_book(actor, book_id=book_id, **payload.model_dump())
    return {"data": svc.serialize_book(row)}


@router.patch("/books/{book_id}/status", summary="Change book status (ADM13)")
def update_book_status_admin(
    book_id: int,
    payload: StatusPayload,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminBooksService(db)
    row = svc.set_book_status(actor, book_id, payload.status)
    return {"data": svc.serialize_book(row)}


@router.delete("/books/{book_id}", summary="Soft-delete book (ADM13)")
def delete_book_admin(
    book_id: int,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    AdminBooksService(db).delete_book(actor, book_id)
    return {"data": {"deleted": True, "id": book_id}}


@router.get("/authors", summary="List authors (ADM13)")
def list_authors_admin(
    q: str = Query(default="", max_length=120),
    _actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminBooksService(db)
    return {"data": [svc.serialize_author(a) for a in svc.list_authors(q=q)]}


@router.post("/authors", summary="Create author (ADM13)")
def create_author_admin(
    payload: AuthorPayload,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = AdminBooksService(db)
    row = svc.save_author(actor, **payload.model_dump())
    return {"data": svc.serialize_author(row)}


@router.delete("/authors/{author_id}", summary="Soft-delete author (ADM13)")
def delete_author_admin(
    author_id: int,
    actor: User = Depends(require_permission("publishing.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    AdminBooksService(db).delete_author(actor, author_id)
    return {"data": {"deleted": True, "id": author_id}}
