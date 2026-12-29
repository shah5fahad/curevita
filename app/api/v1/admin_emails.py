"""JSON API endpoints for ADM23 Email Templates & Notification Settings (admin / super_admin)."""

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_role
from app.models.identity import User
from app.models.platform import EmailTemplate
from app.services.admin_emails_service import AdminEmailsService

router = APIRouter(prefix="/api/v1/admin/email-templates", tags=["admin-emails-api"])


class EmailTemplateRequest(BaseModel):
    code: str = Field(min_length=3, max_length=80)
    name: str = Field(min_length=2, max_length=150)
    subject: str = Field(min_length=1, max_length=255)
    body_text: str = ""
    body_html: str = ""
    variables: list[str] = Field(default_factory=list)
    is_active: bool = True


class EmailTestSendRequest(BaseModel):
    recipient_email: str = Field(min_length=3, max_length=255)


class NotificationSettingsRequest(BaseModel):
    notifications_email_enabled: bool = True
    notifications_admin_alert_email: str = Field(default="", max_length=255)
    notifications_contact_alerts: bool = True
    notifications_enquiry_alerts: bool = True
    notifications_payment_alerts: bool = True


def _serialize(row: EmailTemplate) -> dict[str, Any]:
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "subject": row.subject,
        "body_text": row.body_text,
        "body_html": row.body_html,
        "variables": row.variables_json or [],
        "is_active": row.is_active,
    }


def _svc(request: Request, db: Session) -> AdminEmailsService:
    transport = getattr(request.app.state, "email_transport", None)
    return AdminEmailsService(db, app_settings=request.app.state.settings, transport=transport)


@router.get("", summary="List email templates and notification settings (ADM23)")
def list_email_templates(
    request: Request,
    _actor: User = Depends(require_role("super_admin", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = _svc(request, db)
    return {
        "data": {
            "templates": [_serialize(r) for r in svc.list_templates()],
            "notification_settings": svc.get_notification_settings(),
        }
    }


@router.post("", summary="Create or update an email template (ADM23)")
def save_email_template(
    request: Request,
    payload: EmailTemplateRequest,
    actor: User = Depends(require_role("super_admin", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    row = _svc(request, db).save_template(
        actor,
        code=payload.code,
        name=payload.name,
        subject=payload.subject,
        body_text=payload.body_text,
        body_html=payload.body_html,
        variables=payload.variables,
        is_active=payload.is_active,
    )
    return {"data": _serialize(row)}


@router.patch("/settings", summary="Update notification settings (ADM23)")
def update_notification_settings(
    request: Request,
    payload: NotificationSettingsRequest,
    actor: User = Depends(require_role("super_admin", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    updated = _svc(request, db).save_notification_settings(
        actor,
        email_enabled=payload.notifications_email_enabled,
        admin_alert_email=payload.notifications_admin_alert_email,
        contact_alerts=payload.notifications_contact_alerts,
        enquiry_alerts=payload.notifications_enquiry_alerts,
        payment_alerts=payload.notifications_payment_alerts,
    )
    return {"data": updated}


@router.get("/{template_id}/preview", summary="Safe sandboxed preview of template (ADM23)")
def preview_email_template(
    template_id: int,
    request: Request,
    _actor: User = Depends(require_role("super_admin", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return {"data": _svc(request, db).preview_template(template_id)}


@router.post("/{template_id}/test-send", summary="Send a test email (ADM23)")
def test_send_email_template(
    template_id: int,
    request: Request,
    payload: EmailTestSendRequest,
    background_tasks: BackgroundTasks,
    actor: User = Depends(require_role("super_admin", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    res = _svc(request, db).send_test_email(
        actor,
        template_id,
        recipient_email=payload.recipient_email,
        background_tasks=background_tasks,
    )
    return {"data": res}
