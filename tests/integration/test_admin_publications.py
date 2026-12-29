"""Integration tests for Phase 6 ADM10 Publications Management."""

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
from app.models.publishing import BookRegistration, PublishingEnquiry
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_pub_adm10.db"
    db_url = f"sqlite:///{db_file}"
    root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    alembic_cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    with sf() as db:
        run_seed(db)
        user_role = db.scalar(select(Role).where(Role.name == "user"))
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        assert user_role is not None and editor_role is not None
        author = User(
            email="author@example.org",
            full_name="Author User",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        editor = User(
            email="editor@example.org",
            full_name="Pub Editor",
            password_hash=hash_password("EditorPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        db.add_all([author, editor])
        db.flush()
        enq = PublishingEnquiry(
            reference_no="CRN-PUB-2027-00001",
            contact_email="author@example.org",
            applicant_json={"full_name": "=Author"},
            status="new",
        )
        reg = BookRegistration(
            reference_no="CRN-BKR-2027-00001",
            user_id=author.id,
            working_title="Advances in BioData",
            format="hardcover",
            contact_email="author@example.org",
            status="submitted",
        )
        db.add_all([enq, reg])
        db.commit()
        ids = {"enq": enq.id, "reg": reg.id}

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm10-secret-key-at-least-32-chars!!",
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
    return app, engine, ids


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


def test_adm10_packages_enquiries_book_regs_and_export(tmp_path: Path) -> None:
    app, engine, ids = _setup(tmp_path)
    try:
        usr = TestClient(app)
        _login(usr, "/api/v1/auth/login", "author@example.org", "StrongPass!123")
        assert usr.get("/admin/publications").status_code == 403
        assert usr.get("/api/v1/admin/publications/packages").status_code == 403

        ed = TestClient(app)
        csrf = _login(ed, "/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123")

        pkg = ed.post(
            "/api/v1/admin/publications/packages",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Premium Book Suite",
                "price_amount": 18000,
                "currency": "INR",
                "features": ["ISBN Registration", "Cover Design"],
                "is_featured": True,
            },
        )
        assert pkg.status_code == 200
        pid = pkg.json()["data"]["id"]

        assert (
            ed.patch(
                f"/api/v1/admin/publications/enquiries/{ids['enq']}/status",
                headers={"X-CSRF-Token": csrf},
                json={"status": "quoted"},
            ).status_code
            == 200
        )
        assert (
            ed.patch(
                f"/api/v1/admin/publications/book-registrations/{ids['reg']}/status",
                headers={"X-CSRF-Token": csrf},
                json={"status": "approved"},
            ).status_code
            == 200
        )

        csv_resp = ed.get("/admin/publications/enquiries/export")
        assert csv_resp.status_code == 200
        assert "'=Author" in csv_resp.text

        html = ed.get("/admin/publications")
        assert html.status_code == 200
        assert "Premium Book Suite" in html.text
        assert "Advances in BioData" in html.text

        assert (
            ed.delete(
                f"/api/v1/admin/publications/packages/{pid}", headers={"X-CSRF-Token": csrf}
            ).status_code
            == 200
        )
    finally:
        engine.dispose()
