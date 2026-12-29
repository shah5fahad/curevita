"""Business logic for Curevita Shop (P15, ADM19)."""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.identity import User
from app.models.shop import Product, ProductCategory
from app.services.admin_crud import PaginatedResult, apply_search, paginate_query
from app.services.audit_service import AuditService

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str, fallback: str = "item") -> str:
    return _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")[:170] or fallback


def _safe_http_url(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
        raise BadRequestError("URL must start with https:// or http://.")
    return cleaned[:500]


def parse_marketplace_links(raw: str | list[dict[str, Any]]) -> list[dict[str, str]]:
    """Parse marketplace links from JSON list or textarea lines (`Label | https://...`)."""
    parsed: list[dict[str, str]] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()[:80]
            url = _safe_http_url(str(item.get("url") or ""))
            if url:
                parsed.append({"label": label or "Buy Now", "url": url})
        return parsed

    for line in (raw or "").splitlines():
        cleaned = line.strip()
        if not cleaned:
            continue
        if "|" in cleaned:
            label_part, url_part = cleaned.split("|", 1)
            label = label_part.strip()[:80] or "Buy Now"
            url = _safe_http_url(url_part)
        else:
            label = "Buy Now"
            url = _safe_http_url(cleaned)
        if url:
            parsed.append({"label": label, "url": url})
    return parsed


def format_marketplace_links_text(links: list[dict[str, Any]] | None) -> str:
    """Serialize marketplace links JSON back to editable `Label | URL` lines."""
    lines: list[str] = []
    for item in links or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        label = str(item.get("label") or "Buy Now").strip()
        lines.append(f"{label} | {url}")
    return "\n".join(lines)


class ShopService:
    """Catalog discovery, recommendations, and admin product/category management."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    # --- Categories ---
    def list_categories(self, *, active_only: bool = True) -> list[ProductCategory]:
        stmt = select(ProductCategory)
        if active_only:
            stmt = stmt.where(ProductCategory.is_active.is_(True))
        stmt = stmt.order_by(ProductCategory.sort_order.asc(), ProductCategory.name.asc())
        return list(self.db.scalars(stmt).all())

    def get_category(self, cat_id: int) -> ProductCategory:
        row = self.db.scalar(select(ProductCategory).where(ProductCategory.id == cat_id))
        if row is None:
            raise NotFoundError("Product category not found.")
        return row

    def save_category(
        self,
        actor: User,
        *,
        cat_id: int | None = None,
        name: str,
        slug: str = "",
        description: str = "",
        sort_order: int = 0,
        is_active: bool = True,
    ) -> ProductCategory:
        clean_name = (name or "").strip()
        if len(clean_name) < 2:
            raise BadRequestError("Category name must be at least 2 characters.")
        clean_slug = _slugify(slug or clean_name, fallback="category")[:120]

        dup = select(ProductCategory).where(ProductCategory.slug == clean_slug)
        if cat_id is not None:
            dup = dup.where(ProductCategory.id != cat_id)
        if self.db.scalar(dup) is not None:
            raise ConflictError(f"A category with slug '{clean_slug}' already exists.")

        if cat_id is None:
            row = ProductCategory(
                slug=clean_slug,
                name=clean_name[:140],
                description=(description or "").strip()[:400],
                sort_order=sort_order,
                is_active=is_active,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.shop_category.create"
        else:
            row = self.get_category(cat_id)
            row.slug = clean_slug
            row.name = clean_name[:140]
            row.description = (description or "").strip()[:400]
            row.sort_order = sort_order
            row.is_active = is_active
            action = "admin.shop_category.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="product_category",
            entity_id=row.id,
            change_summary={"slug": row.slug, "is_active": row.is_active},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_category(self, actor: User, cat_id: int) -> None:
        row = self.get_category(cat_id)
        self.audit.record(
            action="admin.shop_category.delete",
            actor=actor,
            entity_type="product_category",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.delete(row)
        self.db.commit()

    # --- Products ---
    def list_products(
        self,
        *,
        category_slug: str = "",
        q: str = "",
        featured_only: bool = False,
        include_inactive: bool = False,
        active_filter: str = "",
        page: int = 1,
        per_page: int = 12,
    ) -> PaginatedResult:
        stmt = (
            select(Product)
            .options(selectinload(Product.category))
            .where(Product.deleted_at.is_(None))
        )
        if not include_inactive or active_filter == "active":
            stmt = stmt.where(Product.is_active.is_(True))
        elif active_filter == "hidden":
            stmt = stmt.where(Product.is_active.is_(False))

        if category_slug and category_slug.strip():
            cat = self.db.scalar(
                select(ProductCategory).where(ProductCategory.slug == category_slug.strip().lower())
            )
            if cat is None:
                return PaginatedResult(items=[], total=0, page=1, per_page=per_page)
            stmt = stmt.where(Product.category_id == cat.id)

        if featured_only:
            stmt = stmt.where(Product.is_featured.is_(True))

        stmt = apply_search(stmt, q, (Product.title, Product.description))
        stmt = stmt.order_by(Product.is_featured.desc(), Product.id.desc())
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def get_product_by_slug(self, slug: str, *, public_only: bool = True) -> Product:
        stmt = (
            select(Product)
            .options(selectinload(Product.category))
            .where(Product.slug == slug.strip().lower(), Product.deleted_at.is_(None))
        )
        if public_only:
            stmt = stmt.where(Product.is_active.is_(True))
        row = self.db.scalar(stmt)
        if row is None:
            raise NotFoundError("Product not found.")
        return row

    def get_product_by_id(self, prod_id: int) -> Product:
        row = self.db.scalar(
            select(Product)
            .options(selectinload(Product.category))
            .where(Product.id == prod_id, Product.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Product not found.")
        return row

    def get_recommendations(self, product: Product, *, limit: int = 4) -> list[Product]:
        """Return related active products (same category first, then featured/recent)."""
        results: list[Product] = []
        seen: set[int] = {product.id}

        if product.category_id is not None:
            same_cat = self.db.scalars(
                select(Product)
                .options(selectinload(Product.category))
                .where(
                    Product.deleted_at.is_(None),
                    Product.is_active.is_(True),
                    Product.category_id == product.category_id,
                    Product.id != product.id,
                )
                .order_by(Product.is_featured.desc(), Product.id.desc())
                .limit(limit)
            ).all()
            for item in same_cat:
                results.append(item)
                seen.add(item.id)

        remaining = limit - len(results)
        if remaining > 0:
            fallback = self.db.scalars(
                select(Product)
                .options(selectinload(Product.category))
                .where(
                    Product.deleted_at.is_(None),
                    Product.is_active.is_(True),
                    Product.id.notin_(seen),
                )
                .order_by(Product.is_featured.desc(), Product.id.desc())
                .limit(remaining)
            ).all()
            results.extend(fallback)

        return results

    def save_product(
        self,
        actor: User,
        *,
        prod_id: int | None = None,
        category_id: int | None = None,
        title: str,
        slug: str = "",
        description: str = "",
        price_display: str = "",
        image_url: str = "",
        marketplace_links: str | list[dict[str, Any]] = "",
        is_featured: bool = False,
        is_active: bool = True,
    ) -> Product:
        clean_title = (title or "").strip()
        if len(clean_title) < 2:
            raise BadRequestError("Product title must be at least 2 characters.")
        clean_slug = _slugify(slug or clean_title, fallback="product")
        safe_image = _safe_http_url(image_url)
        links = parse_marketplace_links(marketplace_links)

        dup = select(Product).where(Product.slug == clean_slug)
        if prod_id is not None:
            dup = dup.where(Product.id != prod_id)
        if self.db.scalar(dup) is not None:
            raise ConflictError(f"A product with slug '{clean_slug}' already exists.")

        resolved_cat_id: int | None = None
        if category_id is not None:
            cat = self.db.scalar(select(ProductCategory).where(ProductCategory.id == category_id))
            if cat is None:
                raise BadRequestError("Selected product category was not found.")
            resolved_cat_id = cat.id

        if prod_id is None:
            row = Product(
                category_id=resolved_cat_id,
                slug=clean_slug,
                title=clean_title[:220],
                description=(description or "").strip(),
                price_display=(price_display or "").strip()[:80],
                image_url=safe_image,
                marketplace_links_json=links,
                is_featured=is_featured,
                is_active=is_active,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.shop_product.create"
        else:
            row = self.get_product_by_id(prod_id)
            row.category_id = resolved_cat_id
            row.slug = clean_slug
            row.title = clean_title[:220]
            row.description = (description or "").strip()
            row.price_display = (price_display or "").strip()[:80]
            row.image_url = safe_image
            row.marketplace_links_json = links
            row.is_featured = is_featured
            row.is_active = is_active
            action = "admin.shop_product.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="product",
            entity_id=row.id,
            change_summary={"slug": row.slug, "is_active": row.is_active},
            commit=False,
        )
        self.db.commit()
        return self.get_product_by_id(row.id)

    def delete_product(self, actor: User, prod_id: int) -> None:
        row = self.get_product_by_id(prod_id)
        row.soft_delete()
        self.audit.record(
            action="admin.shop_product.delete",
            actor=actor,
            entity_type="product",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()

    # --- Serializers ---
    @staticmethod
    def serialize_category(c: ProductCategory) -> dict[str, Any]:
        return {
            "id": c.id,
            "slug": c.slug,
            "name": c.name,
            "description": c.description,
            "sort_order": c.sort_order,
            "is_active": c.is_active,
        }

    @staticmethod
    def serialize_product(p: Product) -> dict[str, Any]:
        return {
            "id": p.id,
            "slug": p.slug,
            "title": p.title,
            "description": p.description,
            "price_display": p.price_display,
            "image_url": p.image_url,
            "category": (
                {"id": p.category.id, "slug": p.category.slug, "name": p.category.name}
                if p.category
                else None
            ),
            "marketplace_links": p.marketplace_links_json or [],
            "is_featured": p.is_featured,
            "is_active": p.is_active,
        }
