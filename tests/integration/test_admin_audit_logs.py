"""Integration tests for Phase 6 ADM27 Audit Logs Viewer (read-only, super_admin only)."""

from datetime import UTC, datetime, timedelta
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
from app.models.platform import AuditLog
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_audit_adm27.db"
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
        admin_role = db.scalar(select(Role).where(Role.name == "admin"))
        super_role = db.scalar(select(Role).where(Role.name == "super_admin"))
        assert all((user_role, editor_role, admin_role, super_role))

        regular = User(
            email="user@example.org",
            full_name="Regular User",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        editor = User(
            email="editor@example.org",
            full_name="Editor User",
            password_hash=hash_password("EditorPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        admin = User(
            email="admin@example.org",
            full_name="Admin User",
            password_hash=hash_password("AdminPass!123"),
            is_active=True,
            email_verified=True,
            roles=[admin_role],
        )
        super_admin = User(
            email="super@example.org",
            full_name="Super Auditor",
            password_hash=hash_password("SuperPass!123"),
            is_active=True,
            email_verified=True,
            roles=[super_role],
        )
        db.add_all([regular, editor, admin, super_admin])
        db.flush()

        now = datetime.now(UTC)
        log_recent = AuditLog(
            actor_id=admin.id,
            actor_role="admin",
            action="payment.verify",
            entity_type="payment_record",
            entity_id=101,
            change_summary_json={"status": "paid", "api_key": "super-secret-value"},
            ip_address="203.0.113.10",
            user_agent="pytest-agent",
            request_id="req-audit-recent",
            created_at=now,
        )
        log_old = AuditLog(
            actor_id=super_admin.id,
            actor_role="super_admin",
            action="=formula.action",
            entity_type="user",
            entity_id=regular.id,
            change_summary_json={"password": "leak-attempt", "note": "old entry"},
            ip_address="198.51.100.7",
            request_id="req-audit-old",
            created_at=now - timedelta(days=10),
        )
        db.add_all([log_recent, log_old])
        db.commit()
        ids = {
            "admin": admin.id,
            "super": super_admin.id,
            "log_recent": log_recent.id,
            "log_old": log_old.id,
        }

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm27-secret-key-at-least-32-chars!!",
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
    return app, engine, session_factory, ids


def _login(client: TestClient, path: str, email: str, password: str) -> None:
    client.get("/auth/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME, "")
    resp = client.post(
        path,
        headers={"X-CSRF-Token": csrf},
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text


def test_audit_logs_restricted_to_super_admin(tmp_path: Path) -> None:
    app, engine, _sf, ids = _setup(tmp_path)
    try:
        anon = TestClient(app)
        redir = anon.get("/admin/audit-logs", follow_redirects=False)
        assert redir.status_code == 303
        assert "/admin/login" in redir.headers["location"]
        assert anon.get("/api/v1/admin/audit-logs").status_code == 401

        for path, email, pw in (
            ("/api/v1/auth/login", "user@example.org", "StrongPass!123"),
            ("/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123"),
            ("/api/v1/admin/auth/login", "admin@example.org", "AdminPass!123"),
        ):
            client = TestClient(app)
            _login(client, path, email, pw)
            assert client.get("/admin/audit-logs").status_code == 403
            assert client.get(f"/admin/audit-logs/{ids['log_recent']}").status_code == 403
            assert client.get("/admin/audit-logs/export").status_code == 403
            assert client.get("/api/v1/admin/audit-logs").status_code == 403
    finally:
        engine.dispose()


def test_audit_logs_filters_redaction_detail_and_export(tmp_path: Path) -> None:
    app, engine, session_factory, ids = _setup(tmp_path)
    try:
        sup = TestClient(app)
        _login(sup, "/api/v1/admin/auth/login", "super@example.org", "SuperPass!123")

        # Filter by action & actor_id
        api = sup.get(
            f"/api/v1/admin/audit-logs?action=payment.verify&actor_id={ids['admin']}&q=203.0.113.10"
        )
        assert api.status_code == 200
        body = api.json()
        assert body["meta"]["total"] == 1
        item = body["data"][0]
        assert item["actor_name"] == "Admin User"
        assert item["change_summary"]["api_key"] == "[REDACTED]"
        assert "super-secret-value" not in str(item)

        # Date range filter excludes old entry
        today = datetime.now(UTC).date().isoformat()
        recent_only = sup.get(f"/api/v1/admin/audit-logs?date_from={today}&date_to={today}")
        assert recent_only.status_code == 200
        request_ids = {r["request_id"] for r in recent_only.json()["data"]}
        assert "req-audit-recent" in request_ids
        assert "req-audit-old" not in request_ids

        # Detail endpoint redacts password too and 404s on missing ID
        detail_api = sup.get(f"/api/v1/admin/audit-logs/{ids['log_old']}")
        assert detail_api.status_code == 200
        assert detail_api.json()["data"]["change_summary"]["password"] == "[REDACTED]"
        assert "leak-attempt" not in detail_api.text
        assert sup.get("/api/v1/admin/audit-logs/999999").status_code == 404

        # HTML list & detail render cleanly (read-only)
        list_html = sup.get("/admin/audit-logs")
        assert list_html.status_code == 200
        assert "Read-only" in list_html.text
        assert "payment.verify" in list_html.text

        detail_html = sup.get(f"/admin/audit-logs/{ids['log_recent']}")
        assert detail_html.status_code == 200
        assert "[REDACTED]" in detail_html.text
        assert "req-audit-recent" in detail_html.text

        # CSV export neutralizes formulas and logs a meta-audit event
        csv_resp = sup.get("/admin/audit-logs/export")
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["content-type"]
        assert "'=formula.action" in csv_resp.text
        assert "super-secret-value" not in csv_resp.text

        with session_factory() as db:
            export_log = db.scalar(
                select(AuditLog).where(
                    AuditLog.action == "admin.audit.export", AuditLog.actor_id == ids["super"]
                )
            )
            assert export_log is not None

        # Read-only guarantee: DELETE/PUT/PATCH not allowed
        assert sup.delete(f"/api/v1/admin/audit-logs/{ids['log_recent']}").status_code in (403, 405)
    finally:
        engine.dispose()
