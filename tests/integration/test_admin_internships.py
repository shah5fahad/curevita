"""Integration tests for Phase 6 ADM08 Internships & Programs Management."""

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
from app.models.education import Certificate, ProgramApplication
from app.models.identity import Role, User
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_internships_adm08.db"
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
        student = User(
            email="student@example.org",
            full_name="=Student Name",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        editor = User(
            email="editor@example.org",
            full_name="Programs Editor",
            password_hash=hash_password("EditorPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        db.add_all([student, editor])
        db.commit()
        student_id = student.id

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm08-secret-key-at-least-32-chars!!",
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
    return app, engine, sf, student_id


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


def test_adm08_programs_batches_enrollments_certs_and_export(tmp_path: Path) -> None:
    app, engine, sf, student_id = _setup(tmp_path)
    try:
        usr = TestClient(app)
        _login(usr, "/api/v1/auth/login", "student@example.org", "StrongPass!123")
        assert usr.get("/admin/internships").status_code == 403
        assert usr.get("/api/v1/admin/programs").status_code == 403

        ed = TestClient(app)
        csrf = _login(ed, "/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123")

        # Create program via API
        p = ed.post(
            "/api/v1/admin/programs",
            headers={"X-CSRF-Token": csrf},
            json={
                "title": "Clinical Trials Internship 2027",
                "program_type": "internship",
                "duration_text": "8 Weeks",
                "fee_amount": 3500,
                "status": "open",
            },
        )
        assert p.status_code == 200
        pid = p.json()["data"]["id"]

        # Create batch via API
        b = ed.post(
            f"/api/v1/admin/programs/{pid}/batches",
            headers={"X-CSRF-Token": csrf},
            json={"code": "CT-2027-B1", "title": "Spring Batch", "capacity": 40},
        )
        assert b.status_code == 200
        bid = b.json()["data"]["id"]

        # Seed enrollment application
        with sf() as db:
            app_row = ProgramApplication(
                reference_no="CRN-INT-2027-00001",
                program_id=pid,
                user_id=student_id,
                full_name="=Student Name",
                email="student@example.org",
                qualification="M.Sc.",
                status="submitted",
            )
            db.add(app_row)
            db.commit()
            aid = app_row.id

        # Assign batch & approve
        upd = ed.patch(
            f"/api/v1/admin/programs/applications/{aid}/status",
            headers={"X-CSRF-Token": csrf},
            json={"status": "approved", "batch_id": bid},
        )
        assert upd.status_code == 200
        assert upd.json()["data"]["batch_id"] == bid

        # Issue certificate -> marks completed
        cert_resp = ed.post(
            f"/api/v1/admin/programs/applications/{aid}/certificate",
            headers={"X-CSRF-Token": csrf},
        )
        assert cert_resp.status_code == 200
        cert_id = cert_resp.json()["data"]["id"]
        assert cert_resp.json()["data"]["status"] == "valid"

        # Revoke certificate with reason
        rev = ed.post(
            f"/api/v1/admin/programs/certificates/{cert_id}/revoke",
            headers={"X-CSRF-Token": csrf},
            json={"reason": "Issued in error"},
        )
        assert rev.status_code == 200
        assert rev.json()["data"]["status"] == "revoked"
        with sf() as db:
            c = db.get(Certificate, cert_id)
            assert c is not None and c.revoked_reason == "Issued in error"

        # CSV export & HTML render
        csv_resp = ed.get(f"/admin/internships/{pid}/applications/export")
        assert csv_resp.status_code == 200
        assert "'=Student Name" in csv_resp.text

        html = ed.get(f"/admin/internships?program_id={pid}")
        assert html.status_code == 200
        assert "Clinical Trials Internship 2027" in html.text
        assert "CT-2027-B1" in html.text
        assert "Issued in error" in html.text

        assert (
            ed.delete(f"/api/v1/admin/programs/{pid}", headers={"X-CSRF-Token": csrf}).status_code
            == 200
        )
    finally:
        engine.dispose()
