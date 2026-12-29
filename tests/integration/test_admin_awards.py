"""Integration tests for Phase 6 ADM14 Awards & ADM15 Nomination Review."""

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
from app.models.applications import ApplicationDocument
from app.models.awards import Nomination
from app.models.identity import Role, User
from app.models.platform import UploadedFile
from app.scripts.seed import run_seed
from app.services.application_service import ApplicationService


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_awards_adm14_15.db"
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
        reviewer_role = db.scalar(select(Role).where(Role.name == "reviewer"))
        assert all((user_role, editor_role, reviewer_role))
        nominee = User(
            email="nominee@example.org",
            full_name="Dr. Nominee",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        editor = User(
            email="editor@example.org",
            full_name="Awards Editor",
            password_hash=hash_password("EditorPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        reviewer = User(
            email="reviewer@example.org",
            full_name="Awards Reviewer",
            password_hash=hash_password("ReviewPass!123"),
            is_active=True,
            email_verified=True,
            roles=[reviewer_role],
        )
        db.add_all([nominee, editor, reviewer])
        db.commit()
        nominee_id = nominee.id

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm14-secret-key-at-least-32-chars!!",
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
    return app, engine, sf, nominee_id


def _login(client: TestClient, path: str, email: str, password: str) -> str:
    client.get("/admin/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME, "")
    resp = client.post(
        path,
        headers={"X-CSRF-Token": csrf},
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return client.cookies.get(CSRF_COOKIE_NAME, "")


def test_adm14_and_adm15_rbac_categories_docs_and_winner_publish(tmp_path: Path) -> None:
    app, engine, sf, nominee_id = _setup(tmp_path)
    try:
        # Editor manages ADM14 awards, but cannot access ADM15 nominations review
        ed = TestClient(app)
        ed_csrf = _login(ed, "/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123")
        assert ed.get("/admin/nominations").status_code == 403
        assert ed.get("/api/v1/admin/nominations").status_code == 403

        aw = ed.post(
            "/api/v1/admin/awards",
            headers={"X-CSRF-Token": ed_csrf},
            json={
                "title": "Excellence in BioHealth 2027",
                "year": 2027,
                "award_type": "research",
                "status": "open",
            },
        )
        assert aw.status_code == 200
        aw_id = aw.json()["data"]["id"]

        cat = ed.post(
            f"/api/v1/admin/awards/{aw_id}/categories",
            headers={"X-CSRF-Token": ed_csrf},
            json={"name": "Young Investigator", "subject_track": "Biotech"},
        )
        assert cat.status_code == 200
        cat_id = cat.json()["data"]["id"]

        assert ed.get(f"/admin/awards?award_id={aw_id}").status_code == 200

        # Seed nomination with linked application document
        with sf() as db:
            uf = UploadedFile(
                uuid="00000000-0000-0000-0000-000000000099",
                original_name="cv.pdf",
                stored_path="test/cv.pdf",
                mime_type="application/pdf",
                size_bytes=1024,
                sha256="a" * 64,
                purpose="application",
                uploaded_by=nominee_id,
            )
            db.add(uf)
            db.flush()
            app_row = ApplicationService(db).create_application(
                form_key="award_nomination",
                user_id=nominee_id,
                answers={"nominee_name": "=Dr. Nominee"},
                status="submitted",
                commit=False,
            )
            doc = ApplicationDocument(
                application_id=app_row.id,
                field_key="cv",
                file_id=uf.id,
                is_verified=False,
            )
            nom = Nomination(
                reference_no="CRN-NOM-2027-00001",
                award_id=aw_id,
                category_id=cat_id,
                application_id=app_row.id,
                user_id=nominee_id,
                nominee_type="individual",
                nominee_name="=Dr. Nominee",
                nominee_email="nominee@example.org",
                organization="Test Lab",
                status="submitted",
            )
            db.add_all([doc, nom])
            db.commit()
            nom_id, doc_id = nom.id, doc.id

        # Reviewer accesses ADM15, but cannot manage ADM14 awards
        rev = TestClient(app)
        rev_csrf = _login(rev, "/api/v1/admin/auth/login", "reviewer@example.org", "ReviewPass!123")
        assert rev.get("/admin/awards").status_code == 403
        assert rev.get("/api/v1/admin/awards").status_code == 403

        # Verify document
        v_resp = rev.post(
            f"/admin/nominations/documents/{doc_id}/verify",
            data={
                "_csrf_token": rev_csrf,
                "nomination_id": str(nom_id),
                "is_verified": "1",
                "note": "CV verified",
            },
            follow_redirects=False,
        )
        assert v_resp.status_code == 303
        with sf() as db:
            d = db.get(ApplicationDocument, doc_id)
            assert d is not None and d.is_verified is True

        # Update status & publish winner
        assert (
            rev.patch(
                f"/api/v1/admin/nominations/{nom_id}/status",
                headers={"X-CSRF-Token": rev_csrf},
                json={"status": "under_review", "note": "Shortlisted"},
            ).status_code
            == 200
        )

        win = rev.post(
            f"/api/v1/admin/nominations/{nom_id}/publish-winner",
            headers={"X-CSRF-Token": rev_csrf},
            json={"citation": "For pioneering work in BioHealth."},
        )
        assert win.status_code == 200
        assert win.json()["data"]["is_published"] is True

        # CSV export & HTML render
        csv_resp = rev.get("/admin/nominations/export")
        assert csv_resp.status_code == 200
        assert "'=Dr. Nominee" in csv_resp.text

        html = rev.get(f"/admin/nominations?view={nom_id}")
        assert html.status_code == 200
        assert "CV verified" in html.text
        assert "Publish Winner" in html.text
    finally:
        engine.dispose()
