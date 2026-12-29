"""Admin HTML views for ADM25 Reports & Analytics (reports.view)."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_reports_service import (
    REPORT_TITLES,
    VALID_REPORT_NAMES,
    AdminReportsService,
)

router = APIRouter(prefix="/admin/reports", tags=["admin-reports"])


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "reports.view" in user.permission_codes:
        return None
    raise ForbiddenError("Reports and exports require admin access.")


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_reports_index(
    request: Request,
    report: str = "applications",
    date_from: str = "",
    date_to: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    selected = report if report in VALID_REPORT_NAMES else "applications"
    svc = AdminReportsService(db)
    title, headers, rows = svc.build_report(selected, date_from=date_from, date_to=date_to)
    return render_template(
        request,
        "admin/reports.html",
        {
            "summary": svc.get_summary_cards(),
            "report_names": VALID_REPORT_NAMES,
            "report_titles": REPORT_TITLES,
            "selected_report": selected,
            "report_title": title,
            "headers": headers,
            "rows": rows[:100],
            "total_rows": len(rows),
            "date_from": date_from,
            "date_to": date_to,
        },
    )


@router.get("/{report_name}/export", response_model=None)
def admin_reports_export(
    report_name: str,
    request: Request,
    format: str = "csv",
    date_from: str = "",
    date_to: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    return AdminReportsService(db).export_report(
        user,
        report_name,
        fmt=format,
        date_from=date_from,
        date_to=date_to,
    )
