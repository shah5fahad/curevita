"""Admin HTML views for ADM26 Website Settings & External Journal Links (super_admin only)."""

from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_settings_service import (
    CORE_SETTING_KEYS,
    VALID_VALUE_TYPES,
    AdminSettingsService,
)

router = APIRouter(prefix="/admin/settings", tags=["admin-settings"])


def _check_super_admin(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if not user.has_role("super_admin"):
        raise ForbiddenError("Website settings are restricted to super_admin accounts.")
    return None


def _flash_redirect(
    url: str = "/admin/settings", *, msg: str = "", err: str = ""
) -> RedirectResponse:
    if err:
        return RedirectResponse(url=f"{url}?err={quote(err)}", status_code=303)
    if msg:
        return RedirectResponse(url=f"{url}?msg={quote(msg)}", status_code=303)
    return RedirectResponse(url=url, status_code=303)


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_settings_index(
    request: Request,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_super_admin(request, user)
    if guard is not None:
        return guard

    svc = AdminSettingsService(db)
    all_settings = svc.list_settings()
    core_settings = [s for s in all_settings if s.key in CORE_SETTING_KEYS]
    custom_settings = [s for s in all_settings if s.key not in CORE_SETTING_KEYS]
    return render_template(
        request,
        "admin/settings.html",
        {
            "core_settings": core_settings,
            "custom_settings": custom_settings,
            "journals": svc.list_journals(),
            "value_types": VALID_VALUE_TYPES,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/bulk", response_model=None)
async def admin_settings_bulk_save(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_super_admin(request, user)
    if guard is not None:
        return guard
    assert user is not None

    form = await request.form()
    values_by_key: dict[str, str] = {}
    public_keys: set[str] = set()
    for field_name, field_val in form.multi_items():
        if field_name.startswith("setting__"):
            values_by_key[field_name.removeprefix("setting__")] = str(field_val)
        elif field_name.startswith("public__"):
            public_keys.add(field_name.removeprefix("public__"))

    try:
        count = AdminSettingsService(db).bulk_update_settings(
            user, values_by_key, public_keys=public_keys
        )
    except AppError as exc:
        return _flash_redirect(err=exc.message)
    if count == 0:
        return _flash_redirect(msg="No setting values were changed.")
    return _flash_redirect(msg=f"Updated {count} setting(s).")


@router.post("/custom", response_model=None)
def admin_settings_custom_save(
    request: Request,
    key: str = Form(default=""),
    value: str = Form(default=""),
    value_type: str = Form(default="string"),
    is_public: str = Form(default=""),
    description: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_super_admin(request, user)
    if guard is not None:
        return guard
    assert user is not None

    try:
        row = AdminSettingsService(db).upsert_setting(
            user,
            key=key,
            value=value,
            value_type=value_type,
            is_public=is_public.lower() in ("1", "true", "on", "yes"),
            description=description,
        )
    except AppError as exc:
        return _flash_redirect(err=exc.message)
    return _flash_redirect(msg=f"Saved setting '{row.key}'.")


@router.post("/custom/{key}/delete", response_model=None)
def admin_settings_custom_delete(
    key: str,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_super_admin(request, user)
    if guard is not None:
        return guard
    assert user is not None

    try:
        AdminSettingsService(db).delete_setting(user, key)
    except AppError as exc:
        return _flash_redirect(err=exc.message)
    return _flash_redirect(msg=f"Deleted setting '{key}'.")


@router.post("/journals/{journal_id}", response_model=None)
def admin_settings_journal_update(
    journal_id: int,
    request: Request,
    home_url: str = Form(default=""),
    submission_url: str = Form(default=""),
    is_featured: str = Form(default=""),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_super_admin(request, user)
    if guard is not None:
        return guard
    assert user is not None

    try:
        row = AdminSettingsService(db).quick_update_journal_links(
            user,
            journal_id,
            home_url=home_url,
            submission_url=submission_url,
            is_featured=is_featured.lower() in ("1", "true", "on", "yes"),
            is_active=is_active.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return _flash_redirect(err=exc.message)
    return _flash_redirect(msg=f"Updated external links for {row.code}.")
