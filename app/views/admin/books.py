"""Admin HTML views for ADM13 Books & Authors (publishing.manage)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_books_service import VALID_BOOK_STATUSES, AdminBooksService
from app.services.admin_crud import build_csv_response, flash_redirect

router = APIRouter(prefix="/admin/books", tags=["admin-books"])


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "publishing.manage" in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to manage books and authors.")


def _to_int_or_none(raw: str) -> int | None:
    cleaned = (raw or "").strip()
    return int(cleaned) if cleaned.isdigit() else None


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_books_index(
    request: Request,
    q: str = "",
    status: str = "",
    edit_book: int | None = None,
    edit_author: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    svc = AdminBooksService(db)
    books_page = svc.list_books(q=q, status=status, page=1, per_page=50)
    editing_book = svc.get_book(edit_book) if edit_book else None
    selected_author_ids = (
        {lk.author_id for lk in editing_book.author_links} if editing_book else set()
    )
    return render_template(
        request,
        "admin/books.html",
        {
            "books": books_page.items,
            "authors": svc.list_authors(),
            "editing_book": editing_book,
            "selected_author_ids": selected_author_ids,
            "editing_author": svc.get_author(edit_author) if edit_author else None,
            "statuses": VALID_BOOK_STATUSES,
            "filter_q": q.strip(),
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("", response_model=None)
def admin_book_save(
    request: Request,
    book_id: str = Form(default=""),
    title: str = Form(default=""),
    slug: str = Form(default=""),
    category: str = Form(default="General"),
    isbn: str = Form(default=""),
    doi: str = Form(default=""),
    publisher: str = Form(default="Curevita Research"),
    publication_year: str = Form(default=""),
    format_label: str = Form(default="Paperback / eBook"),
    summary: str = Form(default=""),
    price_display: str = Form(default=""),
    purchase_links: str = Form(default="[]"),
    author_ids: list[str] = Form(default=[]),
    is_featured: str = Form(default=""),
    status: str = Form(default="published"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        bid = _to_int_or_none(book_id)
        parsed_authors = [int(a) for a in author_ids if a.strip().isdigit()]
        AdminBooksService(db).save_book(
            user,
            book_id=bid,
            title=title,
            slug=slug,
            category=category,
            isbn=isbn,
            doi=doi,
            publisher=publisher,
            publication_year=_to_int_or_none(publication_year),
            format_label=format_label,
            summary=summary,
            price_display=price_display,
            purchase_links=purchase_links,
            author_ids=parsed_authors,
            is_featured=is_featured.lower() in ("1", "true", "on", "yes"),
            status=status,
        )
    except AppError as exc:
        return flash_redirect("/admin/books", err=exc.message)
    return flash_redirect("/admin/books", msg="Book saved and search index synced.")


@router.post("/{book_id}/status", response_model=None)
def admin_book_status(
    book_id: int,
    request: Request,
    status: str = Form(default="published"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    row = AdminBooksService(db).set_book_status(user, book_id, status)
    return flash_redirect("/admin/books", msg=f"Book marked {row.status}.")


@router.post("/{book_id}/delete", response_model=None)
def admin_book_delete(
    book_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminBooksService(db).delete_book(user, book_id)
    return flash_redirect("/admin/books", msg="Book deleted.")


@router.post("/authors", response_model=None)
def admin_author_save(
    request: Request,
    author_id: str = Form(default=""),
    full_name: str = Form(default=""),
    slug: str = Form(default=""),
    designation: str = Form(default=""),
    organization: str = Form(default=""),
    orcid: str = Form(default=""),
    bio: str = Form(default=""),
    is_spotlight: str = Form(default=""),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminBooksService(db).save_author(
            user,
            author_id=_to_int_or_none(author_id),
            full_name=full_name,
            slug=slug,
            designation=designation,
            organization=organization,
            orcid=orcid,
            bio=bio,
            is_spotlight=is_spotlight.lower() in ("1", "true", "on", "yes"),
            is_active=is_active.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return flash_redirect("/admin/books#authors", err=exc.message)
    return flash_redirect("/admin/books#authors", msg="Author saved.")


@router.post("/authors/{author_id}/delete", response_model=None)
def admin_author_delete(
    author_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminBooksService(db).delete_author(user, author_id)
    return flash_redirect("/admin/books#authors", msg="Author deleted.")


@router.get("/export", response_model=None)
def admin_books_export(
    request: Request,
    q: str = "",
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    items = AdminBooksService(db).list_books(q=q, status=status, page=1, per_page=100).items
    rows = [
        [
            b.title,
            b.isbn,
            b.doi,
            b.category,
            b.publication_year or "",
            ", ".join(lk.author.full_name for lk in b.author_links if lk.author),
            b.status,
        ]
        for b in items
    ]
    return build_csv_response(
        ["title", "isbn", "doi", "category", "year", "authors", "status"],
        rows,
        filename="books-catalog.csv",
    )
