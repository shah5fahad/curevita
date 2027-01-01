"""Admin HTML views for ADM10 Publications Management (publishing.manage)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings, get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_crud import build_csv_response, flash_redirect
from app.services.admin_publications_service import (
    VALID_BOOK_REG_STATUSES,
    VALID_PUB_ENQUIRY_STATUSES,
    AdminPublicationsService,
)
from app.services.file_service import FileService

router = APIRouter(prefix="/admin/publications", tags=["admin-publications"])


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "publishing.manage" in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to manage publications.")


def _to_int(raw: str, default: int = 0) -> int:
    try:
        return int(raw.strip())
    except (ValueError, AttributeError):
        return default


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_publications_index(
    request: Request,
    q: str = "",
    status: str = "",
    tab: str = "",
    edit_package: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    svc = AdminPublicationsService(db)
    packages = svc.list_packages()
    enquiries = svc.list_enquiries(q=q, status=status, page=1, per_page=50).items
    book_registrations = svc.list_book_registrations(q=q, page=1, per_page=50).items
    rich = svc.build_rich_view_context(
        enquiries=enquiries,
        book_registrations=book_registrations,
        packages=packages,
    )
    active_tab = tab.strip().lower()
    if edit_package is not None:
        active_tab = "packages"
    elif active_tab not in ("books", "enquiries", "packages"):
        active_tab = "books"
    return render_template(
        request,
        "admin/publications.html",
        {
            "packages": packages,
            "enquiries": enquiries,
            "book_registrations": book_registrations,
            **rich,
            "active_tab": active_tab,
            "editing_package": svc.get_package(edit_package) if edit_package else None,
            "enquiry_statuses": VALID_PUB_ENQUIRY_STATUSES,
            "book_reg_statuses": VALID_BOOK_REG_STATUSES,
            "filter_q": q.strip(),
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.get("/files/{file_id}/download", response_model=None)
def admin_publication_file_download(
    file_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    file_rec, disk_path = FileService(db, app_settings=cfg).get_download_target(file_id, user)
    return FileResponse(
        path=disk_path,
        media_type=file_rec.mime_type,
        filename=file_rec.original_name,
        headers={
            "Content-Disposition": f'attachment; filename="{file_rec.original_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/packages", response_model=None)
def admin_package_save(
    request: Request,
    package_id: str = Form(default=""),
    name: str = Form(default=""),
    slug: str = Form(default=""),
    tagline: str = Form(default=""),
    price_amount: str = Form(default=""),
    currency: str = Form(default="INR"),
    features: str = Form(default=""),
    sort_order: str = Form(default="0"),
    is_featured: str = Form(default=""),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        pid = int(package_id) if package_id.strip().isdigit() else None
        AdminPublicationsService(db).save_package(
            user,
            package_id=pid,
            name=name,
            slug=slug,
            tagline=tagline,
            price_amount=price_amount,
            currency=currency,
            features=features,
            sort_order=_to_int(sort_order, 0),
            is_featured=is_featured.lower() in ("1", "true", "on", "yes"),
            is_active=is_active.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return flash_redirect("/admin/publications?tab=packages", err=exc.message)
    return flash_redirect("/admin/publications?tab=packages", msg="Publication package saved.")


@router.post("/packages/{package_id}/delete", response_model=None)
def admin_package_delete(
    package_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminPublicationsService(db).delete_package(user, package_id)
    return flash_redirect("/admin/publications?tab=packages", msg="Package deleted.")


@router.post("/enquiries/{enquiry_id}/status", response_model=None)
def admin_pub_enquiry_status(
    enquiry_id: int,
    request: Request,
    status: str = Form(default="in_progress"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        row = AdminPublicationsService(db).update_enquiry_status(user, enquiry_id, status)
    except AppError as exc:
        return flash_redirect("/admin/publications?tab=enquiries", err=exc.message)
    return flash_redirect(
        "/admin/publications?tab=enquiries", msg=f"Enquiry {row.reference_no} updated."
    )


@router.post("/book-registrations/{reg_id}/status", response_model=None)
def admin_book_reg_status(
    reg_id: int,
    request: Request,
    status: str = Form(default="under_review"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        row = AdminPublicationsService(db).update_book_reg_status(user, reg_id, status)
    except AppError as exc:
        return flash_redirect("/admin/publications?tab=books", err=exc.message)
    return flash_redirect(
        "/admin/publications?tab=books", msg=f"Book reg {row.reference_no} updated."
    )


@router.get("/enquiries/export", response_model=None)
def admin_pub_enquiries_export(
    request: Request,
    q: str = "",
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    items = (
        AdminPublicationsService(db).list_enquiries(q=q, status=status, page=1, per_page=100).items
    )
    rows = [
        [
            e.reference_no,
            e.contact_email,
            (e.applicant_json or {}).get("full_name", ""),
            e.status,
            e.created_at.isoformat() if e.created_at else "",
        ]
        for e in items
    ]
    return build_csv_response(
        ["ref_no", "email", "applicant", "status", "created_at"],
        rows,
        filename="publishing-enquiries.csv",
    )
