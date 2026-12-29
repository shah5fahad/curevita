"""Integration tests for Phase 4 Events & Conferences (P07, P54–P64, ADM07)."""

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
from app.models.payments import PaymentRecord
from app.scripts.seed import run_seed

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "events.db"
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
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        user_role = db.scalar(select(Role).where(Role.name == "user"))
        assert editor_role and user_role
        db.add_all(
            [
                User(
                    email="events_editor@example.org",
                    full_name="Events Editor",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[editor_role],
                ),
                User(
                    email="delegate@example.org",
                    full_name="Dr. Delegate",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[user_role],
                ),
            ]
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="events-test-key-" + ("e" * 32),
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
    return app, engine, session_factory, upload_dir


def _login(client: TestClient, email: str, password: str, *, staff: bool = False) -> str:
    path = "/admin/login" if staff else "/auth/login"
    client.get(path)
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    resp = client.post(
        path,
        data={"_csrf_token": csrf, "email": email, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)
    return client.cookies.get(CSRF_COOKIE_NAME) or csrf


def test_events_directories_registration_submissions_gallery_and_certs(tmp_path: Path) -> None:
    app, engine, session_factory, upload_dir = _setup(tmp_path)
    anon = TestClient(app)

    # Directories, detail, gallery, Home, sitemap, and FTS5 search.
    slug = "icbr-2027-international-conference"
    for path in (
        "/events",
        "/events/workshops",
        "/events/webinars",
        "/events/gallery",
        f"/events/{slug}",
    ):
        assert anon.get(path).status_code == 200, f"Failed {path}"

    assert anon.get("/events/nonexistent-event").status_code == 404
    assert "International Conference on Biomedical" in anon.get("/").text
    assert f"/events/{slug}" in anon.get("/sitemap.xml").text
    assert len(anon.get("/api/v1/events").json()["data"]) == 3
    assert anon.get("/api/v1/search?q=Biomedical&type=event").json()["meta"]["total"] >= 1

    # Auth required for registration and abstract/paper/speaker submissions.
    for path in (
        f"/events/{slug}/register",
        f"/events/{slug}/abstract",
        f"/events/{slug}/paper",
        f"/events/{slug}/speaker",
    ):
        redir = anon.get(path, follow_redirects=False)
        assert redir.status_code == 303
        assert "/auth/login" in redir.headers["location"]

    # Log in as delegate and register for the paid conference (links App + pending Payment).
    delegate = TestClient(app)
    d_csrf = _login(delegate, "delegate@example.org", "StrongPass!123", staff=False)
    reg_resp = delegate.post(
        f"/events/{slug}/register",
        data={
            "_csrf_token": d_csrf,
            "participant_name": "Dr. Delegate",
            "organization": "Example Institute",
            "ticket_type": "delegate",
        },
    )
    assert reg_resp.status_code == 200
    assert "CRN-EVT-" in reg_resp.text

    # Duplicate registration returns 409.
    dup = delegate.post(
        f"/events/{slug}/register",
        data={"_csrf_token": d_csrf, "participant_name": "Dr. Delegate"},
    )
    assert dup.status_code == 409

    with session_factory() as db:
        reg = db.scalar(
            select(EventRegistration).where(
                EventRegistration.participant_email == "delegate@example.org"
            )
        )
        assert reg is not None and reg.application_id is not None
        reg_id = reg.id
        pay = db.scalar(
            select(PaymentRecord).where(
                PaymentRecord.payable_type == "event_registration",
                PaymentRecord.payable_id == reg_id,
            )
        )
        assert pay is not None and pay.status == "pending"

    # Submit abstract (P59), paper (P60), and speaker application (P61) with upload.
    abs_resp = delegate.post(
        f"/events/{slug}/abstract",
        data={
            "_csrf_token": d_csrf,
            "title": "Novel Kinase Inhibitors",
            "presenting_author": "Dr. Delegate",
            "co_authors": "Dr. Co Author",
            "track": "Drug Discovery",
            "presentation_type": "oral",
            "abstract_text": "Summary of inhibitory activity assays.",
            "keywords": "kinase, cancer",
        },
        files={"document": ("abstract.pdf", _MINIMAL_PDF, "application/pdf")},
    )
    assert abs_resp.status_code == 200
    assert "CRN-SUB-" in abs_resp.text
    assert len(list(upload_dir.rglob("*.pdf"))) == 1

    assert (
        delegate.post(
            f"/events/{slug}/paper",
            data={
                "_csrf_token": d_csrf,
                "title": "Conference Paper Draft",
                "presenting_author": "Dr. Delegate",
                "presentation_type": "poster",
            },
        ).status_code
        == 200
    )
    assert (
        delegate.post(
            f"/events/{slug}/speaker",
            data={
                "_csrf_token": d_csrf,
                "title": "Invited Talk Proposal",
                "presenting_author": "Dr. Delegate",
                "presentation_type": "keynote",
            },
        ).status_code
        == 200
    )

    with session_factory() as db:
        subs = list(db.scalars(select(EventSubmission)).all())
        assert {s.submission_type for s in subs} == {"abstract", "paper", "speaker"}

    assert len(delegate.get("/api/v1/me/event-registrations").json()["data"]) == 1
    assert len(delegate.get("/api/v1/me/event-submissions").json()["data"]) == 3

    # ADM07 editor manages attendance & issues verifiable event certificate (P63).
    editor = TestClient(app)
    e_csrf = _login(editor, "events_editor@example.org", "StrongPass!123", staff=True)
    assert editor.get("/admin/events").status_code == 200

    cert_resp = editor.post(
        f"/admin/events/registrations/{reg_id}/certificate",
        data={"_csrf_token": e_csrf},
        follow_redirects=False,
    )
    assert cert_resp.status_code == 303
    assert "CRN-CERT-" in cert_resp.headers["location"]

    with session_factory() as db:
        reg_after = db.get(EventRegistration, reg_id)
        assert reg_after is not None and reg_after.attendance_status == "attended"
        cert_no = reg_after.certificate_no

    verify = anon.get(f"/api/v1/certificates/verify/{cert_no}")
    assert verify.status_code == 200
    assert verify.json()["data"]["status"] == "valid"

    engine.dispose()
