"""Public HTML views for Programs (P04, P25–P30) and Certificate Verification (P31)."""

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings, get_optional_user
from app.core.exceptions import AppError, NotFoundError
from app.core.templates import render_template
from app.models.identity import User
from app.schemas.education import ProgramApplicationCreate
from app.services.education_service import EducationService

router = APIRouter(tags=["education-pages"])


def _render_program_list(
    request: Request,
    db: Session,
    cfg: Settings,
    *,
    program_type: str = "",
    heading: str = "Internships & Certifications",
    subtitle: str = (
        "Hands-on internships, skill training, certification courses, "
        "Faculty Development Programs, and academic assessments."
    ),
    q: str = "",
) -> HTMLResponse:
    svc = EducationService(db, app_settings=cfg)
    programs = svc.list_programs(program_type=program_type or None, q=q or None)
    return render_template(
        request,
        "public/programs/index.html",
        {
            "breadcrumbs": [{"label": heading, "url": ""}],
            "heading": heading,
            "subtitle": subtitle,
            "programs": programs,
            "program_types": svc.get_program_types(),
            "selected_type": program_type,
            "q": q,
        },
    )


@router.get("/programs", response_class=HTMLResponse)
def programs_index(
    request: Request,
    type: str = "",
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    return _render_program_list(request, db, cfg, program_type=type, q=q)


@router.get("/programs/internships", response_class=HTMLResponse)
def internships_list(
    request: Request,
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    return _render_program_list(
        request, db, cfg, program_type="internship", heading="Internship Programs", q=q
    )


@router.get("/programs/training", response_class=HTMLResponse)
def training_list(
    request: Request,
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    return _render_program_list(
        request, db, cfg, program_type="training", heading="Training Programs", q=q
    )


@router.get("/programs/certifications", response_class=HTMLResponse)
def certifications_list(
    request: Request,
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    return _render_program_list(
        request, db, cfg, program_type="certification", heading="Certification Courses", q=q
    )


@router.get("/programs/fdp", response_class=HTMLResponse)
def fdp_list(
    request: Request,
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    return _render_program_list(
        request, db, cfg, program_type="fdp", heading="Faculty Development Programs", q=q
    )


@router.get("/programs/assessments", response_class=HTMLResponse)
def assessments_list(
    request: Request,
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    return _render_program_list(
        request, db, cfg, program_type="assessment", heading="Academic Assessments", q=q
    )


@router.get("/programs/{slug}", response_class=HTMLResponse)
def program_detail_page(
    slug: str,
    request: Request,
    qualification: str = "",
    discipline: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = EducationService(db, app_settings=cfg)
    program_obj = svc.repo.get_program_by_slug(slug)
    if program_obj is None:
        raise NotFoundError("Program not found.")
    elig_result = (
        svc.check_eligibility(program_obj, qualification, discipline) if qualification else None
    )
    return render_template(
        request,
        "public/programs/detail.html",
        {
            "breadcrumbs": [
                {"label": "Internships & Certifications", "url": "/programs"},
                {"label": program_obj.title, "url": ""},
            ],
            "program": svc.serialize_program(program_obj, include_details=True),
            "qualifications": svc.get_qualification_options(),
            "checked_qualification": qualification,
            "checked_discipline": discipline,
            "eligibility": elig_result,
        },
    )


@router.get("/programs/{slug}/apply", response_class=HTMLResponse)
def program_apply_page(
    slug: str,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = EducationService(db, app_settings=cfg)
    program = svc.get_program_detail(slug)
    if program is None:
        raise NotFoundError("Program not found.")
    batch_options = [
        {"value": str(b["id"]), "label": f"{b['title']} ({b['code']})"} for b in program["batches"]
    ]
    return render_template(
        request,
        "public/programs/apply.html",
        {
            "breadcrumbs": [
                {"label": "Internships & Certifications", "url": "/programs"},
                {"label": program["title"], "url": f"/programs/{program['slug']}"},
                {"label": "Apply", "url": ""},
            ],
            "program": program,
            "batch_options": batch_options,
            "qualifications": svc.get_qualification_options(),
            "form": {},
            "reference_no": None,
            "is_eligible": None,
            "error": None,
        },
    )


@router.post("/programs/{slug}/apply", response_model=None)
async def program_apply_submit(
    slug: str,
    request: Request,
    batch_id: str = Form(default=""),
    full_name: str = Form(default=""),
    email: str = Form(default=""),
    mobile: str = Form(default=""),
    organization: str = Form(default=""),
    qualification: str = Form(default=""),
    discipline: str = Form(default=""),
    statement: str = Form(default=""),
    website: str = Form(default=""),
    cv_file: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    svc = EducationService(db, app_settings=cfg)
    program = svc.get_program_detail(slug)
    if program is None:
        raise NotFoundError("Program not found.")
    batch_options = [
        {"value": str(b["id"]), "label": f"{b['title']} ({b['code']})"} for b in program["batches"]
    ]
    form_data = {
        "batch_id": batch_id,
        "full_name": full_name,
        "email": email,
        "mobile": mobile,
        "organization": organization,
        "qualification": qualification,
        "discipline": discipline,
        "statement": statement,
    }
    try:
        payload = ProgramApplicationCreate(
            program_id=program["id"],
            batch_id=int(batch_id) if batch_id.strip() else None,
            full_name=full_name,
            email=email,
            mobile=mobile,
            organization=organization,
            qualification=qualification,
            discipline=discipline,
            statement=statement,
            website=website,
        )
        app_obj = await svc.submit_application(
            payload,
            user_id=user.id if user is not None else None,
            cv_upload=cv_file if (cv_file is not None and cv_file.filename) else None,
        )
    except (ValidationError, ValueError) as exc:
        msg = (
            exc.errors()[0].get("msg", "Invalid application details.")
            if isinstance(exc, ValidationError)
            else "Select a valid batch."
        )
        return render_template(
            request,
            "public/programs/apply.html",
            {
                "breadcrumbs": [
                    {"label": "Internships & Certifications", "url": "/programs"},
                    {"label": program["title"], "url": f"/programs/{program['slug']}"},
                    {"label": "Apply", "url": ""},
                ],
                "program": program,
                "batch_options": batch_options,
                "qualifications": svc.get_qualification_options(),
                "form": form_data,
                "reference_no": None,
                "is_eligible": None,
                "error": msg,
            },
            status_code=422,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/programs/apply.html",
            {
                "breadcrumbs": [
                    {"label": "Internships & Certifications", "url": "/programs"},
                    {"label": program["title"], "url": f"/programs/{program['slug']}"},
                    {"label": "Apply", "url": ""},
                ],
                "program": program,
                "batch_options": batch_options,
                "qualifications": svc.get_qualification_options(),
                "form": form_data,
                "reference_no": None,
                "is_eligible": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )

    return render_template(
        request,
        "public/programs/apply.html",
        {
            "breadcrumbs": [
                {"label": "Internships & Certifications", "url": "/programs"},
                {"label": program["title"], "url": f"/programs/{program['slug']}"},
                {"label": "Apply", "url": ""},
            ],
            "program": program,
            "batch_options": batch_options,
            "qualifications": svc.get_qualification_options(),
            "form": {},
            "reference_no": app_obj.reference_no if app_obj is not None else None,
            "is_eligible": app_obj.is_eligible if app_obj is not None else None,
            "message": "Your application has been submitted successfully.",
            "error": None,
        },
    )


@router.get("/certificates/verify", response_class=HTMLResponse)
def certificate_verify_page(
    request: Request,
    certificate_no: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    result = None
    error = None
    if certificate_no.strip():
        result = EducationService(db, app_settings=cfg).verify_certificate(certificate_no)
        if result is None:
            error = f"No certificate found matching '{certificate_no.strip()}'."
    return render_template(
        request,
        "public/certificates/verify.html",
        {
            "breadcrumbs": [{"label": "Certificate Verification", "url": ""}],
            "certificate_no": certificate_no,
            "result": result,
            "error": error,
        },
    )


@router.get("/certificates/verify/{certificate_no}", response_class=HTMLResponse)
def certificate_verify_direct(
    certificate_no: str,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    result = EducationService(db, app_settings=cfg).verify_certificate(certificate_no)
    return render_template(
        request,
        "public/certificates/verify.html",
        {
            "breadcrumbs": [{"label": "Certificate Verification", "url": ""}],
            "certificate_no": certificate_no,
            "result": result,
            "error": None
            if result is not None
            else f"No certificate found matching '{certificate_no}'.",
        },
        status_code=200 if result is not None else 404,
    )
