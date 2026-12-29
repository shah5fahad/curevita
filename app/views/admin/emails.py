"""Admin HTML views for ADM23 Email Templates & Notification Settings (admin / super_admin)."""

from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_emails_service import AdminEmailsService

router = APIRouter(prefix="/admin/emails", tags=["admin-emails"])


def _check_admin(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or user.has_role("admin"):
        return None
    raise ForbiddenError("Email template management requires admin access.")


def _flash_redirect(
    url: str = "/admin/emails", *, msg: str = "", err: str = ""
) -> RedirectResponse:
    sep = "&" if "?" in url else "?"
    if err:
        return RedirectResponse(url=f"{url}{sep}err={quote(err)}", status_code=303)
    if msg:
        return RedirectResponse(url=f"{url}{sep}msg={quote(msg)}", status_code=303)
    return RedirectResponse(url=url, status_code=303)


def _svc(request: Request, db: Session) -> AdminEmailsService:
    transport = getattr(request.app.state, "email_transport", None)
    return AdminEmailsService(db, app_settings=request.app.state.settings, transport=transport)


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_emails_index(
    request: Request,
    edit: int | None = None,
    preview: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin(request, user)
    if guard is not None:
        return guard
    svc = _svc(request, db)
    editing = svc.get_template(edit) if edit else None
    preview_data = svc.preview_template(preview) if preview else None
    return render_template(
        request,
        "admin/emails.html",
        {
            "templates_list": svc.list_templates(),
            "editing": editing,
            "preview_data": preview_data,
            "notif_settings": svc.get_notification_settings(),
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("", response_model=None)
def admin_emails_save(
    request: Request,
    template_id: str = Form(default=""),
    code: str = Form(default=""),
    name: str = Form(default=""),
    subject: str = Form(default=""),
    body_text: str = Form(default=""),
    body_html: str = Form(default=""),
    variables: str = Form(default=""),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(template_id) if template_id.strip().isdigit() else None
        row = _svc(request, db).save_template(
            user,
            template_id=parsed_id,
            code=code,
            name=name,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            variables=variables,
            is_active=is_active.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return _flash_redirect("/admin/emails", err=exc.message)
    return _flash_redirect(f"/admin/emails?edit={row.id}", msg=f"Saved template '{row.code}'.")


@router.post("/{template_id}/toggle", response_model=None)
def admin_emails_toggle(
    template_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin(request, user)
    if guard is not None:
        return guard
    assert user is not None
    row = _svc(request, db).toggle_template(user, template_id)
    state = "active" if row.is_active else "disabled"
    return _flash_redirect("/admin/emails", msg=f"Template '{row.code}' marked {state}.")


@router.post("/{template_id}/test-send", response_model=None)
def admin_emails_test_send(
    template_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    recipient_email: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        res = _svc(request, db).send_test_email(
            user,
            template_id,
            recipient_email=recipient_email or user.email,
            background_tasks=background_tasks,
        )
    except AppError as exc:
        return _flash_redirect(f"/admin/emails?preview={template_id}", err=exc.message)
    return _flash_redirect(
        f"/admin/emails?preview={template_id}",
        msg=f"Test email queued for {res['recipient']}.",
    )


@router.post("/settings", response_model=None)
def admin_notification_settings_save(
    request: Request,
    notifications_email_enabled: str = Form(default=""),
    notifications_admin_alert_email: str = Form(default=""),
    notifications_contact_alerts: str = Form(default=""),
    notifications_enquiry_alerts: str = Form(default=""),
    notifications_payment_alerts: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        _svc(request, db).save_notification_settings(
            user,
            email_enabled=notifications_email_enabled.lower() in ("1", "true", "on", "yes"),
            admin_alert_email=notifications_admin_alert_email,
            contact_alerts=notifications_contact_alerts.lower() in ("1", "true", "on", "yes"),
            enquiry_alerts=notifications_enquiry_alerts.lower() in ("1", "true", "on", "yes"),
            payment_alerts=notifications_payment_alerts.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return _flash_redirect("/admin/emails#notification-settings", err=exc.message)
    return _flash_redirect(
        "/admin/emails#notification-settings", msg="Notification settings saved."
    )
