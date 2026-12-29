"""Business logic for ADM26 Website Settings & External Journal Links (super_admin only)."""

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.models.base import utcnow
from app.models.identity import User
from app.models.settings import JournalReference, SiteSetting
from app.services.audit_service import AuditService

VALID_VALUE_TYPES: tuple[str, ...] = ("string", "int", "bool", "json")

CORE_SETTING_KEYS: frozenset[str] = frozenset(
    {
        "site_name",
        "site_tagline",
        "contact_email",
        "contact_phone",
        "journals_site_url",
        "erp_login_url",
        "offline_payment_instructions",
        "social_links",
    }
)

_SETTING_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,99}$")
_SAFE_HTTPS_KEYS: frozenset[str] = frozenset({"journals_site_url", "erp_login_url"})


def _normalize_key(raw: str) -> str:
    key = (raw or "").strip().lower()
    if not _SETTING_KEY_RE.match(key):
        raise BadRequestError(
            "Setting key must start with a lowercase letter and contain only "
            "lowercase letters, digits, or underscores (2–100 chars)."
        )
    return key


def _validate_value(key: str, value: str, value_type: str) -> str:
    if value_type not in VALID_VALUE_TYPES:
        raise BadRequestError(f"Unsupported value_type '{value_type}'.")

    cleaned = (value or "").strip()

    if key == "journals_site_url":
        if not cleaned.startswith("https://"):
            raise BadRequestError("journals_site_url must start with https://.")
        return cleaned[:500]

    if key in _SAFE_HTTPS_KEYS and cleaned and not cleaned.startswith("https://"):
        raise BadRequestError(f"{key} must be empty or start with https://.")

    if key == "site_name" and not cleaned:
        raise BadRequestError("site_name cannot be empty.")

    if value_type == "int":
        try:
            return str(int(cleaned))
        except ValueError as exc:
            raise BadRequestError(f"Setting '{key}' must be a valid integer.") from exc

    if value_type == "bool":
        lowered = cleaned.lower()
        if lowered in ("1", "true", "yes", "on"):
            return "true"
        if lowered in ("0", "false", "no", "off", ""):
            return "false"
        raise BadRequestError(f"Setting '{key}' must be a boolean ('true' or 'false').")

    if value_type == "json":
        try:
            parsed = json.loads(cleaned or "{}")
        except json.JSONDecodeError as exc:
            raise BadRequestError(f"Setting '{key}' must be valid JSON.") from exc
        if key == "social_links":
            if not isinstance(parsed, dict):
                raise BadRequestError("social_links must be a JSON object mapping name to URL.")
            for platform, url in parsed.items():
                if not isinstance(url, str) or (url and not url.startswith("https://")):
                    raise BadRequestError(
                        f"social_links['{platform}'] must be empty or start with https://."
                    )
        return json.dumps(parsed)

    return cleaned


class AdminSettingsService:
    """Provides super_admin CRUD for site_settings and external journal links."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    def _require_super_admin(self, actor: User) -> None:
        if not actor.has_role("super_admin"):
            raise ForbiddenError("Only super_admin can modify website settings.")

    def list_settings(self) -> list[SiteSetting]:
        rows = list(self.db.scalars(select(SiteSetting).order_by(SiteSetting.key.asc())).all())
        # Place core settings first in a predictable order, then custom settings alphabetically.
        core_order = [
            "site_name",
            "site_tagline",
            "contact_email",
            "contact_phone",
            "journals_site_url",
            "erp_login_url",
            "offline_payment_instructions",
            "social_links",
        ]

        def _sort_key(row: SiteSetting) -> tuple[int, str]:
            try:
                return (core_order.index(row.key), row.key)
            except ValueError:
                return (len(core_order), row.key)

        rows.sort(key=_sort_key)
        return rows

    def get_setting(self, key: str) -> SiteSetting:
        cleaned = (key or "").strip().lower()
        row = self.db.scalar(select(SiteSetting).where(SiteSetting.key == cleaned))
        if row is None:
            raise NotFoundError(f"Setting '{cleaned}' not found.")
        return row

    def list_journals(self) -> list[JournalReference]:
        return list(
            self.db.scalars(
                select(JournalReference).order_by(
                    JournalReference.sort_order, JournalReference.code
                )
            ).all()
        )

    def upsert_setting(
        self,
        actor: User,
        *,
        key: str,
        value: str,
        value_type: str = "string",
        is_public: bool = False,
        description: str = "",
    ) -> SiteSetting:
        self._require_super_admin(actor)
        clean_key = _normalize_key(key)
        validated_value = _validate_value(clean_key, value, value_type)
        clean_desc = (description or "").strip()[:255]

        existing = self.db.scalar(select(SiteSetting).where(SiteSetting.key == clean_key))
        if existing is None:
            row = SiteSetting(
                key=clean_key,
                value=validated_value,
                value_type=value_type,
                is_public=is_public,
                description=clean_desc,
                updated_by=actor.id,
            )
            self.db.add(row)
            self.db.flush()
            self.audit.record(
                action="admin.settings.create",
                actor=actor,
                entity_type="site_setting",
                entity_id=row.id,
                change_summary={
                    "key": row.key,
                    "value_type": row.value_type,
                    "is_public": row.is_public,
                },
                commit=False,
            )
        else:
            prev_value = existing.value
            existing.value = validated_value
            existing.value_type = value_type
            existing.is_public = is_public
            if clean_desc:
                existing.description = clean_desc
            existing.updated_by = actor.id
            row = existing
            self.audit.record(
                action="admin.settings.update",
                actor=actor,
                entity_type="site_setting",
                entity_id=row.id,
                change_summary={
                    "key": row.key,
                    "changed": prev_value != validated_value,
                    "value_type": row.value_type,
                    "is_public": row.is_public,
                },
                commit=False,
            )

        self.db.commit()
        self.db.refresh(row)
        return row

    def update_setting_by_key(
        self,
        actor: User,
        key: str,
        *,
        value: str,
        value_type: str | None = None,
        is_public: bool | None = None,
        description: str | None = None,
    ) -> SiteSetting:
        self._require_super_admin(actor)
        row = self.get_setting(key)
        target_type = value_type or row.value_type
        validated_value = _validate_value(row.key, value, target_type)
        prev_value = row.value

        row.value = validated_value
        row.value_type = target_type
        if is_public is not None:
            row.is_public = is_public
        if description is not None:
            row.description = description.strip()[:255]
        row.updated_by = actor.id

        self.audit.record(
            action="admin.settings.update",
            actor=actor,
            entity_type="site_setting",
            entity_id=row.id,
            change_summary={
                "key": row.key,
                "changed": prev_value != validated_value,
                "value_type": row.value_type,
                "is_public": row.is_public,
            },
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def bulk_update_settings(
        self,
        actor: User,
        values_by_key: dict[str, str],
        *,
        public_keys: set[str] | None = None,
    ) -> int:
        self._require_super_admin(actor)
        rows = self.list_settings()
        updated_keys: list[str] = []

        for row in rows:
            if row.key not in values_by_key:
                continue
            new_val = _validate_value(row.key, values_by_key[row.key], row.value_type)
            new_public = row.is_public if public_keys is None else (row.key in public_keys)
            if row.value != new_val or row.is_public != new_public:
                row.value = new_val
                row.is_public = new_public
                row.updated_by = actor.id
                updated_keys.append(row.key)

        if updated_keys:
            self.audit.record(
                action="admin.settings.bulk_update",
                actor=actor,
                entity_type="site_setting",
                change_summary={"updated_keys": updated_keys, "count": len(updated_keys)},
                commit=False,
            )
            self.db.commit()
        return len(updated_keys)

    def delete_setting(self, actor: User, key: str) -> None:
        self._require_super_admin(actor)
        row = self.get_setting(key)
        if row.key in CORE_SETTING_KEYS:
            raise BadRequestError(f"Core setting '{row.key}' cannot be deleted.")
        self.audit.record(
            action="admin.settings.delete",
            actor=actor,
            entity_type="site_setting",
            entity_id=row.id,
            change_summary={"key": row.key},
            commit=False,
        )
        self.db.delete(row)
        self.db.commit()

    def quick_update_journal_links(
        self,
        actor: User,
        journal_id: int,
        *,
        home_url: str,
        submission_url: str = "",
        is_active: bool = True,
        is_featured: bool = False,
    ) -> JournalReference:
        self._require_super_admin(actor)
        row = self.db.scalar(select(JournalReference).where(JournalReference.id == journal_id))
        if row is None:
            raise NotFoundError("Journal reference not found.")

        clean_home = (home_url or "").strip()
        if not clean_home.startswith("https://"):
            raise BadRequestError("Journal home URL must start with https://.")
        clean_sub = (submission_url or "").strip()
        if clean_sub and not clean_sub.startswith("https://"):
            raise BadRequestError("Journal submission URL must start with https://.")

        row.home_url = clean_home[:500]
        row.submission_url = clean_sub[:500]
        row.is_active = is_active
        row.is_featured = is_featured
        row.last_verified_at = utcnow()
        self.audit.record(
            action="journal_reference.update",
            actor=actor,
            entity_type="journal_reference",
            entity_id=row.id,
            change_summary={
                "code": row.code,
                "home_url": row.home_url,
                "submission_url": row.submission_url,
                "is_active": row.is_active,
                "is_featured": row.is_featured,
            },
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    @staticmethod
    def serialize_setting(row: SiteSetting) -> dict[str, Any]:
        return {
            "id": row.id,
            "key": row.key,
            "value": row.value,
            "value_type": row.value_type,
            "is_public": row.is_public,
            "is_core": row.key in CORE_SETTING_KEYS,
            "description": row.description,
            "updated_by": row.updated_by,
        }
