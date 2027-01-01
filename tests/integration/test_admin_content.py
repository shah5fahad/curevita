"""Integration tests for Phase 6 ADM04 Content Management (pages, sections, menus, SEO)."""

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
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_content_adm04.db"
    db_url = f"sqlite:///{db_file}"
    root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    alembic_cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    with session_factory() as db:
        run_seed(db)
        user_role = db.scalar(select(Role).where(Role.name == "user"))
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        assert user_role is not None and editor_role is not None

        db.add_all(
            [
                User(
                    email="reader@example.org",
                    full_name="Reader User",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[user_role],
                ),
                User(
                    email="editor@example.org",
                    full_name="CMS Editor",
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
        secret_key="test-adm04-secret-key-at-least-32-chars!!",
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
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return app, engine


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


def test_adm04_rbac_pages_sections_menus_seo_and_export(tmp_path: Path) -> None:
    app, engine = _setup(tmp_path)
    try:
        user_client = TestClient(app)
        _login(user_client, "/api/v1/auth/login", "reader@example.org", "StrongPass!123")
        assert user_client.get("/admin/content").status_code == 403
        assert user_client.get("/api/v1/admin/pages").status_code == 403

        ed = TestClient(app)
        csrf = _login(ed, "/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123")

        # Create page via JSON API (XSS script stripped)
        created = ed.post(
            "/api/v1/admin/pages",
            headers={"X-CSRF-Token": csrf},
            json={
                "title": "Research Ethics",
                "slug": "research-ethics",
                "summary": "Ethics guidelines",
                "body_html": "<p>Approved policy</p><script>alert(1)</script>",
                "status": "draft",
            },
        )
        assert created.status_code == 200
        page_id = created.json()["data"]["id"]
        assert "<script>" not in created.json()["data"]["body_html"]

        # Search, filter & status transition via API
        draft_list = ed.get("/api/v1/admin/pages?q=Ethics&status=draft")
        assert draft_list.status_code == 200
        assert draft_list.json()["meta"]["total"] == 1

        pub = ed.patch(
            f"/api/v1/admin/pages/{page_id}/status",
            headers={"X-CSRF-Token": csrf},
            json={"status": "published"},
        )
        assert pub.status_code == 200
        assert pub.json()["data"]["status"] == "published"

        # Page Sections CRUD + HTML sanitization inside content_json
        sec = ed.post(
            f"/api/v1/admin/pages/{page_id}/sections",
            headers={"X-CSRF-Token": csrf},
            json={
                "section_key": "hero_block",
                "title": "Ethics Hero",
                "content_json": {"body_html": "<b>Hello</b><script>xss()</script>"},
                "sort_order": 1,
            },
        )
        assert sec.status_code == 200
        sec_id = sec.json()["data"]["id"]
        assert "<script>" not in sec.json()["data"]["content_json"]["body_html"]

        sec_page = ed.get(f"/admin/content/pages/{page_id}/sections")
        assert sec_page.status_code == 200
        assert "hero_block" in sec_page.text

        assert (
            ed.post(
                f"/admin/content/sections/{sec_id}/toggle",
                data={"_csrf_token": csrf},
                follow_redirects=False,
            ).status_code
            == 303
        )

        # Menu item add & update via API
        menus = ed.get("/api/v1/admin/menus").json()["data"]
        assert len(menus) >= 1
        menu_id = menus[0]["id"]
        mi = ed.post(
            f"/api/v1/admin/menus/{menu_id}/items",
            headers={"X-CSRF-Token": csrf},
            json={"label": "Ethics", "url": "/research-ethics", "sort_order": 99},
        )
        assert mi.status_code == 200
        item_id = mi.json()["data"]["id"]

        mi_upd = ed.patch(
            f"/api/v1/admin/menu-items/{item_id}",
            headers={"X-CSRF-Token": csrf},
            json={"label": "Research Ethics", "url": "/research-ethics", "sort_order": 50},
        )
        assert mi_upd.status_code == 200
        assert mi_upd.json()["data"]["label"] == "Research Ethics"

        # SEO metadata create & HTML page render
        seo_resp = ed.post(
            "/admin/content/seo",
            data={
                "_csrf_token": csrf,
                "path": "/research-ethics",
                "meta_title": "Research Ethics – Curevita",
                "meta_description": "Official research ethics policy.",
            },
            follow_redirects=False,
        )
        assert seo_resp.status_code == 303

        content_html = ed.get("/admin/content?q=Ethics&status=published")
        assert content_html.status_code == 200
        assert "Founder Photo (About Page)" in content_html.text
        assert "Research Ethics" in content_html.text
        assert "Research Ethics – Curevita" in content_html.text

        # Founder photo upload -> public serve -> rendered on /about -> remove
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfounder"
        upload_resp = ed.post(
            "/admin/content/founder-photo",
            data={"_csrf_token": csrf},
            files={"photo": ("founder.png", png_bytes, "image/png")},
            follow_redirects=False,
        )
        assert upload_resp.status_code == 303
        about_with_photo = ed.get("/about")
        assert about_with_photo.status_code == 200
        assert "/about/founder-photo/" in about_with_photo.text
        import re
        match = re.search(r"/about/founder-photo/(\d+)", about_with_photo.text)
        assert match is not None
        served = user_client.get(match.group(0))
        assert served.status_code == 200
        assert served.headers["x-content-type-options"] == "nosniff"
        assert "inline" in served.headers["content-disposition"]

        rm_resp = ed.post(
            "/admin/content/founder-photo",
            data={"_csrf_token": csrf, "remove_photo": "1"},
            follow_redirects=False,
        )
        assert rm_resp.status_code == 303
        assert "/about/founder-photo/" not in ed.get("/about").text

        # CSV export
        csv_resp = ed.get("/admin/content/pages/export?status=published")
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["content-type"]
        assert "research-ethics" in csv_resp.text

        # Clean deletes
        assert (
            ed.delete(
                f"/api/v1/admin/page-sections/{sec_id}", headers={"X-CSRF-Token": csrf}
            ).status_code
            == 200
        )
        assert (
            ed.delete(
                f"/api/v1/admin/menu-items/{item_id}", headers={"X-CSRF-Token": csrf}
            ).status_code
            == 200
        )
        assert (
            ed.delete(f"/api/v1/admin/pages/{page_id}", headers={"X-CSRF-Token": csrf}).status_code
            == 200
        )
    finally:
        engine.dispose()
