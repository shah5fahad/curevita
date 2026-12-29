"""Notification Service: sandboxed email templates, BackgroundTasks dispatch, in-app alerts."""

import logging
import smtplib
from collections.abc import Callable, Mapping
from email.message import EmailMessage
from typing import Any

from fastapi import BackgroundTasks
from jinja2.sandbox import SandboxedEnvironment
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.models.base import utcnow
from app.models.platform import EmailTemplate, Notification

logger = logging.getLogger(__name__)

# Sandboxed autoescaped Jinja2 prevents SSTI and XSS inside admin-edited email templates.
_template_env = SandboxedEnvironment(autoescape=True)

EmailTransport = Callable[[str, str, str, str], None]

BUILTIN_TEMPLATES: dict[str, dict[str, str]] = {
    "email_verify_otp": {
        "name": "Email Verification OTP",
        "subject": "{{ app_name }} – Verify Your Email",
        "body_text": (
            "Hello {{ full_name }},\n\n"
            "Your verification OTP is {{ otp_code }}. "
            "It expires in {{ expires_minutes }} minutes and can only be used once.\n"
        ),
        "body_html": (
            "<p>Hello {{ full_name }},</p>"
            "<p>Your verification OTP is <strong>{{ otp_code }}</strong>. "
            "It expires in {{ expires_minutes }} minutes and can only be used once.</p>"
        ),
    },
    "password_reset": {
        "name": "Password Reset",
        "subject": "{{ app_name }} – Password Reset Request",
        "body_text": (
            "Hello {{ full_name }},\n\n"
            "Reset your password (valid for {{ expires_minutes }} minutes): {{ reset_url }}\n"
        ),
        "body_html": (
            "<p>Hello {{ full_name }},</p>"
            '<p>Click <a href="{{ reset_url }}">here</a> to reset your password '
            "(valid for {{ expires_minutes }} minutes).</p>"
        ),
    },
    "application_submitted": {
        "name": "Application Submitted",
        "subject": "{{ app_name }} – Application Received ({{ reference_no }})",
        "body_text": (
            "Hello {{ full_name }},\n\n"
            "Your application {{ reference_no }} has been received and is now pending review.\n"
        ),
        "body_html": (
            "<p>Hello {{ full_name }},</p>"
            "<p>Your application <strong>{{ reference_no }}</strong> has been received "
            "and is now pending review.</p>"
        ),
    },
    "payment_record_updated": {
        "name": "Payment Record Updated",
        "subject": "{{ app_name }} – Payment Status Update ({{ reference_no }})",
        "body_text": (
            "Hello {{ full_name }},\n\n"
            "The payment record {{ reference_no }} has been updated to: {{ status }}.\n"
            "Note: {{ reference_note }}\n"
        ),
        "body_html": (
            "<p>Hello {{ full_name }},</p>"
            "<p>The payment record <strong>{{ reference_no }}</strong> has been updated to: "
            "<strong>{{ status }}</strong>.</p>"
            "<p>Reference note: {{ reference_note }}</p>"
        ),
    },
}


def strip_header_newlines(value: str) -> str:
    """Prevent email header injection by removing CR/LF characters."""
    return value.replace("\r", " ").replace("\n", " ").strip()


def send_via_smtp(
    to_email: str,
    subject: str,
    body_text: str,
    body_html: str,
    *,
    cfg: Settings = settings,
) -> None:
    """Deliver email via SMTP if configured; otherwise log metadata safely (no body/secrets)."""
    safe_to = strip_header_newlines(to_email)
    safe_subject = strip_header_newlines(subject)

    if not cfg.smtp_host:
        logger.info("email_dev_noop to=%s subject=%r", safe_to, safe_subject)
        return

    msg = EmailMessage()
    msg["From"] = f"{strip_header_newlines(cfg.email_from_name)} <{cfg.email_from}>"
    msg["To"] = safe_to
    msg["Subject"] = safe_subject
    msg.set_content(body_text or "")
    if body_html:
        msg.add_alternative(body_html, subtype="html")

    with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=15) as server:
        if cfg.smtp_use_tls:
            server.starttls()
        if cfg.smtp_user and cfg.smtp_password:
            server.login(cfg.smtp_user, cfg.smtp_password)
        server.send_message(msg)


class NotificationService:
    """Renders DB/built-in email templates, queues BackgroundTasks, and manages in-app alerts."""

    def __init__(
        self,
        db: Session,
        app_settings: Settings | None = None,
        transport: EmailTransport | None = None,
    ) -> None:
        self.db = db
        self.settings = app_settings or settings
        self._transport = transport

    def render_template(
        self,
        template_code: str,
        context: Mapping[str, Any] | None = None,
    ) -> tuple[str, str, str]:
        """Render (subject, body_text, body_html) using DB override or built-in fallback."""
        db_tpl = self.db.scalar(
            select(EmailTemplate).where(
                EmailTemplate.code == template_code,
                EmailTemplate.is_active.is_(True),
            )
        )
        if db_tpl is not None:
            subject_src = db_tpl.subject
            text_src = db_tpl.body_text
            html_src = db_tpl.body_html
        elif template_code in BUILTIN_TEMPLATES:
            builtin = BUILTIN_TEMPLATES[template_code]
            subject_src = builtin["subject"]
            text_src = builtin["body_text"]
            html_src = builtin["body_html"]
        else:
            raise ValueError(f"Unknown email template code: {template_code!r}")

        merged = {"app_name": self.settings.app_name, **(context or {})}
        subject = strip_header_newlines(_template_env.from_string(subject_src).render(**merged))
        body_text = _template_env.from_string(text_src).render(**merged)
        body_html = _template_env.from_string(html_src).render(**merged)
        return subject, body_text, body_html

    def send_email(
        self,
        to_email: str,
        template_code: str,
        context: Mapping[str, Any] | None = None,
    ) -> tuple[str, str, str]:
        """Render and send an email synchronously via configured transport."""
        subject, body_text, body_html = self.render_template(template_code, context)
        safe_to = strip_header_newlines(to_email)
        if self._transport is not None:
            self._transport(safe_to, subject, body_text, body_html)
        else:
            send_via_smtp(safe_to, subject, body_text, body_html, cfg=self.settings)
        return subject, body_text, body_html

    def queue_email(
        self,
        background_tasks: BackgroundTasks,
        to_email: str,
        template_code: str,
        context: Mapping[str, Any] | None = None,
    ) -> tuple[str, str, str]:
        """Render template now (while DB session is open) and dispatch delivery in background."""
        subject, body_text, body_html = self.render_template(template_code, context)
        safe_to = strip_header_newlines(to_email)
        if self._transport is not None:
            background_tasks.add_task(self._transport, safe_to, subject, body_text, body_html)
        else:
            background_tasks.add_task(
                send_via_smtp, safe_to, subject, body_text, body_html, cfg=self.settings
            )
        return subject, body_text, body_html

    # --- In-app notifications ---
    def create_in_app_notification(
        self,
        user_id: int,
        title: str,
        body: str = "",
        *,
        link_url: str = "",
    ) -> Notification:
        note = Notification(
            user_id=user_id,
            title=title[:200],
            body=body,
            link_url=link_url[:500],
            is_read=False,
        )
        self.db.add(note)
        self.db.commit()
        self.db.refresh(note)
        return note

    def list_user_notifications(
        self,
        user_id: int,
        *,
        unread_only: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Notification]:
        stmt = select(Notification).where(Notification.user_id == user_id)
        if unread_only:
            stmt = stmt.where(Notification.is_read.is_(False))
        stmt = stmt.order_by(Notification.id.desc()).limit(limit).offset(offset)
        return list(self.db.scalars(stmt).all())

    def mark_read(self, notification_id: int, user_id: int) -> bool:
        note = self.db.scalar(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        )
        if note is None:
            return False
        if not note.is_read:
            note.is_read = True
            note.read_at = utcnow()
            self.db.commit()
        return True
