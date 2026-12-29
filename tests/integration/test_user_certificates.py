"""Integration tests for Phase 5 A12 My Certificates, download, and IDOR isolation."""

from datetime import date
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
from app.models.education import Certificate
from app.models.identity import Role, User
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "certs_a12.db"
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
            full_name="Alice <script>",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        bob = User(
            email="bob@example.org",
            full_name="Bob",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        db.add_all([alice, bob])
        db.flush()
        cert = Certificate(
            certificate_no="CRN-CERT-2026-007777",
            user_id=alice.id,
            holder_name="Alice <script>alert(1)</script>",
            source_type="event",
            program_title="International Bioanalytics Summit",
            issued_on=date(2026, 12, 15),
            status="valid",
        )
        db.add(cert)
        db.commit()
        cert_id = cert.id

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="certs-a12-key-" + ("c" * 32),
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
    return app, engine, cert_id


def _login(client: TestClient, email: str, password: str) -> None:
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


def test_my_certificates_download_xss_safe_and_idor(tmp_path: Path) -> None:
    app, engine, cert_id = _setup(tmp_path)
    anon = TestClient(app)

    redir = anon.get("/dashboard/certificates", follow_redirects=False)
    assert redir.status_code == 303
    assert "next=%2Fdashboard%2Fcertificates" in redir.headers["location"]

    alice = TestClient(app)
    _login(alice, "alice@example.org", "StrongPass!123")
    page = alice.get("/dashboard/certificates")
    assert page.status_code == 200
    assert "CRN-CERT-2026-007777" in page.text
    assert "International Bioanalytics Summit" in page.text

    dl = alice.get(f"/dashboard/certificates/{cert_id}/download")
    assert dl.status_code == 200
    assert "attachment" in dl.headers.get("content-disposition", "")
    assert "nosniff" in dl.headers.get("x-content-type-options", "")
    assert "<script>" not in dl.text
    assert "CRN-CERT-2026-007777" in dl.text

    bob = TestClient(app)
    _login(bob, "bob@example.org", "StrongPass!123")
    bob_page = bob.get("/dashboard/certificates")
    assert bob_page.status_code == 200
    assert "CRN-CERT-2026-007777" not in bob_page.text
    assert bob.get(f"/dashboard/certificates/{cert_id}/download").status_code == 404

    engine.dispose()
