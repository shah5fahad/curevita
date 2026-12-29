"""Public HTML view for Contact Us (/contact)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings
from app.core.templates import render_template
from app.schemas.cms import ContactMessageCreate
from app.services.cms_service import CMSService

router = APIRouter(tags=["public-pages"])


@router.get("/contact", response_class=HTMLResponse)
def contact_page(request: Request) -> HTMLResponse:
    return render_template(
        request,
        "public/contact.html",
        {
            "breadcrumbs": [{"label": "Contact Us", "url": ""}],
            "form": {},
            "error": None,
            "message": None,
        },
    )


@router.post("/contact", response_model=None)
def contact_submit(
    request: Request,
    full_name: str = Form(default=""),
    email: str = Form(default=""),
    phone: str = Form(default=""),
    subject: str = Form(default=""),
    message: str = Form(default=""),
    website: str = Form(default=""),  # honeypot field
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    form_data = {
        "full_name": full_name,
        "email": email,
        "phone": phone,
        "subject": subject,
        "message": message,
    }
    try:
        payload = ContactMessageCreate(**form_data, website=website)
    except ValidationError as exc:
        err = exc.errors()[0].get("msg", "Please check the highlighted fields.")
        return render_template(
            request,
            "public/contact.html",
            {
                "breadcrumbs": [{"label": "Contact Us", "url": ""}],
                "form": form_data,
                "error": err,
                "message": None,
            },
            status_code=422,
        )

    CMSService(db, app_settings=cfg).create_contact_message(payload)
    return render_template(
        request,
        "public/contact.html",
        {
            "breadcrumbs": [{"label": "Contact Us", "url": ""}],
            "form": {},
            "error": None,
            "message": "Thank you for contacting Curevita Research. Our team will respond shortly.",
        },
    )
