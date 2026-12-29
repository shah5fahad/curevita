"""Integration tests for Phase 5 User Dashboard A06 overview (stats, activity, isolation)."""

from decimal import Decimal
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
from app.models.applications import Application
from app.models.education import Certificate
from app.models.identity import Role, User
from app.models.payments import PaymentRecord
from app.models.platform import Notification
from app.scripts.seed import run_seed
from app.services.application_service import ApplicationService


def _setup(tmp_path: Path):
    db_file = tmp_path / "dashboard_a06.db"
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
        assert user_role is not None
        alice = User(
            email="alice@example.org",
            full_name="Alice Researcher",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        bob = User(
            email="bob@example.org",
            full_name="Bob Researcher",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        db.add_all([alice, bob])
        db.flush()

        app_row = ApplicationService(db).create_application(
            form_key="internship",
            user_id=alice.id,
            answers={"full_name": "Alice Researcher"},
            status="submitted",
            commit=False,
        )
        assert app_row is not None
        db.add(
            PaymentRecord(
                reference_no="CRN-PAY-2026-00001",
                user_id=alice.id,
                payable_type="application",
                payable_id=app_row.id,
                amount=Decimal("1500.00"),
                currency="INR",
                status="pending",
            )
        )
        db.add(
            Certificate(
                certificate_no="CRN-CERT-2026-009999",
                user_id=alice.id,
                holder_name="Alice Researcher",
                source_type="program",
                program_title="Alice Bioanalysis Certificate",
                issued_on=app_row.created_at.date(),
                status="valid",
            )
        )
        db.add(
            Notification(
                user_id=alice.id,
                title="Application Received",
                body="We received your internship application.",
                is_read=False,
            )
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="dash-a06-test-key-" + ("d" * 32),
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


def _login(client: TestClient, email: str, password: str) -> None:
    client.get("/auth/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    resp = client.post(
        "/auth/login",
        data={"_csrf_token": csrf, "email": email, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_user_dashboard_overview_stats_activity_and_isolation(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    anon = TestClient(app)

    # Anonymous redirects to login & API returns 401.
    redir = anon.get("/dashboard", follow_redirects=False)
    assert redir.status_code == 303
    assert "next=%2Fdashboard" in redir.headers["location"]
    assert anon.get("/api/v1/me/dashboard").status_code == 401

    # Alice sees her exact stats, activity, notifications, and external journals link.
    alice_client = TestClient(app)
    _login(alice_client, "alice@example.org", "StrongPass!123")
    page = alice_client.get("/dashboard")
    assert page.status_code == 200
    assert "Welcome back, Alice Researcher" in page.text
    assert "Alice Bioanalysis Certificate" in page.text
    assert "Application Received" in page.text
    assert "https://curevitajournals.com/login" in page.text

    api_data = alice_client.get("/api/v1/me/dashboard").json()["data"]
    assert api_data["stats"]["applications_total"] == 1
    assert api_data["stats"]["applications_pending"] == 1
    assert api_data["stats"]["payments_pending"] == 1
    assert api_data["stats"]["certificates_count"] == 1
    assert api_data["stats"]["notifications_unread"] == 1
    assert len(api_data["recent_activity"]) == 3

    # Bob sees strictly zero records (no data leakage from Alice).
    bob_client = TestClient(app)
    _login(bob_client, "bob@example.org", "StrongPass!123")
    bob_page = bob_client.get("/dashboard")
    assert bob_page.status_code == 200
    assert "Alice Bioanalysis Certificate" not in bob_page.text
    assert "Application Received" not in bob_page.text
    bob_data = bob_client.get("/api/v1/me/dashboard").json()["data"]
    assert bob_data["stats"]["applications_total"] == 0
    assert bob_data["stats"]["payments_pending"] == 0
    assert bob_data["stats"]["certificates_count"] == 0
    assert bob_data["stats"]["notifications_unread"] == 0
    assert bob_data["recent_activity"] == []

    with session_factory() as db:
        assert db.scalar(select(Application).limit(1)) is not None

    engine.dispose()
