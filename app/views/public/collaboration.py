"""Public HTML views for Collaboration and Institutional MoUs (P12, P84–P90)."""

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
from app.schemas.collaboration import CollaborationEnquiryCreate
from app.services.collaboration_service import (
    COLLABORATION_TYPE_OPTIONS,
    MOU_TIER_OPTIONS,
    MOU_TIERS,
    CollaborationService,
)

router = APIRouter(prefix="/collaboration", tags=["collaboration-pages"])


@router.get("", response_class=HTMLResponse)
def collaboration_overview(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    overview = CollaborationService(db, app_settings=cfg).get_overview()
    return render_template(
        request,
        "public/collaboration/index.html",
        {
            "breadcrumbs": [{"label": "Collaboration", "url": ""}],
            **overview,
        },
    )


@router.get("/mou", response_class=HTMLResponse)
def collaboration_mou_page(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    category = CollaborationService(db, app_settings=cfg).get_category("mou")
    return render_template(
        request,
        "public/collaboration/mou.html",
        {
            "breadcrumbs": [
                {"label": "Collaboration", "url": "/collaboration"},
                {"label": "Institutional MoU", "url": ""},
            ],
            "category": category,
            "tiers": MOU_TIERS,
        },
    )


@router.get("/enquiry", response_class=HTMLResponse)
def collaboration_enquiry_page(
    request: Request,
    type: str = "",
    tier: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    return render_template(
        request,
        "public/collaboration/enquiry.html",
        {
            "breadcrumbs": [
                {"label": "Collaboration", "url": "/collaboration"},
                {"label": "Partnership Enquiry", "url": ""},
            ],
            "type_options": COLLABORATION_TYPE_OPTIONS,
            "tier_options": MOU_TIER_OPTIONS,
            "form": {"collaboration_type": type or "academic", "tier": tier},
            "reference_no": None,
            "error": None,
        },
    )


@router.post("/enquiry", response_model=None)
async def collaboration_enquiry_submit(
    request: Request,
    collaboration_type: str = Form(default="academic"),
    institution_name: str = Form(default=""),
    contact_name: str = Form(default=""),
    designation: str = Form(default=""),
    email: str = Form(default=""),
    mobile: str = Form(default=""),
    city_state: str = Form(default=""),
    tier: str = Form(default=""),
    proposal_text: str = Form(default=""),
    website: str = Form(default=""),
    document: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    form_data = {
        "collaboration_type": collaboration_type,
        "institution_name": institution_name,
        "contact_name": contact_name,
        "designation": designation,
        "email": email,
        "mobile": mobile,
        "city_state": city_state,
        "tier": tier,
        "proposal_text": proposal_text,
    }
    try:
        payload = CollaborationEnquiryCreate(**form_data, website=website)
        uploads = [document] if (document is not None and document.filename) else None
        enquiry = await CollaborationService(db, app_settings=cfg).create_enquiry(
            payload,
            user_id=user.id if user is not None else None,
            uploads=uploads,
        )
    except ValidationError as exc:
        msg = exc.errors()[0].get("msg", "Invalid collaboration enquiry details.")
        return render_template(
            request,
            "public/collaboration/enquiry.html",
            {
                "breadcrumbs": [
                    {"label": "Collaboration", "url": "/collaboration"},
                    {"label": "Partnership Enquiry", "url": ""},
                ],
                "type_options": COLLABORATION_TYPE_OPTIONS,
                "tier_options": MOU_TIER_OPTIONS,
                "form": form_data,
                "reference_no": None,
                "error": msg,
            },
            status_code=422,
        )
    except AppError as exc:
        return render_template(
            request,
            "public/collaboration/enquiry.html",
            {
                "breadcrumbs": [
                    {"label": "Collaboration", "url": "/collaboration"},
                    {"label": "Partnership Enquiry", "url": ""},
                ],
                "type_options": COLLABORATION_TYPE_OPTIONS,
                "tier_options": MOU_TIER_OPTIONS,
                "form": form_data,
                "reference_no": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )

    return render_template(
        request,
        "public/collaboration/enquiry.html",
        {
            "breadcrumbs": [
                {"label": "Collaboration", "url": "/collaboration"},
                {"label": "Partnership Enquiry", "url": ""},
            ],
            "type_options": COLLABORATION_TYPE_OPTIONS,
            "tier_options": MOU_TIER_OPTIONS,
            "form": {"collaboration_type": "academic"},
            "reference_no": enquiry.reference_no if enquiry is not None else None,
            "message": "Your partnership enquiry has been submitted successfully.",
            "error": None,
        },
    )


@router.get("/track", response_class=HTMLResponse)
def collaboration_track_page(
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
            result = CollaborationService(db, app_settings=cfg).track_enquiry(ref, email)
            if result is None:
                error = "No partnership enquiry matched that reference number and email."
    return render_template(
        request,
        "public/collaboration/track.html",
        {
            "breadcrumbs": [
                {"label": "Collaboration", "url": "/collaboration"},
                {"label": "Track Enquiry", "url": ""},
            ],
            "ref": ref,
            "email": email,
            "result": result,
            "error": error,
        },
    )


@router.get("/{category_key}", response_class=HTMLResponse)
def collaboration_category_page(
    category_key: str,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    category = CollaborationService(db, app_settings=cfg).get_category(category_key)
    if category is None:
        raise NotFoundError("Collaboration category not found.")
    return render_template(
        request,
        "public/collaboration/detail.html",
        {
            "breadcrumbs": [
                {"label": "Collaboration", "url": "/collaboration"},
                {"label": category["title"], "url": ""},
            ],
            "category": category,
        },
    )
