"""Integration tests for Phase 7 Curevita Shop (P15, ADM19)."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import create_db_engine, get_db
from app.core.middleware import CSRF_COOKIE_NAME, InMemoryRateLimiter
from app.core.security import hash_password
from app.main import create_app
from app.models.identity import Role, User
from app.models.shop import Product, ProductCategory
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "curevita_shop.db"
    db_url = f"sqlite:///{db_file}"
    root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    alembic_cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    with sf() as db:
        first_seed = run_seed(db)
        assert first_seed["shop_categories_created"] >= 3
        assert first_seed["shop_products_created"] >= 4
        # Idempotency
        second_seed = run_seed(db)
        assert second_seed["shop_categories_created"] == 0
        assert second_seed["shop_products_created"] == 0

        user_role = db.scalar(select(Role).where(Role.name == "user"))
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        assert user_role is not None and editor_role is not None
        db.add_all(
            [
                User(
                    email="shopper@example.org",
                    full_name="Shop User",
                    password_hash=hash_password("ShopperPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[user_role],
                ),
                User(
                    email="shopeditor@example.org",
                    full_name="Shop Editor",
                    password_hash=hash_password("EditorPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[editor_role],
                ),
            ]
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-shop-secret-key-at-least-32-chars!!!",
        session_cookie_secure=False,
        upload_dir=str(tmp_path / "uploads"),
        log_dir=str(tmp_path / "logs"),
    )
    app = create_app(
        cfg,
        rate_limiter=InMemoryRateLimiter(default_limit=500),
        enable_trusted_hosts=False,
    )

    def override_get_db():
        with sf() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return app, engine, sf


def _login(client: TestClient, path: str, email: str, password: str) -> str:
    client.get("/auth/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME, "")
    resp = client.post(
        path,
        headers={"X-CSRF-Token": csrf},
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return client.cookies.get(CSRF_COOKIE_NAME, "")


def test_public_shop_pages_api_and_recommendations(tmp_path: Path) -> None:
    app, engine, _ = _setup(tmp_path)
    try:
        client = TestClient(app)

        listing = client.get("/shop")
        assert listing.status_code == 200
        assert "GLP Hardbound Laboratory Notebook" in listing.text

        filtered = client.get("/shop?category=research-kits&q=Pipette")
        assert filtered.status_code == 200
        assert "Pipette Calibration Log" in filtered.text
        assert "Applied Research Methodology Handbook" not in filtered.text

        featured = client.get("/shop?featured=1")
        assert featured.status_code == 200
        assert "GLP Hardbound Laboratory Notebook" in featured.text

        detail = client.get("/shop/glp-lab-record-notebook")
        assert detail.status_code == 200
        assert 'rel="noopener noreferrer"' in detail.text
        assert "Amazon" in detail.text
        assert "Recommended Products" in detail.text
        assert "Pipette Calibration Log" in detail.text

        # Public JSON API checks
        cats_api = client.get("/api/v1/shop/categories")
        assert cats_api.status_code == 200
        assert len(cats_api.json()["data"]) >= 3

        prods_api = client.get("/api/v1/shop/products?category=research-kits&featured=true")
        assert prods_api.status_code == 200
        assert prods_api.json()["meta"]["total"] == 1

        prod_detail_api = client.get("/api/v1/shop/products/glp-lab-record-notebook")
        assert prod_detail_api.status_code == 200
        assert len(prod_detail_api.json()["data"]["marketplace_links"]) == 2

        recs_api = client.get("/api/v1/shop/products/glp-lab-record-notebook/recommendations")
        assert recs_api.status_code == 200
        rec_slugs = [r["slug"] for r in recs_api.json()["data"]]
        assert "glp-lab-record-notebook" not in rec_slugs
        assert "pipette-calibration-log-kit" in rec_slugs
    finally:
        engine.dispose()


def test_admin_shop_rbac_crud_url_validation_and_export(tmp_path: Path) -> None:
    app, engine, sf = _setup(tmp_path)
    try:
        usr = TestClient(app)
        _login(usr, "/api/v1/auth/login", "shopper@example.org", "ShopperPass!123")
        assert usr.get("/admin/shop").status_code == 403

        ed = TestClient(app)
        csrf = _login(ed, "/api/v1/admin/auth/login", "shopeditor@example.org", "EditorPass!123")

        admin_get = ed.get("/admin/shop")
        assert admin_get.status_code == 200
        assert "Research Kits &amp; Consumables" in admin_get.text

        # Create category
        cat_resp = ed.post(
            "/admin/shop/categories",
            data={
                "_csrf_token": csrf,
                "name": "Lab Apparel",
                "description": "Coats and safety eyewear",
                "sort_order": "4",
                "is_active": "on",
            },
            follow_redirects=False,
        )
        assert cat_resp.status_code in (302, 303)
        with sf() as db:
            cat = db.scalar(select(ProductCategory).where(ProductCategory.slug == "lab-apparel"))
            assert cat is not None
            cat_id = cat.id

        # Reject unsafe javascript: marketplace link
        bad_prod = ed.post(
            "/admin/shop/products",
            data={
                "_csrf_token": csrf,
                "category_id": str(cat_id),
                "title": "Unsafe Link Product",
                "marketplace_links": "Evil | javascript:alert(1)",
                "is_active": "on",
            },
            follow_redirects=False,
        )
        assert bad_prod.status_code in (302, 303)
        assert "err=" in bad_prod.headers["location"]

        # Create valid product with formula-like title to test CSV sanitization
        prod_resp = ed.post(
            "/admin/shop/products",
            data={
                "_csrf_token": csrf,
                "category_id": str(cat_id),
                "title": "=Lab Coat Pro",
                "slug": "lab-coat-pro",
                "price_display": "INR 999",
                "description": "Cotton-poly laboratory coat.",
                "marketplace_links": (
                    "Amazon | https://example.org/coat\nDirect | https://example.org/coat-direct"
                ),
                "is_featured": "on",
                "is_active": "on",
            },
            follow_redirects=False,
        )
        assert prod_resp.status_code in (302, 303)
        assert "msg=" in prod_resp.headers["location"]

        # Visible publicly
        pub = ed.get("/shop/lab-coat-pro")
        assert pub.status_code == 200
        assert "INR 999" in pub.text
        assert "https://example.org/coat" in pub.text

        # Export CSV is formula-safe
        csv_resp = ed.get("/admin/shop/products/export")
        assert csv_resp.status_code == 200
        assert "'=Lab Coat Pro" in csv_resp.text

        # Update product to hidden -> no longer visible publicly
        with sf() as db:
            prod = db.scalar(select(Product).where(Product.slug == "lab-coat-pro"))
            assert prod is not None
            prod_id = prod.id
        hide_resp = ed.post(
            "/admin/shop/products",
            data={
                "_csrf_token": csrf,
                "prod_id": str(prod_id),
                "category_id": str(cat_id),
                "title": "=Lab Coat Pro",
                "slug": "lab-coat-pro",
                "price_display": "INR 999",
                "description": "Cotton-poly laboratory coat.",
                "marketplace_links": "Amazon | https://example.org/coat",
            },
            follow_redirects=False,
        )
        assert hide_resp.status_code in (302, 303)
        assert ed.get("/shop/lab-coat-pro").status_code == 404

        # Delete product & category
        assert ed.post(
            f"/admin/shop/products/{prod_id}/delete",
            data={"_csrf_token": csrf},
            follow_redirects=False,
        ).status_code in (302, 303)
        assert ed.post(
            f"/admin/shop/categories/{cat_id}/delete",
            data={"_csrf_token": csrf},
            follow_redirects=False,
        ).status_code in (302, 303)
    finally:
        engine.dispose()
