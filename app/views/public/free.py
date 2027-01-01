"""Public HTML view for Free Facilities & Digital Health Risk Assessment Suite (P17, P107)."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.core.templates import render_template

router = APIRouter(prefix="/free", tags=["free-pages"])


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def free_facilities_page(request: Request) -> HTMLResponse:
    return render_template(
        request,
        "public/free/index.html",
        {
            "breadcrumbs": [{"label": "Free Facilities", "url": ""}],
        },
    )
