"""Admin HTML views for ADM08 Internships & Programs (programs.manage)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_crud import build_csv_response, flash_redirect
from app.services.admin_internships_service import (
    VALID_APPLICATION_STATUSES,
    VALID_BATCH_STATUSES,
    VALID_PROGRAM_STATUSES,
    VALID_PROGRAM_TYPES,
    AdminInternshipsService,
)

router = APIRouter(prefix="/admin/internships", tags=["admin-internships"])


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "programs.manage" in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to manage internships and programs.")


def _to_int(raw: str, default: int = 50) -> int:
    try:
        return int(raw.strip())
    except (ValueError, AttributeError):
        return default


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_internships_index(
    request: Request,
    q: str = "",
    program_type: str = "",
    status: str = "",
    program_id: int | None = None,
    new: int = 0,
    edit: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    svc = AdminInternshipsService(db)
    programs = svc.list_programs(q=q, program_type=program_type, status=status).items
    editing = svc.get_program_full(edit) if edit else None
    selected = None
    if editing is not None:
        selected = editing
    elif program_id:
        selected = svc.get_program_full(program_id)
    elif programs and not new:
        selected = svc.get_program_full(programs[0].id)

    applications = svc.list_applications(selected.id) if selected else []
    certificates = svc.list_certificates(selected.id) if selected else []
    return render_template(
        request,
        "admin/internships.html",
        {
            "programs": programs,
            "selected_program": selected,
            "editing": editing,
            "show_create_form": bool(new),
            "applications": applications,
            "certificates": certificates,
            "program_types": VALID_PROGRAM_TYPES,
            "program_statuses": VALID_PROGRAM_STATUSES,
            "batch_statuses": VALID_BATCH_STATUSES,
            "application_statuses": VALID_APPLICATION_STATUSES,
            "filter_q": q.strip(),
            "selected_type": program_type,
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("", response_model=None)
def admin_program_save(
    request: Request,
    program_id: str = Form(default=""),
    title: str = Form(default=""),
    slug: str = Form(default=""),
    program_type: str = Form(default="internship"),
    summary: str = Form(default=""),
    description_html: str = Form(default=""),
    eligibility_text: str = Form(default=""),
    duration_text: str = Form(default=""),
    fee_amount: str = Form(default=""),
    fee_currency: str = Form(default="INR"),
    fee_note: str = Form(default=""),
    instructions: str = Form(default=""),
    status: str = Form(default="open"),
    is_featured: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        pid = int(program_id) if program_id.strip().isdigit() else None
        row = AdminInternshipsService(db).save_program(
            user,
            program_id=pid,
            title=title,
            slug=slug,
            program_type=program_type,
            summary=summary,
            description_html=description_html,
            eligibility_text=eligibility_text,
            duration_text=duration_text,
            fee_amount=fee_amount,
            fee_currency=fee_currency,
            fee_note=fee_note,
            instructions=instructions,
            status=status,
            is_featured=is_featured.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return flash_redirect("/admin/internships", err=exc.message)
    return flash_redirect(f"/admin/internships?program_id={row.id}", msg="Program saved.")


@router.post("/{program_id}/delete", response_model=None)
def admin_program_delete(
    program_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminInternshipsService(db).delete_program(user, program_id)
    return flash_redirect("/admin/internships", msg="Program deleted.")


@router.post("/{program_id}/batches", response_model=None)
def admin_batch_create(
    program_id: int,
    request: Request,
    code: str = Form(default=""),
    title: str = Form(default=""),
    start_date: str = Form(default=""),
    end_date: str = Form(default=""),
    capacity: str = Form(default="50"),
    status: str = Form(default="upcoming"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminInternshipsService(db).create_batch(
            user,
            program_id=program_id,
            code=code,
            title=title,
            start_date=start_date or None,
            end_date=end_date or None,
            capacity=_to_int(capacity, 50),
            status=status,
        )
    except AppError as exc:
        return flash_redirect(f"/admin/internships?program_id={program_id}", err=exc.message)
    return flash_redirect(f"/admin/internships?program_id={program_id}", msg="Batch created.")


@router.post("/batches/{batch_id}/status", response_model=None)
def admin_batch_status(
    batch_id: int,
    request: Request,
    status: str = Form(default="active"),
    program_id: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    dest = (
        f"/admin/internships?program_id={program_id}"
        if program_id.strip().isdigit()
        else "/admin/internships"
    )
    try:
        AdminInternshipsService(db).update_batch_status(user, batch_id, status)
    except AppError as exc:
        return flash_redirect(dest, err=exc.message)
    return flash_redirect(dest, msg=f"Batch marked {status}.")


@router.post("/batches/{batch_id}/delete", response_model=None)
def admin_batch_delete(
    batch_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    b = AdminInternshipsService(db).delete_batch(user, batch_id)
    return flash_redirect(f"/admin/internships?program_id={b.program_id}", msg="Batch deleted.")


@router.post("/applications/{application_id}/status", response_model=None)
def admin_program_application_status(
    application_id: int,
    request: Request,
    status: str = Form(default="under_review"),
    batch_id: str = Form(default=""),
    program_id: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    dest = (
        f"/admin/internships?program_id={program_id}"
        if program_id.strip().isdigit()
        else "/admin/internships"
    )
    try:
        parsed_batch = int(batch_id) if batch_id.strip().isdigit() else None
        row = AdminInternshipsService(db).update_application(
            user, application_id, status=status, batch_id=parsed_batch
        )
    except AppError as exc:
        return flash_redirect(dest, err=exc.message)
    return flash_redirect(dest, msg=f"Application {row.reference_no} marked {row.status}.")


@router.post("/applications/{application_id}/certificate", response_model=None)
def admin_program_certificate_issue(
    application_id: int,
    request: Request,
    program_id: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    dest = (
        f"/admin/internships?program_id={program_id}"
        if program_id.strip().isdigit()
        else "/admin/internships"
    )
    cert = AdminInternshipsService(db).issue_certificate(user, application_id)
    return flash_redirect(dest, msg=f"Issued certificate {cert.certificate_no}.")


@router.post("/certificates/{certificate_id}/revoke", response_model=None)
def admin_program_certificate_revoke(
    certificate_id: int,
    request: Request,
    reason: str = Form(default=""),
    program_id: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    dest = (
        f"/admin/internships?program_id={program_id}"
        if program_id.strip().isdigit()
        else "/admin/internships"
    )
    try:
        cert = AdminInternshipsService(db).revoke_certificate(user, certificate_id, reason)
    except AppError as exc:
        return flash_redirect(dest, err=exc.message)
    return flash_redirect(dest, msg=f"Revoked certificate {cert.certificate_no}.")


@router.get("/{program_id}/applications/export", response_model=None)
def admin_program_applications_export(
    program_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    apps = AdminInternshipsService(db).list_applications(program_id)
    rows = [
        [
            a.reference_no,
            a.full_name,
            a.email,
            a.organization,
            a.qualification,
            a.batch.code if a.batch else "",
            "yes" if a.is_eligible else "no",
            a.status,
        ]
        for a in apps
    ]
    return build_csv_response(
        ["ref_no", "name", "email", "organization", "qualification", "batch", "eligible", "status"],
        rows,
        filename=f"program-{program_id}-enrollments.csv",
    )
