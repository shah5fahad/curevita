"""Read-only Admin HTML views for ADM27 Audit Logs Viewer (super_admin only)."""

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_audit_service import AdminAuditService

router = APIRouter(prefix="/admin/audit-logs", tags=["admin-audit"])


def _check_super_admin(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if not user.has_role("super_admin"):
        raise ForbiddenError("Audit logs are restricted to super_admin accounts.")
    return None


def _parse_actor_id(raw: str) -> int | None:
    cleaned = (raw or "").strip()
    return int(cleaned) if cleaned.isdigit() else None


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_audit_logs_list(
    request: Request,
    q: str = "",
    actor_id: str = "",
    action: str = "",
    entity_type: str = "",
    date_from: str = "",
    date_to: str = "",
    page: int = 1,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_super_admin(request, user)
    if guard is not None:
        return guard

    parsed_actor = _parse_actor_id(actor_id)
    result = AdminAuditService(db).list_logs(
        q=q,
        actor_id=parsed_actor,
        action=action,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
        page=page,
        per_page=25,
    )
    active_filters = {
        k: v
        for k, v in (
            ("q", q.strip()),
            ("actor_id", str(parsed_actor) if parsed_actor is not None else ""),
            ("action", action.strip()),
            ("entity_type", entity_type.strip()),
            ("date_from", date_from.strip()),
            ("date_to", date_to.strip()),
        )
        if v
    }
    qs = urlencode(active_filters)
    query_params = f"&{qs}" if qs else ""
    export_url = f"/admin/audit-logs/export?{qs}" if qs else "/admin/audit-logs/export"

    return render_template(
        request,
        "admin/audit_logs/list.html",
        {
            "logs": result["items"],
            "summary": result["summary"],
            "options": result["options"],
            "page": result["page"],
            "total": result["total"],
            "per_page": result["per_page"],
            "total_pages": result["total_pages"],
            "query_params": query_params,
            "export_url": export_url,
            "filters": {
                "q": q.strip(),
                "actor_id": str(parsed_actor) if parsed_actor is not None else "",
                "action": action.strip(),
                "entity_type": entity_type.strip(),
                "date_from": date_from.strip(),
                "date_to": date_to.strip(),
            },
        },
    )


@router.get("/export", response_model=None)
def admin_audit_logs_export(
    request: Request,
    q: str = "",
    actor_id: str = "",
    action: str = "",
    entity_type: str = "",
    date_from: str = "",
    date_to: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_super_admin(request, user)
    if guard is not None:
        return guard
    assert user is not None

    csv_data = AdminAuditService(db).export_csv(
        user,
        q=q,
        actor_id=_parse_actor_id(actor_id),
        action=action,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
    )
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="curevita-audit-logs.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{log_id}", response_model=None)
def admin_audit_logs_detail(
    log_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_super_admin(request, user)
    if guard is not None:
        return guard

    entry = AdminAuditService(db).get_log(log_id)
    return render_template(
        request,
        "admin/audit_logs/detail.html",
        {"entry": entry},
    )
