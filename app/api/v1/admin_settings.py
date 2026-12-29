"""JSON API endpoints for ADM26 Website Settings (super_admin only)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_role
from app.models.identity import User
from app.schemas.admin_settings import SiteSettingUpdateRequest, SiteSettingUpsertRequest
from app.services.admin_settings_service import AdminSettingsService

router = APIRouter(prefix="/api/v1/admin/settings", tags=["admin-settings-api"])


@router.get("", summary="List all site settings & external journal links — super_admin (ADM26)")
def list_admin_settings(
    _actor: User = Depends(require_role("super_admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = AdminSettingsService(db)
    settings_rows = [svc.serialize_setting(r) for r in svc.list_settings()]
    journals = [
        {
            "id": j.id,
            "code": j.code,
            "name": j.name,
            "home_url": j.home_url,
            "submission_url": j.submission_url,
            "is_featured": j.is_featured,
            "is_active": j.is_active,
        }
        for j in svc.list_journals()
    ]
    return {"data": {"settings": settings_rows, "journals": journals}}


@router.post("", summary="Create or update a site setting — super_admin (ADM26)")
def upsert_admin_setting(
    payload: SiteSettingUpsertRequest,
    actor: User = Depends(require_role("super_admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = AdminSettingsService(db)
    row = svc.upsert_setting(
        actor,
        key=payload.key,
        value=payload.value,
        value_type=payload.value_type,
        is_public=payload.is_public,
        description=payload.description,
    )
    return {"data": svc.serialize_setting(row)}


@router.patch("/{key}", summary="Update an existing site setting — super_admin (ADM26)")
def update_admin_setting(
    key: str,
    payload: SiteSettingUpdateRequest,
    actor: User = Depends(require_role("super_admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = AdminSettingsService(db)
    row = svc.update_setting_by_key(
        actor,
        key,
        value=payload.value,
        value_type=payload.value_type,
        is_public=payload.is_public,
        description=payload.description,
    )
    return {"data": svc.serialize_setting(row)}


@router.delete("/{key}", summary="Delete a custom site setting — super_admin (ADM26)")
def delete_admin_setting(
    key: str,
    actor: User = Depends(require_role("super_admin")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    AdminSettingsService(db).delete_setting(actor, key)
    return {"data": {"deleted": True, "key": key}}
