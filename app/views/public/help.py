"""Public HTML views for CurevitaHelp (P11, P77–P83)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError
from app.core.templates import render_template
from app.models.identity import User
from app.services.help_service import (
    CAREER_TYPES,
    INTERNSHIP_TYPES,
    RESEARCH_TYPES,
    VALID_INSTITUTION_TYPES,
    CurevitaHelpService,
)

router = APIRouter(prefix="/curevitahelp", tags=["curevita-help"])


@router.get("", response_model=None)
@router.get("/", response_model=None)
def help_index(request: Request, db: Session = Depends(get_db)) -> Response:
    svc = CurevitaHelpService(db)
    careers = svc.list_opportunities(types=CAREER_TYPES, per_page=4).items
    research = svc.list_opportunities(types=RESEARCH_TYPES, per_page=4).items
    internships = svc.list_opportunities(types=INTERNSHIP_TYPES, per_page=4).items
    institutions = svc.list_institutions(per_page=4).items
    plans = svc.list_plans(active_only=True)[:3]
    return render_template(
        request,
        "public/help/index.html",
        {
            "careers": careers,
            "research": research,
            "internships": internships,
            "institutions": institutions,
            "plans": plans,
        },
    )


def _render_opportunities(
    request: Request,
    db: Session,
    *,
    heading: str,
    subtitle: str,
    types: tuple[str, ...],
    q: str,
    location: str,
    page: int,
    base_url: str,
) -> Response:
    svc = CurevitaHelpService(db)
    paged = svc.list_opportunities(types=types, q=q, location=location, page=page, per_page=12)
    return render_template(
        request,
        "public/help/opportunities.html",
        {
            "heading": heading,
            "subtitle": subtitle,
            "opportunities": paged.items,
            "page": paged.page,
            "total": paged.total,
            "total_pages": paged.total_pages,
            "filter_q": q.strip(),
            "filter_location": location.strip(),
            "base_url": base_url,
        },
    )


@router.get("/careers", response_model=None)
def help_careers(
    request: Request,
    q: str = "",
    location: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
) -> Response:
    return _render_opportunities(
        request,
        db,
        heading="Career Opportunities (P77)",
        subtitle="Academic, clinical, R&D jobs and walk-in interviews.",
        types=CAREER_TYPES,
        q=q,
        location=location,
        page=page,
        base_url="/curevitahelp/careers",
    )


@router.get("/research", response_model=None)
def help_research(
    request: Request,
    q: str = "",
    location: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
) -> Response:
    return _render_opportunities(
        request,
        db,
        heading="Research & Fellowship Opportunities (P78)",
        subtitle="Fellowships, JRF/SRF positions, grants, and PhD admissions.",
        types=RESEARCH_TYPES,
        q=q,
        location=location,
        page=page,
        base_url="/curevitahelp/research",
    )


@router.get("/internships", response_model=None)
def help_internships(
    request: Request,
    q: str = "",
    location: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
) -> Response:
    return _render_opportunities(
        request,
        db,
        heading="Internship Opportunities (P79)",
        subtitle="Verified external & partner internship openings across life sciences.",
        types=INTERNSHIP_TYPES,
        q=q,
        location=location,
        page=page,
        base_url="/curevitahelp/internships",
    )


@router.get("/opportunities/{slug}", response_model=None)
def help_opportunity_detail(slug: str, request: Request, db: Session = Depends(get_db)) -> Response:
    opp = CurevitaHelpService(db).get_opportunity_by_slug(slug, public_only=True)
    return render_template(request, "public/help/opportunity_detail.html", {"opp": opp})


@router.get("/institutions", response_model=None)
def help_institutions(
    request: Request,
    q: str = "",
    type: str = "",
    state: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
) -> Response:
    svc = CurevitaHelpService(db)
    paged = svc.list_institutions(q=q, institution_type=type, state=state, page=page, per_page=12)
    return render_template(
        request,
        "public/help/institutions.html",
        {
            "institutions": paged.items,
            "states": svc.list_institution_states(),
            "institution_types": VALID_INSTITUTION_TYPES,
            "filter_q": q.strip(),
            "selected_type": type,
            "selected_state": state,
            "page": paged.page,
            "total": paged.total,
            "total_pages": paged.total_pages,
        },
    )


@router.get("/institutions/submit", response_model=None)
def help_institution_submit_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    return render_template(
        request,
        "public/help/institution_submit.html",
        {"institution_types": VALID_INSTITUTION_TYPES, "submitted": None, "error": None},
    )


@router.post("/institutions/submit", response_model=None)
def help_institution_submit_post(
    request: Request,
    name: str = Form(default=""),
    institution_type: str = Form(default="university"),
    state: str = Form(default=""),
    city: str = Form(default=""),
    website_url: str = Form(default=""),
    contact_email: str = Form(default=""),
    description: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    try:
        inst = CurevitaHelpService(db).submit_institution(
            user,
            name=name,
            institution_type=institution_type,
            state=state,
            city=city,
            website_url=website_url,
            contact_email=contact_email,
            description=description,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/help/institution_submit.html",
            {
                "institution_types": VALID_INSTITUTION_TYPES,
                "submitted": None,
                "error": exc.message,
            },
            status_code=400,
        )
    return render_template(
        request,
        "public/help/institution_submit.html",
        {"institution_types": VALID_INSTITUTION_TYPES, "submitted": inst, "error": None},
    )


@router.get("/institutions/{slug}", response_model=None)
def help_institution_detail(slug: str, request: Request, db: Session = Depends(get_db)) -> Response:
    inst = CurevitaHelpService(db).get_institution_by_slug(slug, public_only=True)
    return render_template(request, "public/help/institution_detail.html", {"inst": inst})


@router.get("/plans", response_model=None)
def help_plans(request: Request, db: Session = Depends(get_db)) -> Response:
    plans = CurevitaHelpService(db).list_plans(active_only=True)
    return render_template(
        request,
        "public/help/plans.html",
        {"plans": plans, "enquiry": None, "error": None},
    )


@router.post("/plans", response_model=None)
def help_plans_enquire(
    request: Request,
    organization: str = Form(default=""),
    contact_name: str = Form(default=""),
    email: str = Form(default=""),
    phone: str = Form(default=""),
    plan_id: str = Form(default=""),
    message: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Response:
    svc = CurevitaHelpService(db)
    plans = svc.list_plans(active_only=True)
    try:
        parsed_plan = int(plan_id) if plan_id.strip().isdigit() else None
        enq = svc.submit_ad_enquiry(
            organization=organization,
            contact_name=contact_name,
            email=email,
            phone=phone,
            plan_id=parsed_plan,
            message=message,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/help/plans.html",
            {"plans": plans, "enquiry": None, "error": exc.message},
            status_code=400,
        )
    return render_template(
        request,
        "public/help/plans.html",
        {"plans": plans, "enquiry": enq, "error": None},
    )
