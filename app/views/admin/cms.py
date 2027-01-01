"""Basic Admin CMS HTML views (ADM02, ADM04–ADM06, ADM18, ADM24, Newsletter)."""

from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings, get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_cms_service import (
    VALID_CONTACT_STATUSES,
    VALID_NEWS_STATUSES,
    VALID_PAGE_STATUSES,
    VALID_SUBSCRIBER_STATUSES,
    VALID_TESTIMONIAL_STATUSES,
    AdminCMSService,
)
from app.services.admin_crud import build_csv_response, parse_list_params
from app.services.admin_dashboard_service import AdminDashboardService
from app.services.auth_service import STAFF_ROLES
from app.services.file_service import FileService
from app.services.payment_service import (
    VALID_PAYABLE_TYPES,
    VALID_PAYMENT_STATUSES,
    PaymentService,
)
from app.services.search_service import SearchService

router = APIRouter(prefix="/admin", tags=["admin-cms"])


def _check_admin_access(
    request: Request,
    user: User | None,
    *,
    permission: str | None = "cms.manage",
) -> Response | None:
    """Return login redirect if anonymous, raise 403 if unauthorized, or None when allowed."""
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin"):
        return None
    if permission is None:
        if STAFF_ROLES & set(user.role_names):
            return None
        raise ForbiddenError("Staff access is required.")
    if permission not in user.permission_codes:
        raise ForbiddenError("You do not have permission to manage this content.")
    return None


def _flash_redirect(url: str, *, msg: str = "", err: str = "") -> RedirectResponse:
    sep = "&" if "?" in url else "?"
    if err:
        return RedirectResponse(url=f"{url}{sep}err={quote(err)}", status_code=303)
    if msg:
        return RedirectResponse(url=f"{url}{sep}msg={quote(msg)}", status_code=303)
    return RedirectResponse(url=url, status_code=303)


def _to_int(raw: str, default: int = 0) -> int:
    try:
        return int(raw.strip())
    except (TypeError, ValueError, AttributeError):
        return default


# --- ADM02 Dashboard Overview ---
@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_dashboard(
    request: Request,
    months: int = 6,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user, permission=None)
    if guard is not None:
        return guard
    overview = AdminDashboardService(db).get_overview(months=months)
    return render_template(
        request,
        "admin/dashboard.html",
        {
            "overview": overview,
            "stats": overview["stats"],
            "charts": overview["charts"],
            "needs_attention": overview["needs_attention"],
            "recent_activity": overview["recent_activity"],
            "period_months": overview["period"]["months"],
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/search/rebuild", response_model=None)
def admin_rebuild_search(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user, permission="cms.manage")
    if guard is not None:
        return guard
    total = SearchService(db).rebuild_index()
    return _flash_redirect("/admin", msg=f"Rebuilt FTS5 search index ({total} records indexed).")


# --- ADM04 CMS Pages, Sections, Menus & SEO Meta ---
@router.get("/content", response_model=None)
def admin_content_index(
    request: Request,
    q: str = "",
    status: str = "",
    sort: str = "slug",
    page: int = 1,
    edit_page: int | None = None,
    edit_menu_item: int | None = None,
    edit_seo: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    svc = AdminCMSService(db)
    params = parse_list_params(
        {"q": q, "status": status, "sort": sort, "page": page},
        filter_keys=("status",),
        allowed_filters={"status": VALID_PAGE_STATUSES},
        allowed_sorts=("slug", "title", "newest", "oldest"),
        default_sort="slug",
        default_per_page=15,
    )
    paged = svc.list_pages_paginated(
        q=params.q,
        status=params.filters["status"],
        sort=params.sort,
        page=params.page,
        per_page=params.per_page,
    )
    editing = svc.get_page(edit_page) if edit_page else None
    editing_menu = svc.get_menu_item(edit_menu_item) if edit_menu_item else None
    editing_seo_row = svc.get_seo_meta_by_id(edit_seo) if edit_seo else None
    export_url = (
        f"/admin/content/pages/export?{params.export_qs}"
        if params.export_qs
        else "/admin/content/pages/export"
    )
    return render_template(
        request,
        "admin/content.html",
        {
            "pages": paged.items,
            "page": paged.page,
            "total": paged.total,
            "per_page": paged.per_page,
            "total_pages": paged.total_pages,
            "query_params": params.query_params,
            "export_url": export_url,
            "filter_q": params.q,
            "selected_status": params.filters["status"],
            "selected_sort": params.sort,
            "menus": svc.list_menus(),
            "seo_items": svc.list_seo_meta(),
            "founder_member": svc.get_founder_member(),
            "editing_page": editing,
            "editing_menu_item": editing_menu,
            "editing_seo": editing_seo_row,
            "page_statuses": VALID_PAGE_STATUSES,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/content/founder-photo", response_model=None)
async def admin_founder_photo_save(
    request: Request,
    photo: UploadFile | None = File(default=None),
    photo_url: str = Form(default=""),
    remove_photo: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    actor = db.scalar(
        select(User).options(selectinload(User.roles)).where(User.id == user.id)
    ) or user
    svc = AdminCMSService(db)
    try:
        if remove_photo.strip() == "1":
            svc.update_founder_photo(actor, photo_url="")
            return _flash_redirect("/admin/content#founder-photo", msg="Founder photo removed.")
        if photo is not None and photo.filename:
            rec = await FileService(db, app_settings=cfg).save_upload(
                photo,
                purpose="profile_photo",
                uploaded_by=actor.id,
                allowed_extensions={"jpg", "jpeg", "png"},
                max_bytes=5 * 1024 * 1024,
                is_public=True,
            )
            svc.update_founder_photo(actor, photo_url=f"/about/founder-photo/{rec.id}")
            return _flash_redirect(
                "/admin/content#founder-photo", msg="Founder photo uploaded and updated."
            )
        if not photo_url.strip():
            return _flash_redirect(
                "/admin/content#founder-photo",
                err="Please choose an image file or enter a valid photo URL.",
            )
        svc.update_founder_photo(actor, photo_url=photo_url.strip())
    except AppError as exc:
        return _flash_redirect("/admin/content#founder-photo", err=exc.message)
    return _flash_redirect("/admin/content#founder-photo", msg="Founder photo URL updated.")


@router.get("/content/pages/export", response_model=None)
def admin_pages_export(
    request: Request,
    q: str = "",
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    csv_text = AdminCMSService(db).export_pages_csv(user, q=q, status=status)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="curevita-pages.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/content/pages/{page_id}/status", response_model=None)
def admin_page_status_update(
    page_id: int,
    request: Request,
    status: str = Form(default="draft"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        row = AdminCMSService(db).set_page_status(user, page_id, status)
    except AppError as exc:
        return _flash_redirect("/admin/content", err=exc.message)
    return _flash_redirect("/admin/content", msg=f"Page '{row.slug}' marked {row.status}.")


@router.get("/content/pages/{page_id}/sections", response_model=None)
def admin_page_sections_index(
    page_id: int,
    request: Request,
    edit: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    svc = AdminCMSService(db)
    page_row = svc.get_page(page_id)
    editing = svc.get_page_section(edit) if edit else None
    if editing is not None and editing.page_id != page_id:
        editing = None
    return render_template(
        request,
        "admin/page_sections.html",
        {
            "cms_page": page_row,
            "sections": svc.list_page_sections(page_id),
            "editing": editing,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/content/pages/{page_id}/sections", response_model=None)
def admin_page_section_save(
    page_id: int,
    request: Request,
    section_id: str = Form(default=""),
    section_key: str = Form(default=""),
    title: str = Form(default=""),
    content_json: str = Form(default="{}"),
    sort_order: str = Form(default="0"),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    dest = f"/admin/content/pages/{page_id}/sections"
    try:
        parsed_id = int(section_id) if section_id.strip().isdigit() else None
        AdminCMSService(db).save_page_section(
            user,
            page_id=page_id,
            section_id=parsed_id,
            section_key=section_key,
            title=title,
            content_json=content_json,
            sort_order=_to_int(sort_order, 0),
            is_active=is_active.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return _flash_redirect(dest, err=exc.message)
    return _flash_redirect(dest, msg="Page section saved.")


@router.post("/content/sections/{section_id}/toggle", response_model=None)
def admin_page_section_toggle(
    section_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    row = AdminCMSService(db).toggle_page_section(user, section_id)
    return _flash_redirect(
        f"/admin/content/pages/{row.page_id}/sections", msg="Section visibility updated."
    )


@router.post("/content/sections/{section_id}/delete", response_model=None)
def admin_page_section_delete(
    section_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    row = AdminCMSService(db).delete_page_section(user, section_id)
    return _flash_redirect(f"/admin/content/pages/{row.page_id}/sections", msg="Section deleted.")


@router.post("/content/menu-items/{item_id}/update", response_model=None)
def admin_menu_item_update(
    item_id: int,
    request: Request,
    label: str = Form(default=""),
    url: str = Form(default=""),
    sort_order: str = Form(default="0"),
    open_in_new_tab: str = Form(default=""),
    is_cta: str = Form(default=""),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminCMSService(db).update_menu_item(
            user,
            item_id,
            label=label,
            url=url,
            sort_order=_to_int(sort_order, 0),
            open_in_new_tab=open_in_new_tab.lower() in ("1", "true", "on", "yes"),
            is_cta=is_cta.lower() in ("1", "true", "on", "yes"),
            is_active=is_active.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return _flash_redirect(f"/admin/content?edit_menu_item={item_id}", err=exc.message)
    return _flash_redirect("/admin/content", msg="Menu item updated.")


@router.post("/content/seo", response_model=None)
def admin_seo_save(
    request: Request,
    seo_id: str = Form(default=""),
    path: str = Form(default=""),
    meta_title: str = Form(default=""),
    meta_description: str = Form(default=""),
    canonical_url: str = Form(default=""),
    og_title: str = Form(default=""),
    og_description: str = Form(default=""),
    og_image_url: str = Form(default=""),
    noindex: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(seo_id) if seo_id.strip().isdigit() else None
        row = AdminCMSService(db).save_seo_meta(
            user,
            seo_id=parsed_id,
            path=path,
            meta_title=meta_title,
            meta_description=meta_description,
            canonical_url=canonical_url,
            og_title=og_title,
            og_description=og_description,
            og_image_url=og_image_url,
            noindex=noindex.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return _flash_redirect("/admin/content#seo-meta", err=exc.message)
    return _flash_redirect("/admin/content#seo-meta", msg=f"SEO metadata saved for {row.path}.")


@router.post("/content/seo/{seo_id}/delete", response_model=None)
def admin_seo_delete(
    seo_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminCMSService(db).delete_seo_meta(user, seo_id)
    return _flash_redirect("/admin/content#seo-meta", msg="SEO metadata deleted.")


@router.post("/content/pages", response_model=None)
def admin_page_save(
    request: Request,
    page_id: str = Form(default=""),
    title: str = Form(default=""),
    slug: str = Form(default=""),
    summary: str = Form(default=""),
    body_html: str = Form(default=""),
    status: str = Form(default="draft"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(page_id) if page_id.strip().isdigit() else None
        AdminCMSService(db).save_page(
            user,
            page_id=parsed_id,
            title=title,
            slug=slug,
            summary=summary,
            body_html=body_html,
            status=status,
        )
    except AppError as exc:
        return _flash_redirect("/admin/content", err=exc.message)
    return _flash_redirect("/admin/content", msg="Page saved successfully.")


@router.post("/content/pages/{page_id}/delete", response_model=None)
def admin_page_delete(
    page_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminCMSService(db).delete_page(user, page_id)
    return _flash_redirect("/admin/content", msg="Page deleted.")


@router.post("/content/menus/{menu_id}/items", response_model=None)
def admin_menu_item_add(
    menu_id: int,
    request: Request,
    label: str = Form(default=""),
    url: str = Form(default=""),
    sort_order: str = Form(default="0"),
    open_in_new_tab: str = Form(default=""),
    is_cta: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminCMSService(db).add_menu_item(
            user,
            menu_id=menu_id,
            label=label,
            url=url,
            sort_order=_to_int(sort_order, 0),
            open_in_new_tab=open_in_new_tab.lower() in ("1", "true", "on", "yes"),
            is_cta=is_cta.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return _flash_redirect("/admin/content", err=exc.message)
    return _flash_redirect("/admin/content", msg="Menu item added.")


@router.post("/content/menu-items/{item_id}/toggle", response_model=None)
def admin_menu_item_toggle(
    item_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminCMSService(db).toggle_menu_item(user, item_id)
    return _flash_redirect("/admin/content", msg="Menu item status updated.")


@router.post("/content/menu-items/{item_id}/delete", response_model=None)
def admin_menu_item_delete(
    item_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminCMSService(db).delete_menu_item(user, item_id)
    return _flash_redirect("/admin/content", msg="Menu item removed.")


# --- ADM05 Banners ---
@router.get("/banners", response_model=None)
def admin_banners_index(
    request: Request,
    q: str = "",
    status: str = "",
    edit: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    svc = AdminCMSService(db)
    editing = svc.get_banner(edit) if edit else None
    return render_template(
        request,
        "admin/banners.html",
        {
            "banners": svc.list_banners(q=q, status=status),
            "editing": editing,
            "filter_q": q.strip(),
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.get("/banners/export", response_model=None)
def admin_banners_export(
    request: Request,
    q: str = "",
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    csv_data = AdminCMSService(db).export_banners_csv(user, q=q, status=status)
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="banners.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/banners", response_model=None)
def admin_banner_save(
    request: Request,
    banner_id: str = Form(default=""),
    title: str = Form(default=""),
    subtitle: str = Form(default=""),
    image_url: str = Form(default=""),
    cta_label: str = Form(default=""),
    cta_url: str = Form(default=""),
    sort_order: str = Form(default="0"),
    starts_at: str = Form(default=""),
    ends_at: str = Form(default=""),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(banner_id) if banner_id.strip().isdigit() else None
        AdminCMSService(db).save_banner(
            user,
            banner_id=parsed_id,
            title=title,
            subtitle=subtitle,
            image_url=image_url,
            cta_label=cta_label,
            cta_url=cta_url,
            sort_order=_to_int(sort_order, 0),
            starts_at=starts_at or None,
            ends_at=ends_at or None,
            is_active=is_active.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return _flash_redirect("/admin/banners", err=exc.message)
    return _flash_redirect("/admin/banners", msg="Banner saved successfully.")


@router.post("/banners/{banner_id}/toggle", response_model=None)
def admin_banner_toggle(
    banner_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminCMSService(db).toggle_banner(user, banner_id)
    return _flash_redirect("/admin/banners", msg="Banner visibility updated.")


@router.post("/banners/{banner_id}/delete", response_model=None)
def admin_banner_delete(
    banner_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminCMSService(db).delete_banner(user, banner_id)
    return _flash_redirect("/admin/banners", msg="Banner deleted.")


# --- ADM06 News & Categories ---
@router.get("/news", response_model=None)
def admin_news_index(
    request: Request,
    q: str = "",
    status: str = "",
    category_id: str = "",
    edit: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    svc = AdminCMSService(db)
    parsed_cat = int(category_id) if category_id.strip().isdigit() else None
    editing = svc.get_news(edit) if edit else None
    return render_template(
        request,
        "admin/news.html",
        {
            "news_items": svc.list_news(status=status or None, q=q, category_id=parsed_cat),
            "categories": svc.list_news_categories(),
            "editing": editing,
            "filter_q": q.strip(),
            "selected_status": status,
            "selected_category_id": parsed_cat,
            "statuses": VALID_NEWS_STATUSES,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.get("/news/export", response_model=None)
def admin_news_export(
    request: Request,
    q: str = "",
    status: str = "",
    category_id: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    parsed_cat = int(category_id) if category_id.strip().isdigit() else None
    csv_data = AdminCMSService(db).export_news_csv(
        user, status=status or None, q=q, category_id=parsed_cat
    )
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="news.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/news/{news_id}/feature", response_model=None)
def admin_news_feature_toggle(
    news_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    row = AdminCMSService(db).toggle_news_featured(user, news_id)
    state = "featured" if row.is_featured else "unfeatured"
    return _flash_redirect("/admin/news", msg=f"News item {state}.")


@router.post("/news", response_model=None)
def admin_news_save(
    request: Request,
    news_id: str = Form(default=""),
    title: str = Form(default=""),
    slug: str = Form(default=""),
    category_id: str = Form(default=""),
    summary: str = Form(default=""),
    body_html: str = Form(default=""),
    status: str = Form(default="draft"),
    is_featured: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(news_id) if news_id.strip().isdigit() else None
        parsed_cat = int(category_id) if category_id.strip().isdigit() else None
        AdminCMSService(db).save_news(
            user,
            news_id=parsed_id,
            title=title,
            slug=slug,
            category_id=parsed_cat,
            summary=summary,
            body_html=body_html,
            status=status,
            is_featured=is_featured.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return _flash_redirect("/admin/news", err=exc.message)
    return _flash_redirect("/admin/news", msg="News item saved and search index synced.")


@router.post("/news/categories", response_model=None)
def admin_news_category_create(
    request: Request,
    name: str = Form(default=""),
    slug: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminCMSService(db).create_news_category(user, name=name, slug=slug)
    except AppError as exc:
        return _flash_redirect("/admin/news", err=exc.message)
    return _flash_redirect("/admin/news", msg="Category created.")


@router.post("/news/{news_id}/toggle", response_model=None)
def admin_news_toggle(
    news_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    row = AdminCMSService(db).toggle_news_status(user, news_id)
    return _flash_redirect("/admin/news", msg=f"News status changed to {row.status}.")


@router.post("/news/{news_id}/delete", response_model=None)
def admin_news_delete(
    news_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminCMSService(db).delete_news(user, news_id)
    return _flash_redirect("/admin/news", msg="News item deleted.")


# --- ADM18 Testimonials ---
@router.get("/testimonials", response_model=None)
def admin_testimonials_index(
    request: Request,
    q: str = "",
    status: str = "",
    category: str = "",
    edit: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    svc = AdminCMSService(db)
    editing = svc.get_testimonial(edit) if edit else None
    return render_template(
        request,
        "admin/testimonials.html",
        {
            "testimonials": svc.list_testimonials(status=status or None, q=q, category=category),
            "editing": editing,
            "filter_q": q.strip(),
            "selected_status": status,
            "selected_category": category.strip(),
            "statuses": VALID_TESTIMONIAL_STATUSES,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.get("/testimonials/export", response_model=None)
def admin_testimonials_export(
    request: Request,
    q: str = "",
    status: str = "",
    category: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    csv_data = AdminCMSService(db).export_testimonials_csv(
        user, status=status or None, q=q, category=category
    )
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="testimonials.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/testimonials/{testimonial_id}/feature", response_model=None)
def admin_testimonial_feature(
    testimonial_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    row = AdminCMSService(db).toggle_testimonial_featured(user, testimonial_id)
    state = "featured" if row.is_featured else "unfeatured"
    return _flash_redirect("/admin/testimonials", msg=f"Testimonial {state}.")


@router.post("/testimonials", response_model=None)
def admin_testimonial_save(
    request: Request,
    testimonial_id: str = Form(default=""),
    name: str = Form(default=""),
    designation: str = Form(default=""),
    organization: str = Form(default=""),
    category: str = Form(default="academic_publishing"),
    quote: str = Form(default=""),
    status: str = Form(default="approved"),
    is_featured: str = Form(default=""),
    sort_order: str = Form(default="0"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(testimonial_id) if testimonial_id.strip().isdigit() else None
        AdminCMSService(db).save_testimonial(
            user,
            testimonial_id=parsed_id,
            name=name,
            designation=designation,
            organization=organization,
            category=category,
            quote=quote,
            status=status,
            is_featured=is_featured.lower() in ("1", "true", "on", "yes"),
            sort_order=_to_int(sort_order, 0),
        )
    except AppError as exc:
        return _flash_redirect("/admin/testimonials", err=exc.message)
    return _flash_redirect("/admin/testimonials", msg="Testimonial saved.")


@router.post("/testimonials/{testimonial_id}/status", response_model=None)
def admin_testimonial_status(
    testimonial_id: int,
    request: Request,
    status: str = Form(default="approved"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminCMSService(db).update_testimonial_status(user, testimonial_id, status)
    except AppError as exc:
        return _flash_redirect("/admin/testimonials", err=exc.message)
    return _flash_redirect("/admin/testimonials", msg=f"Testimonial marked {status}.")


@router.post("/testimonials/{testimonial_id}/delete", response_model=None)
def admin_testimonial_delete(
    testimonial_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminCMSService(db).delete_testimonial(user, testimonial_id)
    return _flash_redirect("/admin/testimonials", msg="Testimonial deleted.")


# --- ADM24 Contact Messages ---
@router.get("/contact", response_model=None)
def admin_contact_index(
    request: Request,
    q: str = "",
    status: str = "",
    view: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    svc = AdminCMSService(db)
    selected = svc.get_contact_message(view) if view else None
    return render_template(
        request,
        "admin/contact.html",
        {
            "messages_list": svc.list_contact_messages(status=status or None, q=q),
            "selected_message": selected,
            "filter_q": q.strip(),
            "selected_status": status,
            "statuses": VALID_CONTACT_STATUSES,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.get("/contact/export", response_model=None)
def admin_contact_export(
    request: Request,
    q: str = "",
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    csv_data = AdminCMSService(db).export_contact_csv(user, status=status or None, q=q)
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="contact-enquiries.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/contact/{message_id}", response_model=None)
def admin_contact_update(
    message_id: int,
    request: Request,
    status: str = Form(default="in_progress"),
    notes: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminCMSService(db).update_contact_message(user, message_id, status=status, notes=notes)
    except AppError as exc:
        return _flash_redirect(f"/admin/contact?view={message_id}", err=exc.message)
    return _flash_redirect(f"/admin/contact?view={message_id}", msg="Contact enquiry updated.")


@router.post("/contact/{message_id}/delete", response_model=None)
def admin_contact_delete(
    message_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    AdminCMSService(db).delete_contact_message(user, message_id)
    return _flash_redirect("/admin/contact", msg="Contact message deleted.")


# --- Newsletter Subscribers ---
@router.get("/newsletter", response_model=None)
def admin_newsletter_index(
    request: Request,
    status: str = "",
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    svc = AdminCMSService(db)
    subscribers = svc.list_subscribers(status=status or None)
    all_subs = svc.list_subscribers()
    active_count = sum(1 for s in all_subs if s.status == "active")
    return render_template(
        request,
        "admin/newsletter.html",
        {
            "subscribers": subscribers,
            "active_count": active_count,
            "total_count": len(all_subs),
            "selected_status": status,
            "statuses": VALID_SUBSCRIBER_STATUSES,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/newsletter/{subscriber_id}/status", response_model=None)
def admin_newsletter_status(
    subscriber_id: int,
    request: Request,
    status: str = Form(default="unsubscribed"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminCMSService(db).set_subscriber_status(user, subscriber_id, status)
    except AppError as exc:
        return _flash_redirect("/admin/newsletter", err=exc.message)
    return _flash_redirect("/admin/newsletter", msg=f"Subscriber marked {status}.")


@router.get("/newsletter/export", response_model=None)
def admin_newsletter_export(
    request: Request,
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user)
    if guard is not None:
        return guard
    csv_data = AdminCMSService(db).export_subscribers_csv(status=status or None)
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="newsletter-subscribers.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


# --- ADM11 External Journal Reference Links ---
@router.get("/journals", response_model=None)
def admin_journals_index(
    request: Request,
    edit: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user, permission="journals.manage")
    if guard is not None:
        return guard
    svc = AdminCMSService(db)
    editing = svc.get_journal(edit) if edit else None
    return render_template(
        request,
        "admin/journals.html",
        {
            "journals": svc.list_journals(),
            "editing": editing,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/journals/{journal_id}", response_model=None)
def admin_journal_update(
    journal_id: int,
    request: Request,
    name: str = Form(default=""),
    description: str = Form(default=""),
    home_url: str = Form(default=""),
    about_url: str = Form(default=""),
    submission_url: str = Form(default=""),
    author_guidelines_url: str = Form(default=""),
    peer_review_url: str = Form(default=""),
    current_issue_url: str = Form(default=""),
    archive_url: str = Form(default=""),
    editorial_board_url: str = Form(default=""),
    is_featured: str = Form(default=""),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user, permission="journals.manage")
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminCMSService(db).update_journal(
            user,
            journal_id,
            name=name,
            description=description,
            home_url=home_url,
            about_url=about_url,
            submission_url=submission_url,
            author_guidelines_url=author_guidelines_url,
            peer_review_url=peer_review_url,
            current_issue_url=current_issue_url,
            archive_url=archive_url,
            editorial_board_url=editorial_board_url,
            is_featured=is_featured.lower() in ("1", "true", "on", "yes"),
            is_active=is_active.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return _flash_redirect(f"/admin/journals?edit={journal_id}", err=exc.message)
    return _flash_redirect("/admin/journals", msg="Journal reference links updated.")


# --- ADM22 Manual Payment Records (No Gateway) ---
@router.get("/payments", response_model=None)
def admin_payments_index(
    request: Request,
    status: str = "",
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user, permission="payments.verify")
    if guard is not None:
        return guard
    payments = PaymentService(db).list_records(status=status or None)
    return render_template(
        request,
        "admin/payments.html",
        {
            "payments": payments,
            "selected_status": status,
            "statuses": VALID_PAYMENT_STATUSES,
            "payable_types": VALID_PAYABLE_TYPES,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/payments", response_model=None)
def admin_payment_create(
    request: Request,
    payable_type: str = Form(default="application"),
    payable_id: str = Form(default=""),
    amount: str = Form(default=""),
    currency: str = Form(default="INR"),
    status: str = Form(default="pending"),
    payment_method_note: str = Form(default=""),
    reference_note: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user, permission="payments.verify")
    if guard is not None:
        return guard
    assert user is not None
    from decimal import Decimal, InvalidOperation

    try:
        pid = int(payable_id.strip())
        dec_amount = Decimal(amount.strip())
        PaymentService(db).create_record(
            user_id=None,
            payable_type=payable_type,
            payable_id=pid,
            amount=dec_amount,
            currency=currency,
            status=status,
            payment_method_note=payment_method_note,
            reference_note=reference_note,
            actor=user,
        )
    except (InvalidOperation, ValueError):
        return _flash_redirect("/admin/payments", err="Enter valid numeric ID and amount.")
    except AppError as exc:
        return _flash_redirect("/admin/payments", err=exc.message)
    return _flash_redirect("/admin/payments", msg="Manual payment record saved.")


@router.post("/payments/{payment_id}/status", response_model=None)
def admin_payment_status_update(
    payment_id: int,
    request: Request,
    status: str = Form(default="pending"),
    reference_note: str = Form(default=""),
    payment_method_note: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user, permission="payments.verify")
    if guard is not None:
        return guard
    assert user is not None
    try:
        PaymentService(db).update_status(
            payment_id,
            status=status,
            actor=user,
            payment_method_note=payment_method_note,
            reference_note=reference_note,
        )
    except AppError as exc:
        return _flash_redirect("/admin/payments", err=exc.message)
    return _flash_redirect("/admin/payments", msg=f"Payment marked {status}.")


@router.get("/payments/export", response_model=None)
def admin_payments_export(
    request: Request,
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_admin_access(request, user, permission="payments.verify")
    if guard is not None:
        return guard
    payments = PaymentService(db).list_records(status=status or None)
    rows = [
        [
            p.reference_no,
            p.payable_type,
            p.payable_id,
            str(p.amount),
            p.currency,
            p.status,
            p.payment_method_note,
            p.reference_note,
        ]
        for p in payments
    ]
    return build_csv_response(
        [
            "reference_no",
            "payable_type",
            "payable_id",
            "amount",
            "currency",
            "status",
            "method",
            "note",
        ],
        rows,
        filename="payment-records.csv",
    )
