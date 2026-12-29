"""Admin User Management HTML views (ADM03): list, search, detail, status, roles, CSV export."""

from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_users_service import (
    VALID_SORT_OPTIONS,
    VALID_STATUS_FILTERS,
    VALID_VERIFIED_FILTERS,
    AdminUsersService,
)

router = APIRouter(prefix="/admin/users", tags=["admin-users"])


def _check_access(
    request: Request,
    user: User | None,
    *,
    super_admin_only: bool = False,
) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin"):
        return None
    if super_admin_only:
        raise ForbiddenError("Only super_admin can assign or revoke user roles.")
    if "users.manage" not in user.permission_codes:
        raise ForbiddenError("You do not have permission to manage users.")
    return None


def _flash_redirect(url: str, *, msg: str = "", err: str = "") -> RedirectResponse:
    sep = "&" if "?" in url else "?"
    if err:
        return RedirectResponse(url=f"{url}{sep}err={quote(err)}", status_code=303)
    if msg:
        return RedirectResponse(url=f"{url}{sep}msg={quote(msg)}", status_code=303)
    return RedirectResponse(url=url, status_code=303)


def _safe_return_url(raw: str, fallback: str) -> str:
    candidate = (raw or "").strip()
    if candidate.startswith("/admin/users") and not candidate.startswith("//"):
        return candidate
    return fallback


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_users_list(
    request: Request,
    q: str = "",
    role: str = "",
    status: str = "",
    verified: str = "",
    sort: str = "newest",
    page: int = 1,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None

    svc = AdminUsersService(db)
    safe_status = status if status in VALID_STATUS_FILTERS else ""
    safe_verified = verified if verified in VALID_VERIFIED_FILTERS else ""
    safe_sort = sort if sort in VALID_SORT_OPTIONS else "newest"
    result = svc.list_users(
        q=q,
        role=role,
        status=safe_status,
        verified=safe_verified,
        sort=safe_sort,
        page=page,
        per_page=20,
    )
    active_filters = {
        k: v
        for k, v in (
            ("q", q.strip()),
            ("role", role.strip()),
            ("status", safe_status),
            ("verified", safe_verified),
            ("sort", safe_sort if safe_sort != "newest" else ""),
        )
        if v
    }
    query_params = f"&{urlencode(active_filters)}" if active_filters else ""
    export_qs = urlencode(
        {
            k: v
            for k, v in (
                ("q", q.strip()),
                ("role", role.strip()),
                ("status", safe_status),
                ("verified", safe_verified),
            )
            if v
        }
    )

    return render_template(
        request,
        "admin/users/list.html",
        {
            "users": result["items"],
            "summary": result["summary"],
            "roles": svc.list_roles(),
            "page": result["page"],
            "total": result["total"],
            "per_page": result["per_page"],
            "total_pages": result["total_pages"],
            "query_params": query_params,
            "export_url": (
                f"/admin/users/export?{export_qs}" if export_qs else "/admin/users/export"
            ),
            "filters": {
                "q": q.strip(),
                "role": role.strip(),
                "status": safe_status,
                "verified": safe_verified,
                "sort": safe_sort,
            },
            "can_manage_roles": user.has_role("super_admin"),
            "is_super_admin": user.has_role("super_admin"),
            "message": msg or None,
            "error": err or None,
        },
    )


@router.get("/export", response_model=None)
def admin_users_export(
    request: Request,
    q: str = "",
    role: str = "",
    status: str = "",
    verified: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None

    safe_status = status if status in VALID_STATUS_FILTERS else ""
    safe_verified = verified if verified in VALID_VERIFIED_FILTERS else ""
    csv_data = AdminUsersService(db).export_users_csv(
        user,
        q=q,
        role=role,
        status=safe_status,
        verified=safe_verified,
    )
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="curevita-users.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{user_id}", response_model=None)
def admin_users_detail(
    user_id: int,
    request: Request,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None

    svc = AdminUsersService(db)
    detail = svc.get_user_detail(user_id)
    target_user = detail["user"]
    return render_template(
        request,
        "admin/users/detail.html",
        {
            "target_user": target_user,
            "is_locked": detail["is_locked"],
            "activity_counts": detail["activity_counts"],
            "recent_audit": detail["recent_audit"],
            "all_roles": svc.list_roles(),
            "can_manage_roles": user.has_role("super_admin"),
            "can_toggle_status": (
                target_user.id != user.id
                and (not target_user.has_role("super_admin") or user.has_role("super_admin"))
            ),
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/{user_id}/status", response_model=None)
def admin_users_status_update(
    user_id: int,
    request: Request,
    is_active: str = Form(default=""),
    reason: str = Form(default=""),
    next_url: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None

    target_active = is_active.strip().lower() in ("1", "true", "on", "yes", "active")
    dest = _safe_return_url(next_url, f"/admin/users/{user_id}")
    try:
        AdminUsersService(db).set_user_active(
            user,
            user_id,
            is_active=target_active,
            reason=reason,
        )
    except AppError as exc:
        return _flash_redirect(dest, err=exc.message)
    msg = (
        "User account activated."
        if target_active
        else "User account deactivated and active sessions revoked."
    )
    return _flash_redirect(dest, msg=msg)


@router.post("/{user_id}/roles", response_model=None)
def admin_users_roles_update(
    user_id: int,
    request: Request,
    roles: list[str] = Form(default=[]),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user, super_admin_only=True)
    if guard is not None:
        return guard
    assert user is not None

    try:
        updated = AdminUsersService(db).set_user_roles(user, user_id, role_names=roles)
    except AppError as exc:
        return _flash_redirect(f"/admin/users/{user_id}", err=exc.message)
    role_text = ", ".join(updated.role_names)
    return _flash_redirect(f"/admin/users/{user_id}", msg=f"Updated roles: {role_text}.")
