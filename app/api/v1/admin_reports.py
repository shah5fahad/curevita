"""JSON API & multi-format export endpoints for ADM25 Reports & Analytics (reports.view)."""

from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.identity import User
from app.services.admin_reports_service import AdminReportsService

router = APIRouter(prefix="/api/v1/admin/reports", tags=["admin-reports-api"])


@router.get("", summary="Report summary metrics (ADM25)")
def reports_summary_api(
    _actor: User = Depends(require_permission("reports.view")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {"data": AdminReportsService(db).get_summary_cards()}


@router.get(
    "/{report_name}",
    response_model=None,
    summary="Preview or export report in JSON/CSV/XLSX/PDF (ADM25)",
)
def get_or_export_report_api(
    report_name: str,
    format: str = Query(default="json", max_length=10),
    date_from: str = Query(default="", max_length=20),
    date_to: str = Query(default="", max_length=20),
    actor: User = Depends(require_permission("reports.view")),
    db: Session = Depends(get_db),
) -> Response | dict[str, Any]:
    svc = AdminReportsService(db)
    if format.lower() in ("csv", "xlsx", "pdf"):
        return svc.export_report(
            actor, report_name, fmt=format, date_from=date_from, date_to=date_to
        )
    title, headers, rows = svc.build_report(report_name, date_from=date_from, date_to=date_to)
    return {
        "data": {"title": title, "headers": headers, "rows": rows[:100]},
        "meta": {"total": len(rows)},
    }
