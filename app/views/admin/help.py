"""Admin HTML views for CurevitaHelp management (opportunities, institutions, plans, enquiries)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_crud import build_csv_response, flash_redirect
from app.services.help_service import (
    VALID_AD_ENQUIRY_STATUSES,
    VALID_INSTITUTION_STATUSES,
    VALID_OPPORTUNITY_STATUSES,
    VALID_OPPORTUNITY_TYPES,
    CurevitaHelpService,
)

router = APIRouter(prefix="/admin/help", tags=["admin-help"])


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "cms.manage" in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to manage CurevitaHelp.")


def _to_int(raw: str, default: int = 0) -> int:
    try:
        return int(raw.strip())
    except (ValueError, AttributeError):
        return default


def _to_bool(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "on", "yes")


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_help_index(
    request: Request,
    q: str = "",
    opp_type: str = "",
    opp_status: str = "",
    inst_status: str = "",
    enq_status: str = "",
    edit_opp: int | None = None,
    edit_plan: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    svc = CurevitaHelpService(db)
    opportunities = svc.list_opportunities(
        opportunity_type=opp_type,
        q=q,
        include_non_active=True,
        status=opp_status,
        page=1,
        per_page=100,
    ).items
    institutions = svc.list_institutions(
        q=q,
        include_non_approved=True,
        status=inst_status,
        page=1,
        per_page=100,
    ).items
    plans = svc.list_plans(active_only=False)
    enquiries = svc.list_ad_enquiries(status=enq_status)

    editing_opp = None
    if edit_opp is not None:
        try:
            editing_opp = svc.get_opportunity_by_id(edit_opp)
        except AppError:
            editing_opp = None

    editing_plan = None
    if edit_plan is not None:
        try:
            editing_plan = svc.get_plan(edit_plan)
        except AppError:
            editing_plan = None

    return render_template(
        request,
        "admin/help.html",
        {
            "opportunities": opportunities,
            "institutions": institutions,
            "plans": plans,
            "enquiries": enquiries,
            "editing_opp": editing_opp,
            "editing_plan": editing_plan,
            "opportunity_types": VALID_OPPORTUNITY_TYPES,
            "opportunity_statuses": VALID_OPPORTUNITY_STATUSES,
            "institution_statuses": VALID_INSTITUTION_STATUSES,
            "enquiry_statuses": VALID_AD_ENQUIRY_STATUSES,
            "filter_q": q.strip(),
            "selected_opp_type": opp_type,
            "selected_opp_status": opp_status,
            "selected_inst_status": inst_status,
            "selected_enq_status": enq_status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/opportunities", response_model=None)
def admin_help_opportunity_save(
    request: Request,
    opp_id: str = Form(default=""),
    opportunity_type: str = Form(default="job"),
    title: str = Form(default=""),
    slug: str = Form(default=""),
    organization: str = Form(default=""),
    location: str = Form(default=""),
    closing_date: str = Form(default=""),
    summary: str = Form(default=""),
    details_html: str = Form(default=""),
    apply_url: str = Form(default=""),
    status: str = Form(default="active"),
    is_featured: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(opp_id) if opp_id.strip().isdigit() else None
        CurevitaHelpService(db).save_opportunity(
            user,
            opp_id=parsed_id,
            opportunity_type=opportunity_type,
            title=title,
            slug=slug,
            organization=organization,
            location=location,
            closing_date=closing_date or None,
            summary=summary,
            details_html=details_html,
            apply_url=apply_url,
            is_featured=_to_bool(is_featured),
            status=status,
        )
    except AppError as exc:
        return flash_redirect("/admin/help", err=exc.message)
    return flash_redirect("/admin/help", msg="Opportunity saved.")


@router.post("/opportunities/{opp_id}/delete", response_model=None)
def admin_help_opportunity_delete(
    opp_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        CurevitaHelpService(db).delete_opportunity(user, opp_id)
    except AppError as exc:
        return flash_redirect("/admin/help", err=exc.message)
    return flash_redirect("/admin/help", msg="Opportunity deleted.")


@router.post("/institutions/{inst_id}/status", response_model=None)
def admin_help_institution_status(
    inst_id: int,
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
        row = CurevitaHelpService(db).update_institution_status(user, inst_id, status)
    except AppError as exc:
        return flash_redirect("/admin/help", err=exc.message)
    return flash_redirect("/admin/help", msg=f"Institution '{row.name}' set to {row.status}.")


@router.post("/institutions/{inst_id}/delete", response_model=None)
def admin_help_institution_delete(
    inst_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        CurevitaHelpService(db).delete_institution(user, inst_id)
    except AppError as exc:
        return flash_redirect("/admin/help", err=exc.message)
    return flash_redirect("/admin/help", msg="Institution removed.")


@router.post("/plans", response_model=None)
def admin_help_plan_save(
    request: Request,
    plan_id: str = Form(default=""),
    name: str = Form(default=""),
    slug: str = Form(default=""),
    tagline: str = Form(default=""),
    price_amount: str = Form(default=""),
    currency: str = Form(default="INR"),
    duration_text: str = Form(default=""),
    benefits: str = Form(default=""),
    sort_order: str = Form(default="0"),
    is_featured: str = Form(default=""),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(plan_id) if plan_id.strip().isdigit() else None
        CurevitaHelpService(db).save_plan(
            user,
            plan_id=parsed_id,
            name=name,
            slug=slug,
            tagline=tagline,
            price_amount=price_amount,
            currency=currency,
            duration_text=duration_text,
            benefits=benefits,
            is_featured=_to_bool(is_featured),
            is_active=_to_bool(is_active),
            sort_order=_to_int(sort_order, 0),
        )
    except AppError as exc:
        return flash_redirect("/admin/help", err=exc.message)
    return flash_redirect("/admin/help", msg="Membership/promotional plan saved.")


@router.post("/plans/{plan_id}/delete", response_model=None)
def admin_help_plan_delete(
    plan_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        CurevitaHelpService(db).delete_plan(user, plan_id)
    except AppError as exc:
        return flash_redirect("/admin/help", err=exc.message)
    return flash_redirect("/admin/help", msg="Plan deleted.")


@router.post("/enquiries/{enquiry_id}/status", response_model=None)
def admin_help_enquiry_status(
    enquiry_id: int,
    request: Request,
    status: str = Form(default="in_progress"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        row = CurevitaHelpService(db).update_ad_enquiry_status(user, enquiry_id, status)
    except AppError as exc:
        return flash_redirect("/admin/help", err=exc.message)
    return flash_redirect("/admin/help", msg=f"Enquiry {row.reference_no} updated.")


@router.get("/enquiries/export", response_model=None)
def admin_help_enquiries_export(
    request: Request,
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    items = CurevitaHelpService(db).list_ad_enquiries(status=status)
    rows = [
        [
            e.reference_no,
            e.organization,
            e.contact_name,
            e.email,
            e.phone,
            e.plan.name if e.plan else "",
            e.status,
            e.message,
            e.created_at.isoformat() if e.created_at else "",
        ]
        for e in items
    ]
    return build_csv_response(
        [
            "Reference No",
            "Organization",
            "Contact Name",
            "Email",
            "Phone",
            "Plan",
            "Status",
            "Message",
            "Created At",
        ],
        rows,
        filename="curevitahelp-enquiries.csv",
    )
