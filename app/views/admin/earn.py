"""Admin HTML views for ADM17 Earn with Curevita management (payments.verify / super_admin)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_crud import build_csv_response, flash_redirect
from app.services.earn_service import (
    PROGRAM_MAP,
    VALID_AFFILIATE_STATUSES,
    VALID_COMMISSION_STATUSES,
    VALID_PAYOUT_STATUSES,
    EarnService,
)

router = APIRouter(prefix="/admin/earn", tags=["admin-earn"])


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "payments.verify" in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to manage affiliates and payouts.")


def _to_bool(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "on", "yes")


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_earn_index(
    request: Request,
    status: str = "",
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    data = EarnService(db).list_admin_overview(status=status)
    return render_template(
        request,
        "admin/earn.html",
        {
            **data,
            "program_map": PROGRAM_MAP,
            "affiliate_statuses": VALID_AFFILIATE_STATUSES,
            "commission_statuses": VALID_COMMISSION_STATUSES,
            "payout_statuses": VALID_PAYOUT_STATUSES,
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/affiliates/{aff_id}/status", response_model=None)
def admin_earn_affiliate_status(
    aff_id: int,
    request: Request,
    status: str = Form(default="approved"),
    commission_pct: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        EarnService(db).approve_or_update_affiliate(
            user,
            affiliate_id=aff_id,
            status=status,
            commission_pct=commission_pct if commission_pct.strip() else None,
        )
    except AppError as exc:
        return flash_redirect("/admin/earn", err=exc.message)
    return flash_redirect("/admin/earn", msg=f"Affiliate #{aff_id} set to {status}.")


@router.post("/codes/{code_id}/update", response_model=None)
def admin_earn_code_update(
    code_id: int,
    request: Request,
    commission_pct: str = Form(default="10"),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        rc = EarnService(db).update_referral_code(
            user,
            code_id=code_id,
            commission_pct=commission_pct,
            is_active=_to_bool(is_active),
        )
    except AppError as exc:
        return flash_redirect("/admin/earn", err=exc.message)
    return flash_redirect("/admin/earn", msg=f"Referral code {rc.code} updated.")


@router.post("/commissions/{comm_id}/status", response_model=None)
def admin_earn_commission_status(
    comm_id: int,
    request: Request,
    status: str = Form(default="approved"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        EarnService(db).update_commission_status(user, comm_id, status)
    except AppError as exc:
        return flash_redirect("/admin/earn", err=exc.message)
    return flash_redirect("/admin/earn", msg=f"Commission #{comm_id} updated to {status}.")


@router.post("/payouts/{payout_id}/status", response_model=None)
def admin_earn_payout_status(
    payout_id: int,
    request: Request,
    status: str = Form(default="approved"),
    reference_note: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        EarnService(db).process_payout(
            user,
            payout_id=payout_id,
            status=status,
            reference_note=reference_note,
        )
    except AppError as exc:
        return flash_redirect("/admin/earn", err=exc.message)
    return flash_redirect("/admin/earn", msg=f"Payout request #{payout_id} set to {status}.")


@router.get("/affiliates/export", response_model=None)
def admin_earn_affiliates_export(
    request: Request,
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    data = EarnService(db).list_admin_overview(status=status)
    rows = []
    for a in data["affiliates"]:
        u = data["users_map"].get(a.user_id)
        code_str = ", ".join(f"{c.code} ({c.commission_pct}%)" for c in (a.referral_codes or []))
        rows.append(
            [
                a.id,
                u.full_name if u else "",
                u.email if u else "",
                PROGRAM_MAP.get(a.program_type, {}).get("title", a.program_type),
                a.status,
                code_str,
                a.notes,
            ]
        )
    return build_csv_response(
        ["ID", "Name", "Email", "Program", "Status", "Referral Codes", "Notes"],
        rows,
        filename="earn-affiliates.csv",
    )
