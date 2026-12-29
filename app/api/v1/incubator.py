"""JSON API endpoints for Technology Business Incubator (CBAT-TBI: P16, P98–P106)."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.identity import User
from app.services.incubator_service import (
    INCUBATOR_STAGES,
    INCUBATOR_VERTICALS,
    IncubatorService,
)

router = APIRouter(prefix="/api/v1", tags=["incubator-api"])


class FounderPayload(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    role_title: str = ""
    email: str = ""
    linkedin_url: str = ""
    bio: str = ""


class StartupApplyPayload(BaseModel):
    name: str = Field(min_length=2, max_length=220)
    vertical: str
    stage: str = "pre_incubation"
    summary: str = ""
    website_url: str = ""
    founders: list[FounderPayload] = Field(default_factory=list)


class ProjectSubmitPayload(BaseModel):
    startup_id: int
    title: str = Field(min_length=3, max_length=220)
    summary: str = ""
    ip_status: str = "Pending Assessment"
    funding_info: str = ""
    commercialization_stage: str = "Concept / Lab Validation"


class MilestoneUpdatePayload(BaseModel):
    progress_pct: int = Field(ge=0, le=100)
    status: str | None = None
    notes: str | None = None


@router.get("/incubator", summary="CBAT-TBI overview, stages, verticals, and portfolio summary")
def incubator_overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    svc = IncubatorService(db)
    portfolio = svc.list_public_startups()
    mentors = svc.list_mentors()
    return {
        "data": {
            "stages": list(INCUBATOR_STAGES.values()),
            "verticals": INCUBATOR_VERTICALS,
            "portfolio_count": len(portfolio),
            "mentor_count": len(mentors),
        }
    }


@router.get("/incubator/verticals", summary="List the six CBAT-TBI specialized verticals")
def incubator_verticals() -> dict[str, Any]:
    return {"data": INCUBATOR_VERTICALS}


@router.get("/incubator/portfolio", summary="List public incubator startup portfolio")
def incubator_portfolio(
    vertical: str = Query(default="", max_length=80),
    stage: str = Query(default="", max_length=30),
    q: str = Query(default="", max_length=120),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = IncubatorService(db)
    rows = svc.list_public_startups(vertical=vertical, stage=stage, q=q)
    return {"data": [svc.serialize_startup(s) for s in rows]}


@router.get("/incubator/mentors", summary="List active incubator mentors")
def incubator_mentors(
    vertical: str = Query(default="", max_length=80),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = IncubatorService(db)
    rows = svc.list_mentors(vertical=vertical, active_only=True)
    return {"data": [svc.serialize_mentor(m) for m in rows]}


@router.post("/incubator/startups", summary="Submit startup application & founder profiles (P104)")
def incubator_apply_startup(
    payload: StartupApplyPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = IncubatorService(db)
    row = svc.apply_startup(
        user,
        name=payload.name,
        vertical=payload.vertical,
        stage=payload.stage,
        summary=payload.summary,
        website_url=payload.website_url,
        founders=[f.model_dump() for f in payload.founders],
    )
    return {"data": svc.serialize_startup(row, include_projects=True)}


@router.post("/incubator/projects", summary="Submit innovation project for a startup (P105)")
def incubator_submit_project(
    payload: ProjectSubmitPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = IncubatorService(db)
    row = svc.submit_project(user, **payload.model_dump())
    return {"data": svc.serialize_project(row)}


@router.get("/me/incubator/startups", summary="List authenticated user's startups & projects")
def my_incubator_startups(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = IncubatorService(db)
    rows = svc.list_user_startups(user)
    return {"data": [svc.serialize_startup(s, include_projects=True) for s in rows]}


@router.get("/me/incubator/projects/{project_id}", summary="Get project details & tracking info")
def my_incubator_project(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = IncubatorService(db)
    row = svc.get_project(project_id, actor=user)
    return {"data": svc.serialize_project(row)}


@router.patch(
    "/me/incubator/projects/{project_id}/milestones/{milestone_id}",
    summary="Update milestone progress for a founder's project",
)
def my_incubator_milestone_update(
    project_id: int,
    milestone_id: int,
    payload: MilestoneUpdatePayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = IncubatorService(db)
    ms = svc.update_milestone_progress(
        user,
        project_id=project_id,
        milestone_id=milestone_id,
        progress_pct=payload.progress_pct,
        status=payload.status,
        notes=payload.notes,
    )
    return {"data": svc.serialize_milestone(ms)}
