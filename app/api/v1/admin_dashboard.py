"""JSON API endpoint for the Admin Overview Dashboard statistics & charts (ADM02)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_role
from app.models.identity import User
from app.services.admin_dashboard_service import AdminDashboardService

router = APIRouter(prefix="/api/v1/admin/dashboard", tags=["admin-dashboard-api"])


@router.get("/stats", summary="Admin dashboard KPIs, charts, attention queue & activity (ADM02)")
def get_admin_dashboard_stats(
    months: int = Query(default=6, ge=3, le=12, description="Monthly trend window (3, 6, or 12)"),
    _user: User = Depends(require_role("super_admin", "admin", "editor", "reviewer")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return {"data": AdminDashboardService(db).get_overview(months=months)}
