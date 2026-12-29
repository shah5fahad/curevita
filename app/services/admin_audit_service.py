"""Read-only query service for ADM27 Audit Logs Viewer (super_admin only)."""

import csv
import io
import json
import math
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.base import utcnow
from app.models.identity import User
from app.models.platform import AuditLog
from app.services.audit_service import AuditService, redact_sensitive


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _fmt_dt(dt: datetime | None) -> str:
    aware = _as_utc(dt)
    return aware.strftime("%d %b %Y, %H:%M:%S") if aware is not None else ""


def _parse_date(raw: str) -> date | None:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        return None


def _csv_safe(value: Any) -> str:
    text_val = "" if value is None else str(value)
    if text_val and text_val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text_val}"
    return text_val


class AdminAuditService:
    """Provides filterable, read-only queries and CSV export over append-only audit_logs."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    def _count(self, stmt: Any) -> int:
        return int(self.db.scalar(stmt) or 0)

    def _filtered_query(
        self,
        *,
        q: str = "",
        actor_id: int | None = None,
        action: str = "",
        entity_type: str = "",
        date_from: str = "",
        date_to: str = "",
    ) -> Any:
        stmt = select(AuditLog)

        if actor_id is not None:
            stmt = stmt.where(AuditLog.actor_id == actor_id)
        cleaned_action = (action or "").strip()
        if cleaned_action:
            stmt = stmt.where(AuditLog.action == cleaned_action)
        cleaned_entity = (entity_type or "").strip()
        if cleaned_entity:
            stmt = stmt.where(AuditLog.entity_type == cleaned_entity)

        d_from = _parse_date(date_from)
        if d_from is not None:
            stmt = stmt.where(AuditLog.created_at >= datetime.combine(d_from, time.min, tzinfo=UTC))
        d_to = _parse_date(date_to)
        if d_to is not None:
            stmt = stmt.where(AuditLog.created_at <= datetime.combine(d_to, time.max, tzinfo=UTC))

        cleaned_q = (q or "").strip()
        if cleaned_q:
            pattern = f"%{cleaned_q}%"
            matching_actors = select(User.id).where(
                or_(User.full_name.ilike(pattern), User.email.ilike(pattern))
            )
            stmt = stmt.where(
                or_(
                    AuditLog.action.ilike(pattern),
                    AuditLog.entity_type.ilike(pattern),
                    AuditLog.actor_role.ilike(pattern),
                    AuditLog.ip_address.ilike(pattern),
                    AuditLog.request_id.ilike(pattern),
                    AuditLog.actor_id.in_(matching_actors),
                )
            )
        return stmt

    def _actor_map(self, rows: list[AuditLog]) -> dict[int, dict[str, str]]:
        ids = {r.actor_id for r in rows if r.actor_id is not None}
        if not ids:
            return {}
        result: dict[int, dict[str, str]] = {}
        for uid, full_name, email in self.db.execute(
            select(User.id, User.full_name, User.email).where(User.id.in_(ids))
        ).all():
            result[int(uid)] = {"full_name": str(full_name), "email": str(email)}
        return result

    def get_filter_options(self) -> dict[str, list[Any]]:
        actions = list(
            self.db.scalars(
                select(AuditLog.action).distinct().order_by(AuditLog.action.asc()).limit(100)
            ).all()
        )
        entities = list(
            self.db.scalars(
                select(AuditLog.entity_type)
                .where(AuditLog.entity_type != "")
                .distinct()
                .order_by(AuditLog.entity_type.asc())
                .limit(100)
            ).all()
        )
        actor_ids = list(
            self.db.scalars(
                select(AuditLog.actor_id).where(AuditLog.actor_id.is_not(None)).distinct()
            ).all()
        )
        actors: list[dict[str, Any]] = []
        if actor_ids:
            for uid, full_name, email in self.db.execute(
                select(User.id, User.full_name, User.email)
                .where(User.id.in_(actor_ids))
                .order_by(func.lower(User.full_name).asc())
            ).all():
                actors.append({"id": int(uid), "full_name": str(full_name), "email": str(email)})
        return {"actions": actions, "entities": entities, "actors": actors}

    def get_summary(self) -> dict[str, int]:
        since_24h = utcnow() - timedelta(hours=24)
        return {
            "total": self._count(select(func.count(AuditLog.id))),
            "last_24h": self._count(
                select(func.count(AuditLog.id)).where(AuditLog.created_at >= since_24h)
            ),
            "unique_actions": self._count(select(func.count(func.distinct(AuditLog.action)))),
            "unique_actors": self._count(select(func.count(func.distinct(AuditLog.actor_id)))),
        }

    def serialize_entry(
        self,
        row: AuditLog,
        actors: dict[int, dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        actor_info = (actors or {}).get(row.actor_id) if row.actor_id is not None else None
        safe_summary = redact_sensitive(row.change_summary_json or {})
        return {
            "id": row.id,
            "actor_id": row.actor_id,
            "actor_name": actor_info["full_name"] if actor_info else "System / Anonymous",
            "actor_email": actor_info["email"] if actor_info else "",
            "actor_role": row.actor_role,
            "action": row.action,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "change_summary": safe_summary,
            "change_summary_pretty": json.dumps(safe_summary, indent=2, sort_keys=True),
            "ip_address": row.ip_address,
            "user_agent": row.user_agent,
            "request_id": row.request_id,
            "created_at": _as_utc(row.created_at).isoformat() if row.created_at else None,
            "created_at_display": _fmt_dt(row.created_at),
        }

    def list_logs(
        self,
        *,
        q: str = "",
        actor_id: int | None = None,
        action: str = "",
        entity_type: str = "",
        date_from: str = "",
        date_to: str = "",
        page: int = 1,
        per_page: int = 25,
    ) -> dict[str, Any]:
        safe_page = max(1, page)
        safe_per_page = min(100, max(1, per_page))
        filtered = self._filtered_query(
            q=q,
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            date_from=date_from,
            date_to=date_to,
        )
        total = self._count(select(func.count()).select_from(filtered.subquery()))
        total_pages = max(1, math.ceil(total / safe_per_page)) if total else 1
        if safe_page > total_pages:
            safe_page = total_pages

        rows = list(
            self.db.scalars(
                filtered.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                .offset((safe_page - 1) * safe_per_page)
                .limit(safe_per_page)
            ).all()
        )
        actors = self._actor_map(rows)
        return {
            "items": [self.serialize_entry(r, actors) for r in rows],
            "total": total,
            "page": safe_page,
            "per_page": safe_per_page,
            "total_pages": total_pages,
            "summary": self.get_summary(),
            "options": self.get_filter_options(),
        }

    def get_log(self, log_id: int) -> dict[str, Any]:
        row = self.db.scalar(select(AuditLog).where(AuditLog.id == log_id))
        if row is None:
            raise NotFoundError("Audit log entry not found.")
        return self.serialize_entry(row, self._actor_map([row]))

    def export_csv(
        self,
        actor: User,
        *,
        q: str = "",
        actor_id: int | None = None,
        action: str = "",
        entity_type: str = "",
        date_from: str = "",
        date_to: str = "",
    ) -> str:
        filtered = self._filtered_query(
            q=q,
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            date_from=date_from,
            date_to=date_to,
        )
        rows = list(
            self.db.scalars(
                filtered.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(5000)
            ).all()
        )
        actors = self._actor_map(rows)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "created_at",
                "actor_id",
                "actor_name",
                "actor_role",
                "action",
                "entity_type",
                "entity_id",
                "ip_address",
                "request_id",
                "change_summary",
            ]
        )
        for r in rows:
            entry = self.serialize_entry(r, actors)
            writer.writerow(
                [
                    _csv_safe(entry["id"]),
                    _csv_safe(entry["created_at"] or ""),
                    _csv_safe(entry["actor_id"] or ""),
                    _csv_safe(entry["actor_name"]),
                    _csv_safe(entry["actor_role"]),
                    _csv_safe(entry["action"]),
                    _csv_safe(entry["entity_type"]),
                    _csv_safe(entry["entity_id"] or ""),
                    _csv_safe(entry["ip_address"]),
                    _csv_safe(entry["request_id"]),
                    _csv_safe(json.dumps(entry["change_summary"], sort_keys=True)),
                ]
            )
        self.audit.record(
            action="admin.audit.export",
            actor=actor,
            entity_type="audit_log",
            change_summary={
                "count": len(rows),
                "filters": {
                    "q": q,
                    "actor_id": actor_id,
                    "action": action,
                    "entity_type": entity_type,
                    "date_from": date_from,
                    "date_to": date_to,
                },
            },
            commit=True,
        )
        return buf.getvalue()
