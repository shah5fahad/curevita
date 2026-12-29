"""Service for ADM23 Email Templates & Notification Settings (admin / super_admin)."""

import json
import re
from typing import Any

from fastapi import BackgroundTasks
from jinja2 import TemplateSyntaxError
from jinja2.sandbox import SandboxedEnvironment
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.sanitize import sanitize_html
from app.models.identity import User
from app.models.platform import EmailTemplate
from app.models.settings import SiteSetting
from app.services.audit_service import AuditService
from app.services.notification_service import (
    BUILTIN_TEMPLATES,
    EmailTransport,
    NotificationService,
    strip_header_newlines,
)

_EMAIL_ADAPTER = TypeAdapter(EmailStr)
_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{2,79}$")
_PLACEHOLDER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")
_sandbox_env = SandboxedEnvironment(autoescape=True)

NOTIFICATION_SETTINGS_DEFAULTS: tuple[dict[str, str], ...] = (
    {
        "key": "notifications_email_enabled",
        "value": "true",
        "value_type": "bool",
        "description": "Master toggle for outbound transactional emails",
    },
    {
        "key": "notifications_admin_alert_email",
        "value": "",
        "value_type": "string",
        "description": "Optional staff inbox for new enquiry / contact alerts",
    },
    {
        "key": "notifications_contact_alerts",
        "value": "true",
        "value_type": "bool",
        "description": "Send staff alerts on new Contact Us submissions",
    },
    {
        "key": "notifications_enquiry_alerts",
        "value": "true",
        "value_type": "bool",
        "description": "Send staff alerts on new lab/publishing/collaboration enquiries",
    },
    {
        "key": "notifications_payment_alerts",
        "value": "true",
        "value_type": "bool",
        "description": "Notify users when admins verify or waive manual payment records",
    },
)

DEFAULT_SAMPLE_CONTEXT: dict[str, str] = {
    "full_name": "Dr. Asha Mehta",
    "otp_code": "482913",
    "expires_minutes": "10",
    "reset_url": "https://curevita.org/auth/reset-password?token=SAMPLE",
    "reference_no": "CRN-APP-2026-00042",
    "status": "paid",
    "reference_note": "NEFT #SAMPLE12345",
}


class AdminEmailsService:
    """Manages sandboxed email templates, safe preview, test sends, and notification toggles."""

    def __init__(
        self,
        db: Session,
        app_settings: Settings | None = None,
        transport: EmailTransport | None = None,
    ) -> None:
        self.db = db
        self.settings = app_settings or settings
        self.transport = transport
        self.audit = AuditService(db)

    def _validate_template_source(self, source: str, field_name: str) -> None:
        try:
            _sandbox_env.parse(source or "")
        except TemplateSyntaxError as exc:
            raise BadRequestError(f"Invalid Jinja2 syntax in {field_name}: {exc.message}") from exc

    def _parse_variables(self, raw: str | list[str]) -> list[str]:
        if isinstance(raw, list):
            items = [str(v).strip() for v in raw]
        else:
            items = [part.strip() for part in (raw or "").split(",")]
        cleaned: list[str] = []
        for item in items:
            if not item:
                continue
            if not _PLACEHOLDER_RE.match(item):
                raise BadRequestError(f"Invalid placeholder name: '{item}'.")
            if item not in cleaned:
                cleaned.append(item)
        return cleaned

    def list_templates(self) -> list[EmailTemplate]:
        return list(self.db.scalars(select(EmailTemplate).order_by(EmailTemplate.code.asc())).all())

    def get_template(self, template_id: int) -> EmailTemplate:
        row = self.db.scalar(select(EmailTemplate).where(EmailTemplate.id == template_id))
        if row is None:
            raise NotFoundError("Email template not found.")
        return row

    def save_template(
        self,
        actor: User,
        *,
        template_id: int | None = None,
        code: str,
        name: str,
        subject: str,
        body_text: str = "",
        body_html: str = "",
        variables: str | list[str] = "",
        is_active: bool = True,
    ) -> EmailTemplate:
        clean_code = (code or "").strip().lower()
        if not _CODE_RE.match(clean_code):
            raise BadRequestError(
                "Template code must be lowercase letters, digits, or underscores (3–80 chars)."
            )
        clean_name = (name or "").strip()
        if len(clean_name) < 2:
            raise BadRequestError("Template name must be at least 2 characters.")

        safe_subject = strip_header_newlines(subject or "")
        if not safe_subject:
            raise BadRequestError("Email subject is required.")

        self._validate_template_source(safe_subject, "subject")
        self._validate_template_source(body_text or "", "body_text")
        sanitized_html = sanitize_html(body_html or "")
        self._validate_template_source(sanitized_html, "body_html")
        parsed_vars = self._parse_variables(variables)

        if template_id is None:
            existing = self.db.scalar(select(EmailTemplate).where(EmailTemplate.code == clean_code))
            if existing is not None:
                row = existing
                row.name = clean_name[:150]
                row.subject = safe_subject[:255]
                row.body_text = body_text or ""
                row.body_html = sanitized_html
                row.variables_json = parsed_vars
                row.is_active = is_active
                row.updated_by = actor.id
                action = "admin.email_template.update"
            else:
                row = EmailTemplate(
                    code=clean_code,
                    name=clean_name[:150],
                    subject=safe_subject[:255],
                    body_text=body_text or "",
                    body_html=sanitized_html,
                    variables_json=parsed_vars,
                    is_active=is_active,
                    updated_by=actor.id,
                )
                self.db.add(row)
                self.db.flush()
                action = "admin.email_template.create"
        else:
            row = self.get_template(template_id)
            row.name = clean_name[:150]
            row.subject = safe_subject[:255]
            row.body_text = body_text or ""
            row.body_html = sanitized_html
            row.variables_json = parsed_vars
            row.is_active = is_active
            row.updated_by = actor.id
            action = "admin.email_template.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="email_template",
            entity_id=row.id,
            change_summary={"code": row.code, "is_active": row.is_active},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def toggle_template(self, actor: User, template_id: int) -> EmailTemplate:
        row = self.get_template(template_id)
        row.is_active = not row.is_active
        row.updated_by = actor.id
        self.audit.record(
            action="admin.email_template.toggle",
            actor=actor,
            entity_type="email_template",
            entity_id=row.id,
            change_summary={"code": row.code, "is_active": row.is_active},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def preview_template(
        self,
        template_id: int,
        sample_context: dict[str, Any] | str | None = None,
    ) -> dict[str, str]:
        row = self.get_template(template_id)
        ctx = {"app_name": self.settings.app_name, **DEFAULT_SAMPLE_CONTEXT}
        if isinstance(sample_context, dict):
            ctx.update(sample_context)
        elif isinstance(sample_context, str) and sample_context.strip():
            try:
                loaded = json.loads(sample_context)
            except json.JSONDecodeError as exc:
                raise BadRequestError("Sample context must be valid JSON.") from exc
            if not isinstance(loaded, dict):
                raise BadRequestError("Sample context JSON must be an object.")
            ctx.update(loaded)

        subject = strip_header_newlines(_sandbox_env.from_string(row.subject).render(**ctx))
        body_text = _sandbox_env.from_string(row.body_text or "").render(**ctx)
        body_html = _sandbox_env.from_string(row.body_html or "").render(**ctx)
        return {
            "code": row.code,
            "subject": subject,
            "body_text": body_text,
            "body_html": sanitize_html(body_html),
        }

    def send_test_email(
        self,
        actor: User,
        template_id: int,
        *,
        recipient_email: str,
        background_tasks: BackgroundTasks | None = None,
    ) -> dict[str, str]:
        clean_email = strip_header_newlines(recipient_email or "")
        if "\r" in (recipient_email or "") or "\n" in (recipient_email or ""):
            raise BadRequestError("Recipient email cannot contain newline characters.")
        try:
            validated_email = str(_EMAIL_ADAPTER.validate_python(clean_email))
        except ValidationError as exc:
            raise BadRequestError("Please enter a valid recipient email address.") from exc

        row = self.get_template(template_id)
        preview = self.preview_template(template_id)
        subject = f"[TEST] {strip_header_newlines(preview['subject'])}"
        notifier = NotificationService(
            self.db, app_settings=self.settings, transport=self.transport
        )
        if row.is_active and row.code in BUILTIN_TEMPLATES:
            if background_tasks is not None:
                notifier.queue_email(
                    background_tasks,
                    validated_email,
                    row.code,
                    DEFAULT_SAMPLE_CONTEXT,
                )
            else:
                notifier.send_email(validated_email, row.code, DEFAULT_SAMPLE_CONTEXT)
        else:
            from app.services.notification_service import send_via_smtp

            if self.transport is not None:
                if background_tasks is not None:
                    background_tasks.add_task(
                        self.transport,
                        validated_email,
                        subject,
                        preview["body_text"],
                        preview["body_html"],
                    )
                else:
                    self.transport(
                        validated_email, subject, preview["body_text"], preview["body_html"]
                    )
            elif background_tasks is not None:
                background_tasks.add_task(
                    send_via_smtp,
                    validated_email,
                    subject,
                    preview["body_text"],
                    preview["body_html"],
                    cfg=self.settings,
                )
            else:
                send_via_smtp(
                    validated_email,
                    subject,
                    preview["body_text"],
                    preview["body_html"],
                    cfg=self.settings,
                )

        self.audit.record(
            action="admin.email_template.test_send",
            actor=actor,
            entity_type="email_template",
            entity_id=row.id,
            change_summary={"code": row.code, "recipient": validated_email},
            commit=True,
        )
        return {"recipient": validated_email, "subject": subject}

    # --- Notification Settings (stored in site_settings) ---
    def get_notification_settings(self) -> dict[str, Any]:
        keys = [d["key"] for d in NOTIFICATION_SETTINGS_DEFAULTS]
        rows = {
            r.key: r
            for r in self.db.scalars(select(SiteSetting).where(SiteSetting.key.in_(keys))).all()
        }
        result: dict[str, Any] = {}
        for meta in NOTIFICATION_SETTINGS_DEFAULTS:
            key = meta["key"]
            raw = rows[key].value if key in rows else meta["value"]
            if meta["value_type"] == "bool":
                result[key] = raw.strip().lower() in ("1", "true", "yes", "on")
            else:
                result[key] = raw
        return result

    def save_notification_settings(
        self,
        actor: User,
        *,
        email_enabled: bool,
        admin_alert_email: str,
        contact_alerts: bool,
        enquiry_alerts: bool,
        payment_alerts: bool,
    ) -> dict[str, Any]:
        clean_alert_email = strip_header_newlines(admin_alert_email or "")
        if clean_alert_email:
            try:
                clean_alert_email = str(_EMAIL_ADAPTER.validate_python(clean_alert_email))
            except ValidationError as exc:
                raise BadRequestError("Admin alert email must be a valid email address.") from exc

        desired: dict[str, str] = {
            "notifications_email_enabled": "true" if email_enabled else "false",
            "notifications_admin_alert_email": clean_alert_email,
            "notifications_contact_alerts": "true" if contact_alerts else "false",
            "notifications_enquiry_alerts": "true" if enquiry_alerts else "false",
            "notifications_payment_alerts": "true" if payment_alerts else "false",
        }
        meta_map = {m["key"]: m for m in NOTIFICATION_SETTINGS_DEFAULTS}
        for key, value in desired.items():
            row = self.db.scalar(select(SiteSetting).where(SiteSetting.key == key))
            if row is None:
                self.db.add(
                    SiteSetting(
                        key=key,
                        value=value,
                        value_type=meta_map[key]["value_type"],
                        is_public=False,
                        description=meta_map[key]["description"],
                        updated_by=actor.id,
                    )
                )
            else:
                row.value = value
                row.updated_by = actor.id

        self.audit.record(
            action="admin.notification_settings.update",
            actor=actor,
            entity_type="site_setting",
            change_summary=desired,
            commit=False,
        )
        self.db.commit()
        return self.get_notification_settings()
