"""Integration tests for Phase 4 Apply Now hub & dynamic Application Framework forms (P09)."""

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
from app.scripts.seed import run_seed

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "apply_hub.db"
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
        assert user_role is not None
        db.add(
            User(
                email="applicant@example.org",
                full_name="Test Applicant",
                password_hash=hash_password("StrongPass!123"),
                is_active=True,
                email_verified=True,
                roles=[user_role],
            )
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="apply-hub-test-key-" + ("h" * 32),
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


def test_apply_hub_dynamic_forms_auth_redirect_and_journal_link(tmp_path: Path) -> None:
    app, engine, session_factory, upload_dir = _setup(tmp_path)
    client = TestClient(app)

    # Centralized directory lists all seeded forms + external curevitajournals.com submission link.
    hub = client.get("/apply")
    assert hub.status_code == 200
    assert "https://curevitajournals.com/login" in hub.text
    assert 'rel="noopener noreferrer"' in hub.text
    assert "Internship &amp; Training Application" in hub.text

    # Category filter narrows forms.
    pub_hub = client.get("/apply?module=publishing")
    assert pub_hub.status_code == 200
    assert "Book Publication Registration" in pub_hub.text
    assert "Conference &amp; Event Registration" not in pub_hub.text

    assert client.get("/apply/does-not-exist").status_code == 404

    # Auth-gated dynamic form redirects anonymous user with `next` back to form.
    redir = client.get("/apply/book_registration", follow_redirects=False)
    assert redir.status_code == 303
    assert "next=%2Fapply%2Fbook_registration" in redir.headers["location"]

    # Open-access dynamic form works anonymously and enforces required fields.
    assert client.get("/apply/internship").status_code == 200
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    bad = client.post("/apply/internship", data={"_csrf_token": csrf, "full_name": ""})
    assert bad.status_code == 400

    # Login redirects straight back to /apply/book_registration and allows multipart submit.
    client.get("/auth/login?next=/apply/book_registration")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    login_resp = client.post(
        "/auth/login",
        data={
            "_csrf_token": csrf,
            "email": "applicant@example.org",
            "password": "StrongPass!123",
            "next": "/apply/book_registration",
        },
        follow_redirects=False,
    )
    assert login_resp.status_code == 303
    assert login_resp.headers["location"] == "/apply/book_registration"

    csrf = client.cookies.get(CSRF_COOKIE_NAME) or csrf
    assert client.get("/apply/book_registration").status_code == 200
    submit = client.post(
        "/apply/book_registration",
        data={
            "_csrf_token": csrf,
            "working_title": "Dynamic Form Book Proposal",
            "format": "ebook",
            "synopsis": "A concise handbook submitted via the dynamic Apply Hub.",
        },
        files={"book_proposal": ("proposal.pdf", _MINIMAL_PDF, "application/pdf")},
    )
    assert submit.status_code == 200
    assert "CRN-APP-" in submit.text
    assert len(list(upload_dir.rglob("*.pdf"))) == 1

    with session_factory() as db:
        app_row = db.scalar(select(Application).where(Application.entity_type == "dynamic_form"))
        assert app_row is not None
        assert app_row.answers_json["working_title"] == "Dynamic Form Book Proposal"

    engine.dispose()
