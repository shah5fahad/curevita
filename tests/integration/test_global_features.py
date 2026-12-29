"""Integration tests for Phase 2 Global features: FTS5 search, newsletter, and Admin CMS."""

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
from app.models.cms import ContactMessage, NewsletterSubscriber
from app.models.identity import Role, User
from app.models.platform import AuditLog
from app.scripts.seed import run_seed
from app.services.search_service import sanitize_fts_query


def _setup(tmp_path: Path):
    db_file = tmp_path / "global_features.db"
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
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        user_role = db.scalar(select(Role).where(Role.name == "user"))
        assert editor_role is not None and user_role is not None

        editor = User(
            email="editor@curevita.test",
            full_name="CMS Editor",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        member = User(
            email="member@curevita.test",
            full_name="Regular Member",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        db.add_all([editor, member])
        db.add(
            ContactMessage(
                full_name="Dr. Test Sender",
                email="sender@example.org",
                subject="Partnership Inquiry",
                message="Hello Curevita team, testing inbox.",
                status="new",
            )
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="global-test-key-" + ("g" * 32),
        database_url=db_url,
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        session_cookie_secure=False,
    )
    app = create_app(
        cfg,
        rate_limiter=InMemoryRateLimiter(default_limit=500, rules=()),
        enable_trusted_hosts=False,
    )

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return app, engine, session_factory


def _login(client: TestClient, email: str, password: str, *, staff: bool = False) -> str:
    path = "/admin/login" if staff else "/auth/login"
    client.get(path)
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    resp = client.post(
        path,
        data={"_csrf_token": csrf, "email": email, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303), f"Login failed: {resp.status_code} {resp.text}"
    return client.cookies.get(CSRF_COOKIE_NAME) or csrf


def test_fts5_sanitize_query_strips_operators() -> None:
    assert sanitize_fts_query('bio* "OR" (NOT NEAR) chromatography^2') == (
        '"bio"* "chromatography"* "2"*'
    )
    assert sanitize_fts_query('AND OR NOT "***" ()') == ""


def test_global_search_and_newsletter_flows(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    client = TestClient(app)

    # FTS5 backfill includes seeded published news and open programs.
    api_resp = client.get("/api/v1/search?q=internship")
    assert api_resp.status_code == 200
    payload = api_resp.json()
    assert payload["meta"]["total"] >= 1
    assert any(item["entity_type"] == "program" for item in payload["data"])

    # Type filter narrows results cleanly.
    filtered = client.get("/api/v1/search?q=Curevita&type=news")
    assert filtered.status_code == 200
    assert all(item["entity_type"] == "news" for item in filtered.json()["data"])

    # Malicious FTS5 operator syntax does not crash.
    evil = client.get('/api/v1/search?q="foo"*+NEAR+(bar+NOT+baz)')
    assert evil.status_code == 200

    # HTML /search renders with noindex.
    html_resp = client.get("/search?q=internship")
    assert html_resp.status_code == 200
    assert "noindex" in html_resp.text
    assert "Programs &amp; Internships" in html_resp.text

    # Newsletter invalid email redirects cleanly with error indicator.
    client.get("/")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    bad_sub = client.post(
        "/newsletter/subscribe",
        data={"_csrf_token": csrf, "email": "not-an-email"},
        follow_redirects=False,
    )
    assert bad_sub.status_code == 303
    assert "newsletter_error=1" in bad_sub.headers["location"]

    # Subscribe and unsubscribe via API and HTML.
    sub_api = client.post(
        "/api/v1/newsletter/subscribe",
        json={"email": "reader@example.org"},
        headers={"X-CSRF-Token": csrf},
    )
    assert sub_api.status_code == 201
    assert sub_api.json()["data"]["status"] == "active"

    unsub_html = client.post(
        "/newsletter/unsubscribe",
        data={"_csrf_token": csrf, "email": "reader@example.org"},
    )
    assert unsub_html.status_code == 200
    assert "unsubscribed" in unsub_html.text.lower()

    with session_factory() as db:
        row = db.scalar(
            select(NewsletterSubscriber).where(NewsletterSubscriber.email == "reader@example.org")
        )
        assert row is not None
        assert row.status == "unsubscribed"

    # Reactivate via API then unsubscribe via API.
    client.post(
        "/api/v1/newsletter/subscribe",
        json={"email": "reader@example.org"},
        headers={"X-CSRF-Token": csrf},
    )
    unsub_api = client.post(
        "/api/v1/newsletter/unsubscribe",
        json={"email": "reader@example.org"},
        headers={"X-CSRF-Token": csrf},
    )
    assert unsub_api.status_code == 200
    assert unsub_api.json()["data"]["updated"] is True

    engine.dispose()


def test_admin_cms_rbac_crud_fts_sync_and_csv_export(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    anon = TestClient(app)

    # Anonymous access redirects to /admin/login.
    redir = anon.get("/admin/news", follow_redirects=False)
    assert redir.status_code == 303
    assert "/admin/login" in redir.headers["location"]

    # Regular member gets 403.
    member_client = TestClient(app)
    _login(member_client, "member@curevita.test", "StrongPass!123", staff=False)
    assert member_client.get("/admin").status_code == 403
    assert member_client.get("/admin/news").status_code == 403

    # Editor can access all basic CMS admin screens.
    admin = TestClient(app)
    csrf = _login(admin, "editor@curevita.test", "StrongPass!123", staff=True)

    for path in (
        "/admin",
        "/admin/content",
        "/admin/banners",
        "/admin/news",
        "/admin/testimonials",
        "/admin/contact",
        "/admin/newsletter",
    ):
        resp = admin.get(path)
        assert resp.status_code == 200, f"Failed {path}: {resp.status_code}"

    # Create a published CMS page.
    p_resp = admin.post(
        "/admin/content/pages",
        data={
            "_csrf_token": csrf,
            "title": "Privacy Policy",
            "slug": "privacy-policy",
            "summary": "Platform privacy details.",
            "body_html": "<p>Safe text</p><script>alert(1)</script>",
            "status": "published",
        },
        follow_redirects=False,
    )
    assert p_resp.status_code == 303
    page_api = anon.get("/api/v1/pages/privacy-policy")
    assert page_api.status_code == 200
    assert "<script>" not in page_api.json()["data"]["body_html"]

    # Create a banner.
    b_resp = admin.post(
        "/admin/banners",
        data={
            "_csrf_token": csrf,
            "title": "Annual Symposium Banner",
            "subtitle": "Register today",
            "cta_label": "Explore",
            "cta_url": "/events",
            "sort_order": "0",
            "is_active": "true",
        },
        follow_redirects=False,
    )
    assert b_resp.status_code == 303
    assert "Annual Symposium Banner" in anon.get("/").text
    assert "Annual Symposium Banner" in anon.get("/api/v1/banners").text

    # Create a published news item -> FTS5 trigger syncs it immediately.
    n_resp = admin.post(
        "/admin/news",
        data={
            "_csrf_token": csrf,
            "title": "Quantum Proteomics Grant 2026",
            "slug": "quantum-proteomics-grant-2026",
            "summary": "Unique call for quantum proteomics proposals.",
            "body_html": "<p>Details <script>alert(9)</script> here.</p>",
            "status": "published",
            "is_featured": "true",
        },
        follow_redirects=False,
    )
    assert n_resp.status_code == 303
    search_hit = anon.get("/api/v1/search?q=Quantum+Proteomics")
    assert search_hit.status_code == 200
    assert search_hit.json()["meta"]["total"] == 1
    assert "<script>" not in search_hit.text

    # Toggle that news item to draft -> FTS5 trigger removes it from index.
    news_id = search_hit.json()["data"][0]["entity_id"]
    admin.post(f"/admin/news/{news_id}/toggle", data={"_csrf_token": csrf}, follow_redirects=False)
    search_after_unpublish = anon.get("/api/v1/search?q=Quantum+Proteomics")
    assert search_after_unpublish.json()["meta"]["total"] == 0

    # Rebuild FTS5 index button works and keeps unpublished news excluded.
    reb = admin.post("/admin/search/rebuild", data={"_csrf_token": csrf}, follow_redirects=False)
    assert reb.status_code == 303
    assert anon.get("/api/v1/search?q=Quantum+Proteomics").json()["meta"]["total"] == 0

    # Create a pending testimonial then approve it.
    admin.post(
        "/admin/testimonials",
        data={
            "_csrf_token": csrf,
            "name": "Dr. Kavita Rao",
            "designation": "Professor",
            "organization": "Test University",
            "category": "research",
            "quote": "Outstanding editorial and laboratory support.",
            "status": "pending",
        },
        follow_redirects=False,
    )
    assert "Dr. Kavita Rao" not in anon.get("/testimonials").text
    with session_factory() as db:
        from app.models.cms import Testimonial

        t_row = db.scalar(select(Testimonial).where(Testimonial.name == "Dr. Kavita Rao"))
        assert t_row is not None
        t_id = t_row.id
    admin.post(
        f"/admin/testimonials/{t_id}/status",
        data={"_csrf_token": csrf, "status": "approved"},
        follow_redirects=False,
    )
    assert "Dr. Kavita Rao" in anon.get("/testimonials").text

    # Update contact message status & notes.
    with session_factory() as db:
        c_row = db.scalar(
            select(ContactMessage).where(ContactMessage.email == "sender@example.org")
        )
        assert c_row is not None
        c_id = c_row.id
    admin.post(
        f"/admin/contact/{c_id}",
        data={"_csrf_token": csrf, "status": "resolved", "notes": "Replied by email."},
        follow_redirects=False,
    )
    with session_factory() as db:
        c_after = db.get(ContactMessage, c_id)
        assert c_after is not None and c_after.status == "resolved"

    # CSV export includes subscriber and protects formula injection.
    with session_factory() as db:
        db.add(NewsletterSubscriber(email="=cmd@example.org", status="active"))
        db.commit()
    csv_resp = admin.get("/admin/newsletter/export")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "'=cmd@example.org" in csv_resp.text

    # Confirm audit log entries were recorded for admin CMS mutations.
    with session_factory() as db:
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert "cms.page.create" in actions
        assert "cms.news.create" in actions
        assert "cms.testimonial.status" in actions
        assert "cms.contact.update" in actions

    engine.dispose()
