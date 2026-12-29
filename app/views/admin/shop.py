"""Admin HTML views for ADM19 Curevita Shop management (cms.manage)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_crud import build_csv_response, flash_redirect
from app.services.shop_service import ShopService, format_marketplace_links_text

router = APIRouter(prefix="/admin/shop", tags=["admin-shop"])


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "cms.manage" in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to manage Curevita Shop.")


def _to_int(raw: str, default: int = 0) -> int:
    try:
        return int(raw.strip())
    except (ValueError, AttributeError):
        return default


def _to_bool(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "on", "yes")


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_shop_index(
    request: Request,
    q: str = "",
    category: str = "",
    status: str = "",
    edit_cat: int | None = None,
    edit_prod: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    svc = ShopService(db)
    categories = svc.list_categories(active_only=False)
    products = svc.list_products(
        category_slug=category,
        q=q,
        include_inactive=True,
        active_filter=status,
        page=1,
        per_page=100,
    ).items

    editing_cat = None
    if edit_cat is not None:
        try:
            editing_cat = svc.get_category(edit_cat)
        except AppError:
            editing_cat = None

    editing_prod = None
    editing_links_text = ""
    if edit_prod is not None:
        try:
            editing_prod = svc.get_product_by_id(edit_prod)
            editing_links_text = format_marketplace_links_text(editing_prod.marketplace_links_json)
        except AppError:
            editing_prod = None

    return render_template(
        request,
        "admin/shop.html",
        {
            "categories": categories,
            "category_options": [{"value": c.slug, "label": c.name} for c in categories],
            "products": products,
            "editing_cat": editing_cat,
            "editing_prod": editing_prod,
            "editing_links_text": editing_links_text,
            "filter_q": q.strip(),
            "selected_category": category.strip().lower(),
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/categories", response_model=None)
def admin_shop_category_save(
    request: Request,
    cat_id: str = Form(default=""),
    name: str = Form(default=""),
    slug: str = Form(default=""),
    description: str = Form(default=""),
    sort_order: str = Form(default="0"),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(cat_id) if cat_id.strip().isdigit() else None
        ShopService(db).save_category(
            user,
            cat_id=parsed_id,
            name=name,
            slug=slug,
            description=description,
            sort_order=_to_int(sort_order, 0),
            is_active=_to_bool(is_active),
        )
    except AppError as exc:
        return flash_redirect("/admin/shop", err=exc.message)
    return flash_redirect("/admin/shop", msg="Product category saved.")


@router.post("/categories/{cat_id}/delete", response_model=None)
def admin_shop_category_delete(
    cat_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        ShopService(db).delete_category(user, cat_id)
    except AppError as exc:
        return flash_redirect("/admin/shop", err=exc.message)
    return flash_redirect("/admin/shop", msg="Product category deleted.")


@router.post("/products", response_model=None)
def admin_shop_product_save(
    request: Request,
    prod_id: str = Form(default=""),
    category_id: str = Form(default=""),
    title: str = Form(default=""),
    slug: str = Form(default=""),
    description: str = Form(default=""),
    price_display: str = Form(default=""),
    image_url: str = Form(default=""),
    marketplace_links: str = Form(default=""),
    is_featured: str = Form(default=""),
    is_active: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        parsed_id = int(prod_id) if prod_id.strip().isdigit() else None
        parsed_cat = int(category_id) if category_id.strip().isdigit() else None
        ShopService(db).save_product(
            user,
            prod_id=parsed_id,
            category_id=parsed_cat,
            title=title,
            slug=slug,
            description=description,
            price_display=price_display,
            image_url=image_url,
            marketplace_links=marketplace_links,
            is_featured=_to_bool(is_featured),
            is_active=_to_bool(is_active),
        )
    except AppError as exc:
        return flash_redirect("/admin/shop", err=exc.message)
    return flash_redirect("/admin/shop", msg="Product saved.")


@router.post("/products/{prod_id}/delete", response_model=None)
def admin_shop_product_delete(
    prod_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    try:
        ShopService(db).delete_product(user, prod_id)
    except AppError as exc:
        return flash_redirect("/admin/shop", err=exc.message)
    return flash_redirect("/admin/shop", msg="Product deleted.")


@router.get("/products/export", response_model=None)
def admin_shop_products_export(
    request: Request,
    category: str = "",
    q: str = "",
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    items = (
        ShopService(db)
        .list_products(
            category_slug=category,
            q=q,
            include_inactive=True,
            active_filter=status,
            page=1,
            per_page=100,
        )
        .items
    )
    rows = [
        [
            p.slug,
            p.title,
            p.category.name if p.category else "",
            p.price_display,
            "Yes" if p.is_featured else "No",
            "Active" if p.is_active else "Hidden",
            "; ".join(
                f"{lnk.get('label', 'Link')}: {lnk.get('url', '')}"
                for lnk in (p.marketplace_links_json or [])
            ),
        ]
        for p in items
    ]
    return build_csv_response(
        ["Slug", "Title", "Category", "Price Display", "Featured", "Status", "Marketplace Links"],
        rows,
        filename="curevita-shop-products.csv",
    )
