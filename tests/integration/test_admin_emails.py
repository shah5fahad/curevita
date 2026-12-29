"""Integration tests for Phase 6 Content: ADM05, ADM06, ADM18, ADM24 & ADM23."""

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
from app.models.cms import Banner, ContactMessage, NewsItem
from app.models.cms import Testimonial as TestimonialModel
from app.models.identity import Role, User
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_content_full.db"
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
        admin_role = db.scalar(select(Role).where(Role.name == "admin"))
        assert editor_role is not None and admin_role is not None

        db.add_all(
            [
                User(
                    email="editor@example.org",
                    full_name="Editor User",
                    password_hash=hash_password("EditorPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[editor_role],
                ),
                User(
                    email="admin@example.org",
                    full_name="Admin User",
                    password_hash=hash_password("AdminPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[admin_role],
                ),
            ]
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm-content-secret-key-32-chars!!!",
        session_cookie_secure=False,
        upload_dir=str(tmp_path / "uploads"),
        log_dir=str(tmp_path / "logs"),
    )
    app = create_app(
        cfg,
        rate_limiter=InMemoryRateLimiter(default_limit=500),
        enable_trusted_hosts=False,
    )
    sent_emails: list[tuple[str, str, str, str]] = []
    app.state.email_transport = lambda to, subj, txt, html: sent_emails.append(
        (to, subj, txt, html)
    )

    def override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return app, engine, session_factory, sent_emails


def _login(client: TestClient, email: str, password: str) -> str:
    client.get("/admin/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME, "")
    resp = client.post(
        "/api/v1/admin/auth/login",
        headers={"X-CSRF-Token": csrf},
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return client.cookies.get(CSRF_COOKIE_NAME, "")


def test_adm23_emails_rbac_preview_test_send_and_settings(tmp_path: Path) -> None:
    app, engine, _sf, sent = _setup(tmp_path)
    try:
        # Editor is denied ADM23 (admin / super_admin only)
        ed = TestClient(app)
        _login(ed, "editor@example.org", "EditorPass!123")
        assert ed.get("/admin/emails").status_code == 403
        assert ed.get("/api/v1/admin/email-templates").status_code == 403

        adm = TestClient(app)
        csrf = _login(adm, "admin@example.org", "AdminPass!123")

        # List seeded templates
        listing = adm.get("/api/v1/admin/email-templates")
        assert listing.status_code == 200
        assert len(listing.json()["data"]["templates"]) >= 4

        # Create template with CR/LF in subject and XSS in HTML
        created = adm.post(
            "/api/v1/admin/email-templates",
            headers={"X-CSRF-Token": csrf},
            json={
                "code": "event_reminder_test",
                "name": "Event Reminder",
                "subject": "Reminder\r\nBcc:evil@example.com for {{ full_name }}",
                "body_text": "Hi {{ full_name }}",
                "body_html": "<p>Hi {{ full_name }}</p><script>alert(1)</script>",
                "variables": ["full_name"],
                "is_active": True,
            },
        )
        assert created.status_code == 200
        tpl_id = created.json()["data"]["id"]
        assert "\r" not in created.json()["data"]["subject"]
        assert "\n" not in created.json()["data"]["subject"]
        assert "<script>" not in created.json()["data"]["body_html"]

        # Invalid Jinja2 syntax rejected cleanly with 400
        bad_syntax = adm.post(
            "/api/v1/admin/email-templates",
            headers={"X-CSRF-Token": csrf},
            json={
                "code": "broken_tpl",
                "name": "Broken",
                "subject": "Hello {{ unclosed",
            },
        )
        assert bad_syntax.status_code == 400

        # Safe preview + test send
        prev = adm.get(f"/api/v1/admin/email-templates/{tpl_id}/preview")
        assert prev.status_code == 200
        assert "Dr. Asha Mehta" in prev.json()["data"]["subject"]

        test_send = adm.post(
            f"/api/v1/admin/email-templates/{tpl_id}/test-send",
            headers={"X-CSRF-Token": csrf},
            json={"recipient_email": "qa@example.org"},
        )
        assert test_send.status_code == 200
        assert len(sent) == 1
        assert sent[0][0] == "qa@example.org"
        assert "[TEST]" in sent[0][1]

        # Reject header injection in recipient_email
        inj = adm.post(
            f"/api/v1/admin/email-templates/{tpl_id}/test-send",
            headers={"X-CSRF-Token": csrf},
            json={"recipient_email": "qa@example.org\r\nBcc:evil@example.com"},
        )
        assert inj.status_code == 400

        # Notification settings save & HTML render
        ns_resp = adm.patch(
            "/api/v1/admin/email-templates/settings",
            headers={"X-CSRF-Token": csrf},
            json={
                "notifications_email_enabled": True,
                "notifications_admin_alert_email": "alerts@curevita.org",
                "notifications_contact_alerts": True,
                "notifications_enquiry_alerts": False,
                "notifications_payment_alerts": True,
            },
        )
        assert ns_resp.status_code == 200
        assert ns_resp.json()["data"]["notifications_enquiry_alerts"] is False

        html = adm.get(f"/admin/emails?preview={tpl_id}")
        assert html.status_code == 200
        assert "alerts@curevita.org" in html.text
        assert "Safe Preview" in html.text
    finally:
        engine.dispose()


def test_adm05_adm06_adm18_adm24_upgrades_and_exports(tmp_path: Path) -> None:
    app, engine, session_factory, _sent = _setup(tmp_path)
    try:
        ed = TestClient(app)
        csrf = _login(ed, "editor@example.org", "EditorPass!123")

        # ADM05 banner with schedule + invalid schedule rejected
        bad_b = ed.post(
            "/admin/banners",
            data={
                "_csrf_token": csrf,
                "title": "Bad Schedule",
                "starts_at": "2026-12-30T10:00",
                "ends_at": "2026-12-20T10:00",
                "is_active": "1",
            },
            follow_redirects=False,
        )
        assert bad_b.status_code == 303
        assert "err=" in bad_b.headers["location"]

        ed.post(
            "/admin/banners",
            data={
                "_csrf_token": csrf,
                "title": "Scheduled Conference Banner",
                "starts_at": "2026-12-01T09:00",
                "ends_at": "2026-12-31T23:59",
                "is_active": "1",
            },
            follow_redirects=False,
        )
        assert "Scheduled Conference Banner" in ed.get("/admin/banners?q=Conference").text
        assert "Scheduled Conference Banner" in ed.get("/admin/banners/export").text

        # ADM06 news feature toggle + search + export
        ed.post(
            "/admin/news",
            data={
                "_csrf_token": csrf,
                "title": "Nano Robotics Symposium",
                "status": "published",
            },
            follow_redirects=False,
        )
        with session_factory() as db:
            n_row = db.scalar(select(NewsItem).where(NewsItem.title == "Nano Robotics Symposium"))
            assert n_row is not None
            n_id = n_row.id
        ed.post(f"/admin/news/{n_id}/feature", data={"_csrf_token": csrf}, follow_redirects=False)
        assert "Featured" in ed.get("/admin/news?q=Robotics").text
        assert "Nano Robotics Symposium" in ed.get("/admin/news/export").text

        # ADM18 testimonial feature toggle + search + export
        ed.post(
            "/admin/testimonials",
            data={
                "_csrf_token": csrf,
                "name": "Dr. Priya Kapoor",
                "quote": "Outstanding editorial and research publication experience.",
                "status": "approved",
            },
            follow_redirects=False,
        )
        with session_factory() as db:
            t_row = db.scalar(
                select(TestimonialModel).where(TestimonialModel.name == "Dr. Priya Kapoor")
            )
            assert t_row is not None
            t_id = t_row.id
        ed.post(
            f"/admin/testimonials/{t_id}/feature",
            data={"_csrf_token": csrf},
            follow_redirects=False,
        )
        assert "Featured" in ed.get("/admin/testimonials?q=Kapoor").text
        assert "Dr. Priya Kapoor" in ed.get("/admin/testimonials/export").text

        # ADM24 contact search + export
        with session_factory() as db:
            db.add(
                ContactMessage(
                    full_name="=Evil Contact",
                    email="contact@example.org",
                    subject="Bulk Lab Quote",
                    message="Need quotation for 20 samples.",
                    status="new",
                )
            )
            db.commit()
            assert db.query(Banner).count() >= 1

        assert "Bulk Lab Quote" in ed.get("/admin/contact?q=Lab+Quote").text
        contact_csv = ed.get("/admin/contact/export")
        assert contact_csv.status_code == 200
        assert "'=Evil Contact" in contact_csv.text
    finally:
        engine.dispose()
