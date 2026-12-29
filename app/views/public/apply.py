"""Public HTML views for the centralized Apply Now hub & dynamic forms (P09)."""

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import (
    get_app_settings,
    get_optional_user,
    require_login_redirect,
)
from app.core.exceptions import AppError, NotFoundError
from app.core.templates import render_template
from app.models.identity import User
from app.services.application_service import ApplicationService
from app.services.file_service import FileService
from app.services.payment_service import PaymentService

router = APIRouter(prefix="/apply", tags=["apply-hub"])


def _group_fields_by_section(fields: list[dict[str, object]]) -> list[dict[str, object]]:
    sections: list[dict[str, object]] = []
    index: dict[str, dict[str, object]] = {}
    for f in fields:
        sec_key = str(f.get("section_key") or "general")
        sec_title = str(f.get("section_title") or sec_key.replace("_", " ").title())
        if sec_key not in index:
            sec = {"key": sec_key, "title": sec_title, "fields": []}
            index[sec_key] = sec
            sections.append(sec)
        index[sec_key]["fields"].append(f)  # type: ignore[union-attr]
    return sections


@router.get("", response_class=HTMLResponse)
def apply_hub(
    request: Request,
    module: str = "",
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> HTMLResponse:
    svc = ApplicationService(db)
    all_forms = [svc.serialize_form(f) for f in svc.list_forms(active_only=True)]
    modules = sorted({str(f["module"]) for f in all_forms})
    active_mod = module.strip().lower()
    forms = [f for f in all_forms if f["module"] == active_mod] if active_mod else all_forms
    journal_submit_url = f"{cfg.journals_site_url.rstrip('/')}/login"
    return render_template(
        request,
        "public/apply/index.html",
        {
            "breadcrumbs": [{"label": "Apply Now", "url": ""}],
            "forms": forms,
            "modules": modules,
            "selected_module": active_mod,
            "journal_submit_url": journal_submit_url,
        },
    )


@router.get("/{form_key}", response_model=None)
def dynamic_form_page(
    form_key: str,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    svc = ApplicationService(db)
    form_obj = svc.get_form_by_key(form_key, active_only=True)
    if form_obj is None:
        raise NotFoundError("Application form not found.")
    if form_obj.requires_login and user is None:
        return require_login_redirect(request, login_path="/auth/login")

    serialized = svc.serialize_form(form_obj)
    defaults: dict[str, str] = {}
    if user is not None:
        defaults = {
            "full_name": user.full_name,
            "email": user.email,
            "participant_name": user.full_name,
            "nominee_name": user.full_name,
            "nominee_email": user.email,
            "organization": user.organization,
            "contact_name": user.full_name,
        }
    return render_template(
        request,
        "public/apply/form.html",
        {
            "breadcrumbs": [
                {"label": "Apply Now", "url": "/apply"},
                {"label": serialized["title"], "url": ""},
            ],
            "form_def": serialized,
            "sections": _group_fields_by_section(serialized["fields"]),
            "answers": defaults,
            "reference_no": None,
            "error": None,
        },
    )


@router.post("/{form_key}", response_model=None)
async def dynamic_form_submit(
    form_key: str,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    svc = ApplicationService(db)
    form_obj = svc.get_form_by_key(form_key, active_only=True)
    if form_obj is None:
        raise NotFoundError("Application form not found.")
    if form_obj.requires_login and user is None:
        return require_login_redirect(request, login_path="/auth/login")

    serialized = svc.serialize_form(form_obj)
    sections = _group_fields_by_section(serialized["fields"])
    submitted = await request.form()

    # Honeypot bot trap
    if str(submitted.get("website") or "").strip():
        return render_template(
            request,
            "public/apply/form.html",
            {
                "breadcrumbs": [
                    {"label": "Apply Now", "url": "/apply"},
                    {"label": serialized["title"], "url": ""},
                ],
                "form_def": serialized,
                "sections": sections,
                "answers": {},
                "reference_no": "RECEIVED",
                "message": "Your application has been submitted.",
                "error": None,
            },
        )

    answers: dict[str, object] = {}
    uploaded_docs: list[tuple[str, int]] = []
    file_svc = FileService(db, app_settings=cfg)

    try:
        for field in form_obj.fields:
            raw_val = submitted.get(field.field_key)
            if field.field_type == "file":
                if isinstance(raw_val, UploadFile) and raw_val.filename:
                    rec = await file_svc.save_upload(
                        raw_val,
                        purpose="application",
                        uploaded_by=user.id if user is not None else None,
                        is_public=False,
                    )
                    uploaded_docs.append((field.field_key, rec.id))
            elif field.field_type == "checkbox":
                answers[field.field_key] = raw_val is not None and str(raw_val).lower() in (
                    "1",
                    "true",
                    "on",
                    "yes",
                )
            else:
                answers[field.field_key] = "" if raw_val is None else str(raw_val)

        referral_code = str(submitted.get("referral_code") or "").strip()
        app_row = svc.create_application(
            form_key=form_obj.form_key,
            user_id=user.id if user is not None else None,
            answers=answers,
            entity_type="dynamic_form",
            entity_id=form_obj.id,
            document_file_ids=uploaded_docs,
            referral_code=referral_code,
            status="submitted",
            validate_fields=True,
            note=f"Submitted via /apply/{form_obj.form_key}.",
            commit=False,
        )
        assert app_row is not None

        if form_obj.fee_amount is not None and form_obj.fee_amount > 0:
            PaymentService(db).create_record(
                user_id=user.id if user is not None else None,
                payable_type="application",
                payable_id=app_row.id,
                amount=form_obj.fee_amount,
                currency=form_obj.fee_currency,
                status="pending",
                payment_method_note="Offline bank/UPI (pending verification)",
                referral_code=referral_code,
                commit=False,
            )
        db.commit()
        db.refresh(app_row)
    except AppError as exc:
        return render_template(
            request,
            "public/apply/form.html",
            {
                "breadcrumbs": [
                    {"label": "Apply Now", "url": "/apply"},
                    {"label": serialized["title"], "url": ""},
                ],
                "form_def": serialized,
                "sections": sections,
                "answers": answers,
                "reference_no": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )

    return render_template(
        request,
        "public/apply/form.html",
        {
            "breadcrumbs": [
                {"label": "Apply Now", "url": "/apply"},
                {"label": serialized["title"], "url": ""},
            ],
            "form_def": serialized,
            "sections": sections,
            "answers": {},
            "reference_no": app_row.reference_no,
            "message": "Your application has been submitted successfully.",
            "error": None,
        },
    )
