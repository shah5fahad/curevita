"""Integration tests for Phase 6 ADM07 Events Management."""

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
from app.models.events import EventRegistration, EventSubmission
from app.models.identity import Role, User
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_events_adm07.db"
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
        participant = User(
            email="delegate@example.org",
            full_name="Dr. Delegate",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        editor = User(
            email="editor@example.org",
            full_name="Events Editor",
            password_hash=hash_password("EditorPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        db.add_all([participant, editor])
        db.commit()
        participant_id = participant.id

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm07-secret-key-at-least-32-chars!!",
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
    return app, engine, sf, participant_id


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


def test_adm07_events_crud_speakers_submissions_bulk_certs_and_exports(tmp_path: Path) -> None:
    app, engine, sf, participant_id = _setup(tmp_path)
    try:
        # Regular user denied
        usr = TestClient(app)
        _login(usr, "/api/v1/auth/login", "delegate@example.org", "StrongPass!123")
        assert usr.get("/admin/events").status_code == 403
        assert usr.get("/api/v1/admin/events").status_code == 403

        ed = TestClient(app)
        csrf = _login(ed, "/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123")

        # Create event via API (XSS stripped)
        created = ed.post(
            "/api/v1/admin/events",
            headers={"X-CSRF-Token": csrf},
            json={
                "title": "Global BioAI Summit 2027",
                "event_type": "conference",
                "scope": "international",
                "mode": "hybrid",
                "venue": "Bengaluru",
                "description_html": "<p>Keynotes</p><script>alert(1)</script>",
                "fee_amount": 2000,
                "status": "upcoming",
            },
        )
        assert created.status_code == 200
        ev_id = created.json()["data"]["id"]

        # Add speaker & session
        sp = ed.post(
            f"/api/v1/admin/events/{ev_id}/speakers",
            headers={"X-CSRF-Token": csrf},
            json={"full_name": "Prof. Meera Rao", "role_label": "Keynote", "affiliation": "IISc"},
        )
        assert sp.status_code == 200
        sp_id = sp.json()["data"]["id"]

        sess_resp = ed.post(
            f"/admin/events/{ev_id}/sessions",
            data={"_csrf_token": csrf, "title": "Opening Plenary", "track": "BioAI"},
            follow_redirects=False,
        )
        assert sess_resp.status_code == 303

        # Seed registration & abstract submission
        with sf() as db:
            reg = EventRegistration(
                reference_no="CRN-EVT-2027-00001",
                event_id=ev_id,
                user_id=participant_id,
                participant_name="=Dr. Delegate",
                participant_email="delegate@example.org",
                attendance_status="attended",
            )
            sub = EventSubmission(
                reference_no="CRN-SUB-2027-00001",
                event_id=ev_id,
                user_id=participant_id,
                submission_type="abstract",
                title="AI Drug Discovery",
                presenting_author="Dr. Delegate",
                status="submitted",
            )
            db.add_all([reg, sub])
            db.commit()
            reg_id, sub_id = reg.id, sub.id

        # Review submission status
        rev = ed.patch(
            f"/api/v1/admin/events/submissions/{sub_id}/status",
            headers={"X-CSRF-Token": csrf},
            json={"status": "accepted"},
        )
        assert rev.status_code == 200
        assert rev.json()["data"]["status"] == "accepted"

        # Bulk issue certificates for attended participants
        bulk = ed.post(
            f"/admin/events/{ev_id}/certificates/bulk",
            data={"_csrf_token": csrf},
            follow_redirects=False,
        )
        assert bulk.status_code == 303
        with sf() as db:
            refreshed = db.get(EventRegistration, reg_id)
            assert refreshed is not None and refreshed.certificate_no.startswith("CRN-CERT-")

        # CSV exports (formula neutralized)
        reg_csv = ed.get(f"/admin/events/{ev_id}/registrations/export")
        assert reg_csv.status_code == 200
        assert "'=Dr. Delegate" in reg_csv.text

        sub_csv = ed.get(f"/admin/events/{ev_id}/submissions/export")
        assert sub_csv.status_code == 200
        assert "AI Drug Discovery" in sub_csv.text

        # Render HTML page
        html = ed.get(f"/admin/events?event_id={ev_id}")
        assert html.status_code == 200
        assert "Global BioAI Summit 2027" in html.text
        assert "Prof. Meera Rao" in html.text
        assert "Opening Plenary" in html.text

        # Delete speaker & soft-delete event
        assert (
            ed.delete(
                f"/api/v1/admin/events/speakers/{sp_id}", headers={"X-CSRF-Token": csrf}
            ).status_code
            == 200
        )
        assert (
            ed.delete(f"/api/v1/admin/events/{ev_id}", headers={"X-CSRF-Token": csrf}).status_code
            == 200
        )
    finally:
        engine.dispose()
