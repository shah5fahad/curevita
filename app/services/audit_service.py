"""Append-only Audit Log Service with recursive secret redaction (ADM27)."""

from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import request_id_ctx
from app.models.identity import User
from app.models.platform import AuditLog

_SENSITIVE_KEY_PARTS: tuple[str, ...] = (
    "password",
    "secret",
    "token",
    "otp",
    "cookie",
    "csrf",
    "authorization",
    "api_key",
)


def redact_sensitive(value: Any) -> Any:
    """Recursively redact sensitive keys so secrets never persist in audit_logs."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(part in key_lower for part in _SENSITIVE_KEY_PARTS):
                sanitized[str(k)] = "[REDACTED]"
            else:
                sanitized[str(k)] = redact_sensitive(v)
        return sanitized
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    return value


class AuditService:
    """Records and queries append-only audit logs."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def record(
        self,
        action: str,
        *,
        actor: User | None = None,
        actor_id: int | None = None,
        actor_role: str | None = None,
        entity_type: str = "",
        entity_id: int | None = None,
        change_summary: dict[str, Any] | None = None,
        ip_address: str = "",
        user_agent: str = "",
        request_id: str | None = None,
        commit: bool = True,
    ) -> AuditLog:
        """Append a sanitized audit log entry."""
        resolved_actor_id = actor.id if actor is not None else actor_id
        if actor_role is not None:
            resolved_role = actor_role
        elif actor is not None and actor.roles:
            resolved_role = actor.role_names[0]
        else:
            resolved_role = "anonymous"

        entry = AuditLog(
            actor_id=resolved_actor_id,
            actor_role=resolved_role[:50],
            action=action[:120],
            entity_type=entity_type[:80],
            entity_id=entity_id,
            change_summary_json=redact_sensitive(change_summary or {}),
            ip_address=ip_address[:64],
            user_agent=user_agent[:255],
            request_id=(request_id or request_id_ctx.get())[:64],
        )
        self.db.add(entry)
        if commit:
            self.db.commit()
            self.db.refresh(entry)
        return entry

    def list_logs(
        self,
        *,
        actor_id: int | None = None,
        action: str | None = None,
        entity_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[AuditLog], int]:
        """Query append-only audit logs with filters and pagination."""
        conditions = []
        if actor_id is not None:
            conditions.append(AuditLog.actor_id == actor_id)
        if action:
            conditions.append(AuditLog.action == action)
        if entity_type:
            conditions.append(AuditLog.entity_type == entity_type)
        if since is not None:
            conditions.append(AuditLog.created_at >= since)
        if until is not None:
            conditions.append(AuditLog.created_at <= until)

        total = int(self.db.scalar(select(func.count(AuditLog.id)).where(*conditions)) or 0)
        offset = max(0, (page - 1) * page_size)
        stmt = (
            select(AuditLog)
            .where(*conditions)
            .order_by(AuditLog.id.desc())
            .limit(page_size)
            .offset(offset)
        )
        return list(self.db.scalars(stmt).all()), total


def make_audit_hook(session_factory: Callable[[], Session]) -> Callable[[dict[str, Any]], None]:
    """Create a middleware callback persisting mutating HTTP events to audit_logs."""

    def _hook(event: dict[str, Any]) -> None:
        with session_factory() as db:
            AuditService(db).record(
                action=f"http.{event['method'].lower()}",
                actor_id=event.get("actor_id"),
                entity_type="http_request",
                change_summary={
                    "path": event.get("path", ""),
                    "status_code": event.get("status_code"),
                },
                ip_address=event.get("ip_address", ""),
                user_agent=event.get("user_agent", ""),
                request_id=event.get("request_id", ""),
            )

    return _hook
