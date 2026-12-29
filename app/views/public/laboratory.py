"""Public HTML views for R&D and Laboratory Solutions (P03, P18–P24)."""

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
from app.schemas.laboratory import LabEnquiryCreate
from app.services.laboratory_service import LaboratoryService

router = APIRouter(prefix="/laboratory", tags=["laboratory-pages"])


@router.get("", response_class=HTMLResponse)
def laboratory_index(
    request: Request,
    category: str = "",
    q: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = LaboratoryService(db, app_settings=cfg)
    return render_template(
        request,
        "public/laboratory/index.html",
        {
            "breadcrumbs": [{"label": "R&D & Laboratory Solutions", "url": ""}],
            "services": svc.list_services(category=category or None, q=q or None),
            "categories": svc.get_categories(),
            "selected_category": category,
            "q": q,
        },
    )


@router.get("/enquiry", response_class=HTMLResponse)
def laboratory_enquiry_page(
    request: Request,
    service: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = LaboratoryService(db, app_settings=cfg)
    services = svc.list_services()
    selected_id = ""
    if service:
        matched = next((s for s in services if s["slug"] == service), None)
        if matched:
            selected_id = str(matched["id"])
    return render_template(
        request,
        "public/laboratory/enquiry.html",
        {
            "breadcrumbs": [
                {"label": "R&D & Laboratory Solutions", "url": "/laboratory"},
                {"label": "Enquiry & Quotation", "url": ""},
            ],
            "service_options": [{"value": str(s["id"]), "label": s["title"]} for s in services],
            "form": {"service_id": selected_id, "request_type": "enquiry"},
            "reference_no": None,
            "error": None,
        },
    )


@router.post("/enquiry", response_model=None)
async def laboratory_enquiry_submit(
    request: Request,
    service_id: str = Form(default=""),
    full_name: str = Form(default=""),
    organization: str = Form(default=""),
    email: str = Form(default=""),
    mobile: str = Form(default=""),
    request_type: str = Form(default="enquiry"),
    sample_type: str = Form(default=""),
    sample_count: str = Form(default=""),
    description: str = Form(default=""),
    website: str = Form(default=""),
    document: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    svc = LaboratoryService(db, app_settings=cfg)
    service_options = [{"value": str(s["id"]), "label": s["title"]} for s in svc.list_services()]
    form_data = {
        "service_id": service_id,
        "full_name": full_name,
        "organization": organization,
        "email": email,
        "mobile": mobile,
        "request_type": request_type,
        "sample_type": sample_type,
        "sample_count": sample_count,
        "description": description,
    }
    try:
        payload = LabEnquiryCreate(
            service_id=int(service_id) if service_id.strip() else None,
            full_name=full_name,
            organization=organization,
            email=email,
            mobile=mobile,
            request_type=request_type,
            sample_type=sample_type,
            sample_count=int(sample_count) if sample_count.strip() else None,
            description=description,
            website=website,
        )
        uploads = [document] if document is not None and document.filename else None
        enquiry = await svc.create_enquiry(
            payload,
            user_id=user.id if user is not None else None,
            uploads=uploads,
        )
    except (ValidationError, ValueError) as exc:
        msg = (
            exc.errors()[0].get("msg", "Invalid enquiry input.")
            if isinstance(exc, ValidationError)
            else "Enter valid numeric values for service and sample count."
        )
        return render_template(
            request,
            "public/laboratory/enquiry.html",
            {
                "breadcrumbs": [
                    {"label": "R&D & Laboratory Solutions", "url": "/laboratory"},
                    {"label": "Enquiry & Quotation", "url": ""},
                ],
                "service_options": service_options,
                "form": form_data,
                "reference_no": None,
                "error": msg,
            },
            status_code=422,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/laboratory/enquiry.html",
            {
                "breadcrumbs": [
                    {"label": "R&D & Laboratory Solutions", "url": "/laboratory"},
                    {"label": "Enquiry & Quotation", "url": ""},
                ],
                "service_options": service_options,
                "form": form_data,
                "reference_no": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )

    return render_template(
        request,
        "public/laboratory/enquiry.html",
        {
            "breadcrumbs": [
                {"label": "R&D & Laboratory Solutions", "url": "/laboratory"},
                {"label": "Enquiry & Quotation", "url": ""},
            ],
            "service_options": service_options,
            "form": {"request_type": "enquiry"},
            "reference_no": enquiry.reference_no if enquiry is not None else None,
            "message": "Your laboratory enquiry has been submitted successfully.",
            "error": None,
        },
    )


@router.get("/track", response_class=HTMLResponse)
def laboratory_track_page(
    request: Request,
    ref: str = "",
    email: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    result = None
    error = None
    if ref or email:
        if not ref.strip() or not email.strip():
            error = "Enter both your reference number and email address."
        else:
            result = LaboratoryService(db, app_settings=cfg).track_enquiry(ref, email)
            if result is None:
                error = "No laboratory enquiry matched that reference number and email."
    return render_template(
        request,
        "public/laboratory/track.html",
        {
            "breadcrumbs": [
                {"label": "R&D & Laboratory Solutions", "url": "/laboratory"},
                {"label": "Track Enquiry", "url": ""},
            ],
            "ref": ref,
            "email": email,
            "result": result,
            "error": error,
        },
    )


@router.get("/{slug}", response_class=HTMLResponse)
def laboratory_detail_page(
    slug: str,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = LaboratoryService(db, app_settings=cfg)
    item = svc.get_service_detail(slug)
    if item is None:
        raise NotFoundError("Laboratory service not found.")
    return render_template(
        request,
        "public/laboratory/detail.html",
        {
            "breadcrumbs": [
                {"label": "R&D & Laboratory Solutions", "url": "/laboratory"},
                {"label": item["title"], "url": ""},
            ],
            "service": item,
        },
    )
