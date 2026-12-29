"""Integration tests for Writing & Publishing (P05, P32–P44), enquiries, and book registration."""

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

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "publishing.db"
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
        member = User(
            email="author@curevita.test",
            full_name="Dr. Sample Author",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        db.add(member)
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="publishing-test-key-" + ("p" * 32),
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


def test_publishing_pages_enquiry_upload_book_registration_and_tracking(tmp_path: Path) -> None:
    app, engine, session_factory, upload_dir = _setup(tmp_path)
    client = TestClient(app)

    # P05, P32–P41, P44 pages all return 200.
    for path in (
        "/publishing",
        "/publishing/writing-services",
        "/publishing/manuscript-writing",
        "/publishing/literature-review",
        "/publishing/thesis-support",
        "/publishing/editing-proofreading",
        "/publishing/book-publishing",
        "/publishing/audio-books",
        "/publishing/multiformat",
        "/publishing/packages",
        "/publishing/authors",
        "/publishing/guidelines",
        "/publishing/enquiry",
        "/publishing/track",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Failed {path}: {resp.status_code}"

    assert client.get("/publishing/unknown-service").status_code == 404
    assert len(client.get("/api/v1/publishing/services").json()["data"]) == 8
    assert len(client.get("/api/v1/publishing/packages").json()["data"]) == 4
    assert len(client.get("/api/v1/publishing/authors?spotlight=true").json()["data"]) == 3

    # P43 redirects anonymous visitors to login.
    anon_bkr = client.get("/publishing/book-registration", follow_redirects=False)
    assert anon_bkr.status_code == 303
    assert "/auth/login" in anon_bkr.headers["location"]

    # P42 requires declaration acceptance.
    client.get("/publishing/enquiry")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    missing_decl = client.post(
        "/publishing/enquiry",
        data={
            "_csrf_token": csrf,
            "full_name": "Dr. Anita Sharma",
            "email": "anita@example.edu",
            "working_title": "Targeted Nanocarriers Review",
            "selected_services": ["manuscript-writing", "editing-proofreading"],
        },
    )
    assert missing_decl.status_code == 400
    assert "declaration" in missing_decl.text.lower()

    # Spoofed PDF rejected with 415.
    spoofed = client.post(
        "/publishing/enquiry",
        data={
            "_csrf_token": csrf,
            "full_name": "Dr. Anita Sharma",
            "email": "anita@example.edu",
            "working_title": "Targeted Nanocarriers Review",
            "selected_services": ["manuscript-writing"],
            "declaration_accepted": "true",
        },
        files={"document": ("fake.pdf", b"not-a-pdf-content", "application/pdf")},
    )
    assert spoofed.status_code == 415

    # Valid 6-section enquiry submission with PDF upload.
    ok_enq = client.post(
        "/publishing/enquiry",
        data={
            "_csrf_token": csrf,
            "full_name": "Dr. Anita Sharma",
            "email": "anita@example.edu",
            "mobile": "+919999900000",
            "organization": "Example Pharmacy College",
            "selected_services": ["manuscript-writing", "editing-proofreading"],
            "preferred_package": "manuscript-pro",
            "working_title": "Targeted Nanocarriers Review",
            "discipline": "Pharmaceutics",
            "word_count": "6500",
            "target_timeline": "3 weeks",
            "research_summary": "Systematic review of lipid nanocarriers.",
            "formatting_style": "Vancouver",
            "declaration_accepted": "true",
        },
        files={"document": ("draft.pdf", _MINIMAL_PDF, "application/pdf")},
    )
    assert ok_enq.status_code == 200
    assert "CRN-PUB-" in ok_enq.text
    assert len(list(upload_dir.rglob("*.pdf"))) == 1

    with session_factory() as db:
        enq = db.scalar(
            select(PublishingEnquiry).where(PublishingEnquiry.contact_email == "anita@example.edu")
        )
        assert enq is not None
        pub_ref = enq.reference_no
        assert len(enq.file_ids_json) == 1

    # Tracking works for matching email and returns 404 for wrong email.
    trk_html = client.get(f"/publishing/track?ref={pub_ref}&email=anita@example.edu")
    assert trk_html.status_code == 200
    assert "Targeted Nanocarriers Review" in trk_html.text
    assert (
        client.get(
            f"/api/v1/publishing/enquiries/track?ref={pub_ref}&email=other@example.edu"
        ).status_code
        == 404
    )

    # Log in as member and submit P43 book registration with upload.
    client.get("/auth/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    login_resp = client.post(
        "/auth/login",
        data={
            "_csrf_token": csrf,
            "email": "author@curevita.test",
            "password": "StrongPass!123",
        },
        follow_redirects=False,
    )
    assert login_resp.status_code == 303
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or csrf

    assert client.get("/publishing/book-registration").status_code == 200
    bkr_resp = client.post(
        "/publishing/book-registration",
        data={
            "_csrf_token": csrf,
            "working_title": "Handbook of Analytical Pharmacology",
            "genre_subject": "Pharmacology",
            "book_format": "multiformat",
            "estimated_pages": "320",
            "language": "English",
            "synopsis": "Comprehensive textbook covering chromatography and bioanalysis.",
            "package_slug": "standard-book",
        },
        files={"document": ("toc.pdf", _MINIMAL_PDF, "application/pdf")},
    )
    assert bkr_resp.status_code == 200
    assert "CRN-BKR-" in bkr_resp.text

    with session_factory() as db:
        bkr = db.scalar(
            select(BookRegistration).where(BookRegistration.contact_email == "author@curevita.test")
        )
        assert bkr is not None
        bkr_ref = bkr.reference_no

    trk_bkr = client.get(
        f"/api/v1/publishing/enquiries/track?ref={bkr_ref}&email=author@curevita.test"
    )
    assert trk_bkr.status_code == 200
    assert trk_bkr.json()["data"]["record_type"] == "book_registration"

    my_books = client.get("/api/v1/me/book-registrations")
    assert my_books.status_code == 200
    assert len(my_books.json()["data"]) == 1

    engine.dispose()
