"""Read-only JSON API for ADM27 Audit Logs Viewer (super_admin only)."""

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_role
from app.models.identity import User
from app.services.admin_audit_service import AdminAuditService

router = APIRouter(prefix="/api/v1/admin/audit-logs", tags=["admin-audit-api"])


def _parse_actor_id(raw: str) -> int | None:
    cleaned = (raw or "").strip()
    return int(cleaned) if cleaned.isdigit() else None


@router.get("", summary="List append-only audit logs — super_admin only (ADM27)")
def list_admin_audit_logs(
    q: str = Query(default="", max_length=120),
    actor_id: str = Query(default="", max_length=20),
    action: str = Query(default="", max_length=120),
    entity_type: str = Query(default="", max_length=80),
    date_from: str = Query(default="", max_length=20),
    date_to: str = Query(default="", max_length=20),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=25, ge=1, le=100),
    _actor: User = Depends(require_role("super_admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    result = AdminAuditService(db).list_logs(
        q=q,
        actor_id=_parse_actor_id(actor_id),
        action=action,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
        page=page,
        per_page=per_page,
    )
    return {
        "data": result["items"],
        "meta": {
            "total": result["total"],
            "page": result["page"],
            "per_page": result["per_page"],
            "total_pages": result["total_pages"],
            "summary": result["summary"],
        },
    }


@router.get("/export", summary="Export filtered audit logs as CSV — super_admin only (ADM27)")
def export_admin_audit_logs(
    q: str = Query(default="", max_length=120),
    actor_id: str = Query(default="", max_length=20),
    action: str = Query(default="", max_length=120),
    entity_type: str = Query(default="", max_length=80),
    date_from: str = Query(default="", max_length=20),
    date_to: str = Query(default="", max_length=20),
    actor: User = Depends(require_role("super_admin")),
    db: Session = Depends(get_db),
) -> Response:
    csv_data = AdminAuditService(db).export_csv(
        actor,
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


@router.get("/{log_id}", summary="Read a single audit log entry — super_admin only (ADM27)")
def get_admin_audit_log(
    log_id: int,
    _actor: User = Depends(require_role("super_admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return {"data": AdminAuditService(db).get_log(log_id)}
