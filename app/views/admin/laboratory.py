"""Admin HTML views for ADM09 Laboratory Management (laboratory.manage)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_crud import build_csv_response, flash_redirect
from app.services.admin_laboratory_service import (
    VALID_ENQUIRY_STATUSES,
    VALID_LAB_CATEGORIES,
    AdminLaboratoryService,
)

router = APIRouter(prefix="/admin/laboratory", tags=["admin-laboratory"])


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "laboratory.manage" in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to manage laboratory services.")


def _to_int(raw: str, default: int = 0) -> int:
    try:
        return int(raw.strip())
    except (ValueError, AttributeError):
        return default


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_laboratory_index(
    request: Request,
    q: str = "",
    status: str = "",
    edit_service: int | None = None,
    view_enquiry: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    svc = AdminLaboratoryService(db)
    enquiries = svc.list_enquiries(q=q, status=status, page=1, per_page=50).items
    selected_enq = svc.get_enquiry(view_enquiry) if view_enquiry else None
    editing_svc = svc.get_service(edit_service) if edit_service else None
    return render_template(
        request,
        "admin/laboratory.html",
        {
            "services": svc.list_services(),
            "enquiries": enquiries,
            "selected_enquiry": selected_enq,
            "editing_service": editing_svc,
            "categories": VALID_LAB_CATEGORIES,
            "enquiry_statuses": VALID_ENQUIRY_STATUSES,
            "filter_q": q.strip(),
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/services", response_model=None)
def admin_lab_service_save(
    request: Request,
    service_id: str = Form(default=""),
    category: str = Form(default="rd"),
    title: str = Form(default=""),
    slug: str = Form(default=""),
    summary: str = Form(default=""),
    specs_html: str = Form(default=""),
    sample_info: str = Form(default=""),
    sort_order: str = Form(default="0"),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        sid = int(service_id) if service_id.strip().isdigit() else None
        AdminLaboratoryService(db).save_service(
            user,
            service_id=sid,
            category=category,
            title=title,
            slug=slug,
            summary=summary,
            specs_html=specs_html,
            sample_info=sample_info,
            sort_order=_to_int(sort_order, 0),
            is_active=is_active.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return flash_redirect("/admin/laboratory", err=exc.message)
    return flash_redirect("/admin/laboratory", msg="Laboratory service saved.")


@router.post("/services/{service_id}/delete", response_model=None)
def admin_lab_service_delete(
    service_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminLaboratoryService(db).delete_service(user, service_id)
    return flash_redirect("/admin/laboratory", msg="Laboratory service deleted.")


@router.post("/enquiries/{enquiry_id}/status", response_model=None)
def admin_lab_enquiry_status(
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
        row = AdminLaboratoryService(db).update_enquiry_status(user, enquiry_id, status)
    except AppError as exc:
        return flash_redirect(f"/admin/laboratory?view_enquiry={enquiry_id}", err=exc.message)
    return flash_redirect(
        f"/admin/laboratory?view_enquiry={enquiry_id}",
        msg=f"Enquiry {row.reference_no} marked {row.status}.",
    )


@router.post("/enquiries/{enquiry_id}/quotations", response_model=None)
def admin_lab_quotation_issue(
    enquiry_id: int,
    request: Request,
    amount: str = Form(default=""),
    currency: str = Form(default="INR"),
    validity_date: str = Form(default=""),
    notes: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        qt = AdminLaboratoryService(db).issue_quotation(
            user,
            enquiry_id,
            amount=amount,
            currency=currency,
            validity_date=validity_date or None,
            notes=notes,
        )
    except AppError as exc:
        return flash_redirect(f"/admin/laboratory?view_enquiry={enquiry_id}", err=exc.message)
    return flash_redirect(
        f"/admin/laboratory?view_enquiry={enquiry_id}",
        msg=f"Issued quotation {qt.quote_no}.",
    )


@router.get("/enquiries/export", response_model=None)
def admin_lab_enquiries_export(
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
        AdminLaboratoryService(db).list_enquiries(q=q, status=status, page=1, per_page=100).items
    )
    rows = [
        [
            e.reference_no,
            e.full_name,
            e.email,
            e.organization,
            e.request_type,
            e.sample_type,
            e.sample_count or "",
            e.status,
        ]
        for e in items
    ]
    return build_csv_response(
        ["ref_no", "name", "email", "organization", "type", "sample_type", "count", "status"],
        rows,
        filename="lab-enquiries.csv",
    )
