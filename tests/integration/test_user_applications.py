"""Integration tests for Phase 5 A08/A09 My Applications, timeline, and IDOR doc downloads."""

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
from app.models.identity import Role, User
from app.models.payments import PaymentRecord
from app.scripts.seed import run_seed
from app.services.application_service import ApplicationService

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "apps_a08_a09.db"
    db_url = f"sqlite:///{db_file}"
    upload_dir = tmp_path / "uploads"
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
        admin_role = db.scalar(select(Role).where(Role.name == "admin"))
        assert user_role and admin_role
        alice = User(
            email="alice@example.org",
            full_name="Alice Applicant",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        bob = User(
            email="bob@example.org",
            full_name="Bob User",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        reviewer = User(
            email="reviewer@example.org",
            full_name="Reviewer Admin",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[admin_role],
        )
        db.add_all([alice, bob, reviewer])
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="apps-a08-key-" + ("x" * 32),
        database_url=db_url,
        upload_dir=upload_dir,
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


def _login(client: TestClient, email: str, password: str) -> str:
    client.get("/auth/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    assert (
        client.post(
            "/auth/login",
            data={"_csrf_token": csrf, "email": email, "password": password},
            follow_redirects=False,
        ).status_code
        == 303
    )
    return client.cookies.get(CSRF_COOKIE_NAME) or csrf


def test_my_applications_filters_timeline_downloads_and_idor(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    anon = TestClient(app)

    redir = anon.get("/dashboard/applications", follow_redirects=False)
    assert redir.status_code == 303
    assert "next=%2Fdashboard%2Fapplications" in redir.headers["location"]

    # Alice submits a book registration with uploaded PDF via /apply/book_registration.
    alice = TestClient(app)
    a_csrf = _login(alice, "alice@example.org", "StrongPass!123")
    sub = alice.post(
        "/apply/book_registration",
        data={
            "_csrf_token": a_csrf,
            "working_title": "Alice Research Monograph",
            "format": "paperback",
            "synopsis": "Comprehensive pharmacology research volume.",
        },
        files={"book_proposal": ("alice_toc.pdf", _MINIMAL_PDF, "application/pdf")},
    )
    assert sub.status_code == 200

    with session_factory() as db:
        app_row = db.scalar(select(Application).limit(1))
        reviewer = db.scalar(select(User).where(User.email == "reviewer@example.org"))
        assert app_row is not None and reviewer is not None
        app_id = app_row.id
        ApplicationService(db).transition_status(
            app_id, "under_review", actor=reviewer, note="Editorial review started."
        )
        db.add(
            PaymentRecord(
                reference_no="CRN-PAY-2026-00010",
                user_id=app_row.user_id,
                payable_type="application",
                payable_id=app_id,
                amount=Decimal("2500.00"),
                currency="INR",
                status="pending",
            )
        )
        db.commit()

    # A08 list & filtering.
    list_ok = alice.get("/dashboard/applications?status=under_review&form_key=book_registration")
    assert list_ok.status_code == 200
    assert "Book Publication Registration" in list_ok.text
    list_empty = alice.get("/dashboard/applications?status=approved")
    assert list_empty.status_code == 200
    assert "No applications match your filter." in list_empty.text

    # A09 detail displays answers, attachment, payment summary & status timeline.
    detail = alice.get(f"/dashboard/applications/{app_id}")
    assert detail.status_code == 200
    assert "Alice Research Monograph" in detail.text
    assert "alice_toc.pdf" in detail.text
    assert "Editorial review started." in detail.text
    assert "CRN-PAY-2026-00010" in detail.text

    # Extract file_id and confirm owner can download while Bob gets 404 (IDOR protection).
    with session_factory() as db:
        app_full = db.get(Application, app_id)
        assert app_full is not None and len(app_full.documents) == 1
        file_id = app_full.documents[0].file_id

    dl_ok = alice.get(f"/dashboard/documents/{file_id}/download")
    assert dl_ok.status_code == 200
    assert dl_ok.content.startswith(b"%PDF-")

    bob = TestClient(app)
    _login(bob, "bob@example.org", "StrongPass!123")
    assert bob.get(f"/dashboard/applications/{app_id}").status_code == 404
    assert bob.get(f"/dashboard/documents/{file_id}/download").status_code == 404

    engine.dispose()
