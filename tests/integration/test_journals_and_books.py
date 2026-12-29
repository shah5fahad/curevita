"""Integration tests for Journals reference links (P06, P45–P52) and Books catalog (P53)."""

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
from app.models.settings import JournalReference
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "journals_books.db"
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
        admin_role = db.scalar(select(Role).where(Role.name == "admin"))
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        assert admin_role is not None and editor_role is not None
        db.add_all(
            [
                User(
                    email="opsadmin@curevita.test",
                    full_name="Ops Admin",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[admin_role],
                ),
                User(
                    email="editor@curevita.test",
                    full_name="Editor",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[editor_role],
                ),
            ]
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="jb-test-key-" + ("j" * 32),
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
    return app, engine, session_factory


def test_journals_reference_links_books_catalog_fts5_and_admin_edit(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    client = TestClient(app)

    # P06/P45 journal directory lists all 5 journals with verified FHIMA fhim slug.
    jdir = client.get("/journals")
    assert jdir.status_code == 200
    for code in ("FHIMA", "FERI", "CRIN", "CIBDI", "FAAI"):
        assert code in jdir.text
    assert "https://curevitajournals.com/fhim/home" in jdir.text
    assert "/fhima/" not in jdir.text
    assert 'rel="noopener noreferrer"' in jdir.text
    assert 'target="_blank"' in jdir.text

    # P46 journal detail reference page includes P47–P52 outbound links.
    fhima = client.get("/journals/FHIMA")
    assert fhima.status_code == 200
    assert "Submit Manuscript (P47)" in fhima.text
    assert "Author Guidelines (P48)" in fhima.text
    assert "Peer Review Information (P49)" in fhima.text
    assert "Editorial Board (P52)" in fhima.text
    assert client.get("/journals/NOPE").status_code == 404

    # Home page renders featured journals and latest published books.
    home = client.get("/")
    assert home.status_code == 200
    assert "https://curevitajournals.com/fhim/home" in home.text
    assert "Principles of Bioanalytical Research" in home.text

    # P53 published books catalog, search, detail & API.
    books_page = client.get("/books")
    assert books_page.status_code == 200
    assert "978-0-00-000001-1" in books_page.text

    books_api = client.get("/api/v1/books")
    assert books_api.status_code == 200
    assert len(books_api.json()["data"]) == 2
    slug = books_api.json()["data"][0]["slug"]

    detail = client.get(f"/books/{slug}")
    assert detail.status_code == 200
    assert "Bibliographic Metadata" in detail.text
    assert client.get("/api/v1/books/missing-book").status_code == 404

    # FTS5 trigger automatically indexed the seeded published books.
    fts = client.get("/api/v1/search?q=Bioanalytical&type=book")
    assert fts.status_code == 200
    assert fts.json()["meta"]["total"] >= 1
    assert fts.json()["data"][0]["entity_type"] == "book"

    # Sitemap includes published books.
    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert f"/books/{slug}" in sitemap.text

    # Editor (no journals.manage) receives 403 on /admin/journals.
    editor_client = TestClient(app)
    editor_client.get("/admin/login")
    e_csrf = editor_client.cookies.get(CSRF_COOKIE_NAME) or ""
    editor_client.post(
        "/admin/login",
        data={"_csrf_token": e_csrf, "email": "editor@curevita.test", "password": "StrongPass!123"},
        follow_redirects=False,
    )
    assert editor_client.get("/admin/journals").status_code == 403

    # Admin (has journals.manage) can update links; non-https URL rejected.
    admin_client = TestClient(app)
    admin_client.get("/admin/login")
    a_csrf = admin_client.cookies.get(CSRF_COOKIE_NAME) or ""
    admin_client.post(
        "/admin/login",
        data={
            "_csrf_token": a_csrf,
            "email": "opsadmin@curevita.test",
            "password": "StrongPass!123",
        },
        follow_redirects=False,
    )
    a_csrf = admin_client.cookies.get(CSRF_COOKIE_NAME) or a_csrf

    with session_factory() as db:
        j_row = db.scalar(select(JournalReference).where(JournalReference.code == "FHIMA"))
        assert j_row is not None
        j_id = j_row.id

    assert admin_client.get(f"/admin/journals?edit={j_id}").status_code == 200
    bad = admin_client.post(
        f"/admin/journals/{j_id}",
        data={
            "_csrf_token": a_csrf,
            "name": "Health Innovations & Medical Advances",
            "description": "Updated desc",
            "home_url": "http://insecure.example.com",
            "is_featured": "true",
            "is_active": "true",
        },
        follow_redirects=False,
    )
    assert bad.status_code == 303
    assert "err=" in bad.headers["location"]

    good = admin_client.post(
        f"/admin/journals/{j_id}",
        data={
            "_csrf_token": a_csrf,
            "name": "Health Innovations & Medical Advances",
            "description": "Updated verified journal description.",
            "home_url": "https://curevitajournals.com/fhim/home",
            "submission_url": "https://curevitajournals.com/login",
            "author_guidelines_url": "https://curevitajournals.com/fhim/home#submission-guidelines",
            "peer_review_url": "https://curevitajournals.com/fhim/peer_reviewed",
            "current_issue_url": "https://curevitajournals.com/fhim/current_issue",
            "archive_url": "https://curevitajournals.com/fhim/archive",
            "editorial_board_url": "https://curevitajournals.com/fhim/home#team",
            "is_featured": "true",
            "is_active": "true",
        },
        follow_redirects=False,
    )
    assert good.status_code == 303
    assert "Updated verified journal description." in client.get("/journals/FHIMA").text

    engine.dispose()
