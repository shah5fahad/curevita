"""Public HTML views for Curevita Shop (P15)."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.templates import render_template
from app.services.shop_service import ShopService

router = APIRouter(prefix="/shop", tags=["curevita-shop"])


@router.get("", response_model=None)
@router.get("/", response_model=None)
def shop_list(
    request: Request,
    category: str = "",
    q: str = "",
    featured: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
) -> Response:
    svc = ShopService(db)
    is_featured = featured.strip().lower() in ("1", "true", "on", "yes")
    categories = svc.list_categories(active_only=True)
    paged = svc.list_products(
        category_slug=category,
        q=q,
        featured_only=is_featured,
        page=max(1, page),
        per_page=12,
    )
    featured_products = (
        svc.list_products(featured_only=True, page=1, per_page=4).items
        if not category and not q and not is_featured and page <= 1
        else []
    )
    return render_template(
        request,
        "public/shop/list.html",
        {
            "categories": categories,
            "products": paged.items,
            "featured_products": featured_products,
            "selected_category": category.strip().lower(),
            "filter_q": q.strip(),
            "filter_featured": is_featured,
            "page": paged.page,
            "total": paged.total,
            "total_pages": paged.total_pages,
        },
    )


@router.get("/{slug}", response_model=None)
def shop_detail(slug: str, request: Request, db: Session = Depends(get_db)) -> Response:
    svc = ShopService(db)
    product = svc.get_product_by_slug(slug, public_only=True)
    recommendations = svc.get_recommendations(product, limit=4)
    return render_template(
        request,
        "public/shop/detail.html",
        {
            "product": product,
            "recommendations": recommendations,
        },
    )
