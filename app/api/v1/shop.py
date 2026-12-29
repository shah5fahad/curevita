"""Public JSON API endpoints for Curevita Shop (P15)."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.shop_service import ShopService

router = APIRouter(prefix="/api/v1/shop", tags=["curevita-shop-api"])


@router.get("/categories", summary="List active Curevita Shop product categories (P15)")
def list_shop_categories(db: Session = Depends(get_db)) -> dict[str, Any]:
    svc = ShopService(db)
    return {"data": [svc.serialize_category(c) for c in svc.list_categories(active_only=True)]}


@router.get("/products", summary="List active Curevita Shop products (P15)")
def list_shop_products(
    category: str = Query(default="", max_length=120),
    q: str = Query(default="", max_length=120),
    featured: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=12, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = ShopService(db)
    res = svc.list_products(
        category_slug=category,
        q=q,
        featured_only=featured,
        page=page,
        per_page=per_page,
    )
    return {
        "data": [svc.serialize_product(p) for p in res.items],
        "meta": {"total": res.total, "page": res.page, "total_pages": res.total_pages},
    }


@router.get("/products/{slug}", summary="Get Curevita Shop product details & marketplace links")
def get_shop_product(slug: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    svc = ShopService(db)
    return {"data": svc.serialize_product(svc.get_product_by_slug(slug, public_only=True))}


@router.get(
    "/products/{slug}/recommendations",
    summary="Get related product recommendations for a product",
)
def get_shop_recommendations(
    slug: str,
    limit: int = Query(default=4, ge=1, le=12),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = ShopService(db)
    product = svc.get_product_by_slug(slug, public_only=True)
    recs = svc.get_recommendations(product, limit=limit)
    return {"data": [svc.serialize_product(p) for p in recs]}
