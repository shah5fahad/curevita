"""JSON API endpoints for Admin User Management (ADM03)."""

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission, require_role
from app.models.identity import User
from app.schemas.admin_users import (
    AdminUserRolesUpdateRequest,
    AdminUserStatusUpdateRequest,
)
from app.services.admin_users_service import AdminUsersService

router = APIRouter(prefix="/api/v1/admin/users", tags=["admin-users-api"])


@router.get("", summary="List and filter users (ADM03)")
def list_admin_users(
    q: str = Query(default="", max_length=120),
    role: str = Query(default="", max_length=50),
    status: str = Query(default="", max_length=20),
    verified: str = Query(default="", max_length=10),
    sort: str = Query(default="newest", max_length=20),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    _actor: User = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = AdminUsersService(db)
    result = svc.list_users(
        q=q,
        role=role,
        status=status,
        verified=verified,
        sort=sort,
        page=page,
        per_page=per_page,
    )
    return {
        "data": [svc.serialize_user(u) for u in result["items"]],
        "meta": {
            "total": result["total"],
            "page": result["page"],
            "per_page": result["per_page"],
            "total_pages": result["total_pages"],
            "summary": result["summary"],
        },
    }


@router.get("/export", summary="Export filtered users as CSV (ADM03)")
def export_admin_users(
    q: str = Query(default="", max_length=120),
    role: str = Query(default="", max_length=50),
    status: str = Query(default="", max_length=20),
    verified: str = Query(default="", max_length=10),
    actor: User = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
) -> Response:
    csv_data = AdminUsersService(db).export_users_csv(
        actor,
        q=q,
        role=role,
        status=status,
        verified=verified,
    )
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="curevita-users.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{user_id}", summary="Get user details and activity counts (ADM03)")
def get_admin_user(
    user_id: int,
    _actor: User = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = AdminUsersService(db)
    detail = svc.get_user_detail(user_id)
    return {
        "data": {
            "user": svc.serialize_user(detail["user"]),
            "is_locked": detail["is_locked"],
            "activity_counts": detail["activity_counts"],
            "recent_audit": detail["recent_audit"],
        }
    }


@router.patch("/{user_id}/status", summary="Activate or deactivate a user account (ADM03)")
def update_admin_user_status(
    user_id: int,
    payload: AdminUserStatusUpdateRequest,
    actor: User = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = AdminUsersService(db)
    updated = svc.set_user_active(
        actor,
        user_id,
        is_active=payload.is_active,
        reason=payload.reason,
    )
    return {"data": svc.serialize_user(updated)}


@router.patch("/{user_id}/roles", summary="Update user roles — super_admin only (ADM03)")
def update_admin_user_roles(
    user_id: int,
    payload: AdminUserRolesUpdateRequest,
    actor: User = Depends(require_role("super_admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = AdminUsersService(db)
    updated = svc.set_user_roles(actor, user_id, role_names=payload.roles)
    return {"data": svc.serialize_user(updated)}
