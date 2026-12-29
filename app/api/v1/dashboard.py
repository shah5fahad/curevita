"""JSON API endpoint for the authenticated User Dashboard overview (A06)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.identity import User
from app.schemas.dashboard import ProfileUpdateRequest
from app.services.dashboard_service import UserDashboardService

router = APIRouter(prefix="/api/v1/me", tags=["user-dashboard-api"])


@router.get("/dashboard", summary="User dashboard overview stats & recent activity (A06)")
def get_my_dashboard(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return {"data": UserDashboardService(db).get_overview(user.id)}


@router.get("/profile", summary="Get current user's personal & academic profile (A07)")
def get_my_profile(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return {"data": UserDashboardService(db).serialize_profile(user)}


@router.patch("/profile", summary="Update current user's personal & academic profile (A07)")
def update_my_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = UserDashboardService(db)
    updated = svc.update_profile(user, payload)
    return {"data": svc.serialize_profile(updated)}
