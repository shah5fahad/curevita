"""Integration tests for Phase 6 ADM09 Laboratory Management."""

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
from app.models.laboratory import LabEnquiry
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_lab_adm09.db"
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
        db.add_all(
            [
                User(
                    email="client@example.org",
                    full_name="Lab Client",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[user_role],
                ),
                User(
                    email="editor@example.org",
                    full_name="Lab Editor",
                    password_hash=hash_password("EditorPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[editor_role],
                ),
            ]
        )
        enq = LabEnquiry(
            reference_no="CRN-LAB-2027-00001",
            full_name="=Lab Client",
            email="client@example.org",
            organization="Biomed Corp",
            request_type="quotation",
            sample_type="Plasma",
            sample_count=12,
            description="LC-MS/MS analysis quote",
            status="new",
        )
        db.add(enq)
        db.commit()
        enq_id = enq.id

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm09-secret-key-at-least-32-chars!!",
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
    return app, engine, enq_id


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


def test_adm09_services_enquiries_quotations_and_export(tmp_path: Path) -> None:
    app, engine, enq_id = _setup(tmp_path)
    try:
        usr = TestClient(app)
        _login(usr, "/api/v1/auth/login", "client@example.org", "StrongPass!123")
        assert usr.get("/admin/laboratory").status_code == 403
        assert usr.get("/api/v1/admin/laboratory/services").status_code == 403

        ed = TestClient(app)
        csrf = _login(ed, "/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123")

        # Create lab service via API
        svc_resp = ed.post(
            "/api/v1/admin/laboratory/services",
            headers={"X-CSRF-Token": csrf},
            json={
                "category": "advanced_analysis",
                "title": "Cryo-EM Imaging",
                "summary": "High-res structural analysis",
                "specs_html": "<p>300kV</p><script>alert(1)</script>",
            },
        )
        assert svc_resp.status_code == 200
        sid = svc_resp.json()["data"]["id"]

        # Issue quotation -> automatically marks enquiry quoted
        qt = ed.post(
            f"/api/v1/admin/laboratory/enquiries/{enq_id}/quotations",
            headers={"X-CSRF-Token": csrf},
            json={
                "amount": 25000,
                "currency": "INR",
                "validity_date": "2027-01-31",
                "notes": "Net 15 offline",
            },
        )
        assert qt.status_code == 200
        assert qt.json()["data"]["quote_no"].startswith("CRN-QT-")

        enq_list = ed.get("/api/v1/admin/laboratory/enquiries?status=quoted")
        assert enq_list.status_code == 200
        assert enq_list.json()["meta"]["total"] == 1
        assert enq_list.json()["data"][0]["quotations_count"] == 1

        # CSV export neutralizes formulas
        csv_resp = ed.get("/admin/laboratory/enquiries/export")
        assert csv_resp.status_code == 200
        assert "'=Lab Client" in csv_resp.text

        # HTML page renders
        html = ed.get(f"/admin/laboratory?view_enquiry={enq_id}")
        assert html.status_code == 200
        assert "Cryo-EM Imaging" in html.text
        assert qt.json()["data"]["quote_no"] in html.text

        assert (
            ed.delete(
                f"/api/v1/admin/laboratory/services/{sid}", headers={"X-CSRF-Token": csrf}
            ).status_code
            == 200
        )
    finally:
        engine.dispose()
