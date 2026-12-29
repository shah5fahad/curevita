"""Business logic for Admin User Management (ADM03): list, filter, status, roles, CSV export."""

import csv
import io
import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, insert, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.models.applications import Application
from app.models.awards import Nomination
from app.models.base import utcnow
from app.models.education import Certificate
from app.models.events import EventRegistration
from app.models.identity import Role, User, UserSession, user_roles
from app.models.payments import PaymentRecord
from app.models.platform import AuditLog
from app.models.support import SupportTicket
from app.repositories.auth import AuthRepository
from app.services.audit_service import AuditService

ROLE_ORDER: tuple[str, ...] = ("super_admin", "admin", "editor", "reviewer", "user")
VALID_STATUS_FILTERS: tuple[str, ...] = ("active", "inactive")
VALID_VERIFIED_FILTERS: tuple[str, ...] = ("yes", "no")
VALID_SORT_OPTIONS: tuple[str, ...] = ("newest", "oldest", "name", "last_login")


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _fmt_dt(dt: datetime | None) -> str:
    aware = _as_utc(dt)
    return aware.strftime("%d %b %Y, %H:%M") if aware is not None else ""


def _csv_safe(value: Any) -> str:
    text_val = "" if value is None else str(value)
    if text_val and text_val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text_val}"
    return text_val


def _role_sort_key(role_name: str) -> tuple[int, str]:
    try:
        return (ROLE_ORDER.index(role_name), role_name)
    except ValueError:
        return (len(ROLE_ORDER), role_name)


class AdminUsersService:
    """Provides RBAC-enforced user listing, account status toggles, role updates, and export."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.auth_repo = AuthRepository(db)
        self.audit = AuditService(db)

    def _count(self, stmt: Any) -> int:
        return int(self.db.scalar(stmt) or 0)

    def _filtered_query(
        self,
        *,
        q: str = "",
        role: str = "",
        status: str = "",
        verified: str = "",
    ) -> Any:
        stmt = select(User).where(User.deleted_at.is_(None))
        cleaned_q = (q or "").strip()
        if cleaned_q:
            pattern = f"%{cleaned_q}%"
            stmt = stmt.where(
                or_(
                    User.full_name.ilike(pattern),
                    User.email.ilike(pattern),
                    User.organization.ilike(pattern),
                    User.orcid.ilike(pattern),
                )
            )
        cleaned_role = (role or "").strip()
        if cleaned_role:
            role_subq = (
                select(user_roles.c.user_id)
                .join(Role, Role.id == user_roles.c.role_id)
                .where(Role.name == cleaned_role)
            )
            stmt = stmt.where(User.id.in_(role_subq))
        if status == "active":
            stmt = stmt.where(User.is_active.is_(True))
        elif status == "inactive":
            stmt = stmt.where(User.is_active.is_(False))
        if verified == "yes":
            stmt = stmt.where(User.email_verified.is_(True))
        elif verified == "no":
            stmt = stmt.where(User.email_verified.is_(False))
        return stmt

    def _apply_sort(self, stmt: Any, sort: str) -> Any:
        if sort == "oldest":
            return stmt.order_by(User.created_at.asc(), User.id.asc())
        if sort == "name":
            return stmt.order_by(func.lower(User.full_name).asc(), User.id.asc())
        if sort == "last_login":
            return stmt.order_by(User.last_login_at.desc().nulls_last(), User.id.desc())
        return stmt.order_by(User.created_at.desc(), User.id.desc())

    def list_roles(self) -> list[Role]:
        rows = list(self.db.scalars(select(Role)).all())
        rows.sort(key=lambda r: _role_sort_key(r.name))
        return rows

    def get_summary(self) -> dict[str, int]:
        staff_subq = (
            select(user_roles.c.user_id)
            .join(Role, Role.id == user_roles.c.role_id)
            .where(Role.name.in_(("super_admin", "admin", "editor", "reviewer")))
        )
        return {
            "total": self._count(select(func.count(User.id)).where(User.deleted_at.is_(None))),
            "active": self._count(
                select(func.count(User.id)).where(
                    User.is_active.is_(True), User.deleted_at.is_(None)
                )
            ),
            "inactive": self._count(
                select(func.count(User.id)).where(
                    User.is_active.is_(False), User.deleted_at.is_(None)
                )
            ),
            "verified": self._count(
                select(func.count(User.id)).where(
                    User.email_verified.is_(True), User.deleted_at.is_(None)
                )
            ),
            "staff": self._count(
                select(func.count(User.id)).where(
                    User.id.in_(staff_subq), User.deleted_at.is_(None)
                )
            ),
        }

    def list_users(
        self,
        *,
        q: str = "",
        role: str = "",
        status: str = "",
        verified: str = "",
        sort: str = "newest",
        page: int = 1,
        per_page: int = 20,
    ) -> dict[str, Any]:
        safe_page = max(1, page)
        safe_per_page = min(100, max(1, per_page))
        safe_sort = sort if sort in VALID_SORT_OPTIONS else "newest"

        filtered = self._filtered_query(q=q, role=role, status=status, verified=verified)
        total = self._count(select(func.count()).select_from(filtered.subquery()))
        total_pages = max(1, math.ceil(total / safe_per_page)) if total else 1
        if safe_page > total_pages:
            safe_page = total_pages

        stmt = self._apply_sort(filtered.options(selectinload(User.roles)), safe_sort).offset(
            (safe_page - 1) * safe_per_page
        )
        items = list(self.db.scalars(stmt.limit(safe_per_page)).all())

        return {
            "items": items,
            "total": total,
            "page": safe_page,
            "per_page": safe_per_page,
            "total_pages": total_pages,
            "summary": self.get_summary(),
        }

    def get_user(self, user_id: int) -> User:
        user = self.auth_repo.get_user_by_id(user_id)
        if user is None:
            raise NotFoundError("User not found.")
        return user

    def get_user_detail(self, user_id: int) -> dict[str, Any]:
        user = self.get_user(user_id)
        now = utcnow()
        activity_counts = {
            "applications": self._count(
                select(func.count(Application.id)).where(
                    Application.user_id == user.id, Application.deleted_at.is_(None)
                )
            ),
            "event_registrations": self._count(
                select(func.count(EventRegistration.id)).where(
                    EventRegistration.user_id == user.id, EventRegistration.deleted_at.is_(None)
                )
            ),
            "nominations": self._count(
                select(func.count(Nomination.id)).where(
                    Nomination.user_id == user.id, Nomination.deleted_at.is_(None)
                )
            ),
            "payment_records": self._count(
                select(func.count(PaymentRecord.id)).where(PaymentRecord.user_id == user.id)
            ),
            "support_tickets": self._count(
                select(func.count(SupportTicket.id)).where(
                    SupportTicket.user_id == user.id, SupportTicket.deleted_at.is_(None)
                )
            ),
            "certificates": self._count(
                select(func.count(Certificate.id)).where(
                    Certificate.user_id == user.id, Certificate.status == "valid"
                )
            ),
            "active_sessions": self._count(
                select(func.count(UserSession.id)).where(
                    UserSession.user_id == user.id,
                    UserSession.revoked_at.is_(None),
                    UserSession.expires_at > now,
                )
            ),
        }

        audit_rows = list(
            self.db.scalars(
                select(AuditLog)
                .where(AuditLog.entity_type == "user", AuditLog.entity_id == user.id)
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                .limit(10)
            ).all()
        )
        actor_ids = {r.actor_id for r in audit_rows if r.actor_id is not None}
        actor_names: dict[int, str] = {}
        if actor_ids:
            for uid, name in self.db.execute(
                select(User.id, User.full_name).where(User.id.in_(actor_ids))
            ).all():
                actor_names[int(uid)] = str(name)

        recent_audit = [
            {
                "id": r.id,
                "action": r.action,
                "actor_name": (
                    actor_names.get(r.actor_id, r.actor_role)
                    if r.actor_id is not None
                    else "System"
                ),
                "actor_role": r.actor_role,
                "change_summary": r.change_summary_json or {},
                "created_at_display": _fmt_dt(r.created_at),
            }
            for r in audit_rows
        ]
        locked_until = _as_utc(user.locked_until)
        is_locked = bool(locked_until is not None and locked_until > now)
        return {
            "user": user,
            "is_locked": is_locked,
            "activity_counts": activity_counts,
            "recent_audit": recent_audit,
        }

    def _count_active_super_admins(self) -> int:
        super_subq = (
            select(user_roles.c.user_id)
            .join(Role, Role.id == user_roles.c.role_id)
            .where(Role.name == "super_admin")
        )
        return self._count(
            select(func.count(User.id)).where(
                User.id.in_(super_subq),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        )

    def set_user_active(
        self,
        actor: User,
        user_id: int,
        *,
        is_active: bool,
        reason: str = "",
    ) -> User:
        target = self.get_user(user_id)
        if target.id == actor.id and not is_active:
            raise BadRequestError("You cannot deactivate your own account.")
        if target.has_role("super_admin") and not actor.has_role("super_admin"):
            raise ForbiddenError("Only a super_admin can modify a super_admin account.")
        if (
            not is_active
            and target.is_active
            and target.has_role("super_admin")
            and self._count_active_super_admins() <= 1
        ):
            raise BadRequestError("Cannot deactivate the last active super_admin account.")

        prev_active = target.is_active
        clean_reason = (reason or "").strip()[:255]
        target.is_active = is_active
        if not is_active:
            self.auth_repo.revoke_user_sessions(target.id, utcnow())
        else:
            # Clear login lockout when an admin explicitly re-activates an account.
            target.failed_login_count = 0
            target.locked_until = None

        action = "admin.user.activate" if is_active else "admin.user.deactivate"
        self.audit.record(
            action=action,
            actor=actor,
            entity_type="user",
            entity_id=target.id,
            change_summary={
                "before_is_active": prev_active,
                "after_is_active": is_active,
                "email": target.email,
                "reason": clean_reason,
            },
            commit=False,
        )
        self.db.commit()
        return self.get_user(target.id)

    def set_user_roles(
        self,
        actor: User,
        user_id: int,
        *,
        role_names: list[str],
    ) -> User:
        if not actor.has_role("super_admin"):
            raise ForbiddenError("Only super_admin can assign or revoke user roles.")

        target = self.get_user(user_id)
        requested = sorted({name.strip() for name in role_names if name and name.strip()})
        if not requested:
            raise BadRequestError("At least one role must be assigned to the user.")

        valid_roles = list(self.db.scalars(select(Role).where(Role.name.in_(requested))).all())
        found_names = {r.name for r in valid_roles}
        unknown = [name for name in requested if name not in found_names]
        if unknown:
            raise BadRequestError(f"Unknown role(s): {', '.join(unknown)}.")

        before_names = sorted(target.role_names, key=_role_sort_key)
        after_names = sorted(found_names, key=_role_sort_key)

        if target.id == actor.id and "super_admin" not in found_names:
            raise BadRequestError("You cannot remove the super_admin role from your own account.")
        if (
            target.has_role("super_admin")
            and "super_admin" not in found_names
            and target.is_active
            and self._count_active_super_admins() <= 1
        ):
            raise BadRequestError("Cannot remove super_admin from the last active super_admin.")

        # Replace user_roles explicitly so assigned_by is persisted.
        self.db.execute(delete(user_roles).where(user_roles.c.user_id == target.id))
        for role_obj in valid_roles:
            self.db.execute(
                insert(user_roles).values(
                    user_id=target.id,
                    role_id=role_obj.id,
                    assigned_by=actor.id,
                )
            )

        self.audit.record(
            action="admin.user.roles_update",
            actor=actor,
            entity_type="user",
            entity_id=target.id,
            change_summary={
                "email": target.email,
                "before_roles": before_names,
                "after_roles": after_names,
            },
            commit=False,
        )
        self.db.commit()
        self.db.expire_all()
        return self.get_user(target.id)

    def export_users_csv(
        self,
        actor: User,
        *,
        q: str = "",
        role: str = "",
        status: str = "",
        verified: str = "",
    ) -> str:
        stmt = self._apply_sort(
            self._filtered_query(q=q, role=role, status=status, verified=verified).options(
                selectinload(User.roles)
            ),
            "newest",
        )
        rows = list(self.db.scalars(stmt).all())
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "full_name",
                "email",
                "mobile",
                "organization",
                "designation",
                "orcid",
                "roles",
                "is_active",
                "email_verified",
                "last_login_at",
                "created_at",
            ]
        )
        for u in rows:
            role_list = ",".join(sorted(u.role_names, key=_role_sort_key))
            writer.writerow(
                [
                    _csv_safe(u.id),
                    _csv_safe(u.full_name),
                    _csv_safe(u.email),
                    _csv_safe(u.mobile),
                    _csv_safe(u.organization),
                    _csv_safe(u.designation),
                    _csv_safe(u.orcid),
                    _csv_safe(role_list),
                    _csv_safe("active" if u.is_active else "inactive"),
                    _csv_safe("yes" if u.email_verified else "no"),
                    _csv_safe(_as_utc(u.last_login_at).isoformat() if u.last_login_at else ""),
                    _csv_safe(_as_utc(u.created_at).isoformat() if u.created_at else ""),
                ]
            )
        self.audit.record(
            action="admin.user.export",
            actor=actor,
            entity_type="user",
            change_summary={
                "count": len(rows),
                "filters": {"q": q, "role": role, "status": status, "verified": verified},
            },
            commit=True,
        )
        return buf.getvalue()

    @staticmethod
    def serialize_user(user: User) -> dict[str, Any]:
        """Serialize safe user fields only (never includes password_hash or tokens)."""
        return {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "mobile": user.mobile,
            "organization": user.organization,
            "designation": user.designation,
            "department": user.department,
            "country": user.country,
            "orcid": user.orcid,
            "qualification": user.qualification,
            "roles": sorted(user.role_names, key=_role_sort_key),
            "is_active": user.is_active,
            "email_verified": user.email_verified,
            "last_login_at": (
                _as_utc(user.last_login_at).isoformat() if user.last_login_at else None
            ),
            "created_at": _as_utc(user.created_at).isoformat() if user.created_at else None,
        }
