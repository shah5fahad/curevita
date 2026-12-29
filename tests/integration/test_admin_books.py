"""Integration tests for Phase 6 ADM13 Books & Authors Management."""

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
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_books_adm13.db"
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
                    email="reader@example.org",
                    full_name="Reader",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[user_role],
                ),
                User(
                    email="editor@example.org",
                    full_name="Book Editor",
                    password_hash=hash_password("EditorPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[editor_role],
                ),
            ]
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm13-secret-key-at-least-32-chars!!",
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
    return app, engine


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


def test_adm13_books_authors_isbn_doi_and_export(tmp_path: Path) -> None:
    app, engine = _setup(tmp_path)
    try:
        usr = TestClient(app)
        _login(usr, "/api/v1/auth/login", "reader@example.org", "StrongPass!123")
        assert usr.get("/admin/books").status_code == 403
        assert usr.get("/api/v1/admin/books").status_code == 403

        ed = TestClient(app)
        csrf = _login(ed, "/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123")

        # Create author
        a = ed.post(
            "/api/v1/admin/authors",
            headers={"X-CSRF-Token": csrf},
            json={
                "full_name": "Dr. Neha Kulkarni",
                "organization": "Curevita",
                "orcid": "0000-0002-1825-0097",
                "is_spotlight": True,
            },
        )
        assert a.status_code == 200
        aid = a.json()["data"]["id"]

        # Reject invalid purchase link scheme
        bad = ed.post(
            "/api/v1/admin/books",
            headers={"X-CSRF-Token": csrf},
            json={
                "title": "Unsafe Link Book",
                "purchase_links": [{"label": "Bad", "url": "javascript:alert(1)"}],
            },
        )
        assert bad.status_code == 400

        # Create book with manual ISBN/DOI, purchase link & author link
        b = ed.post(
            "/api/v1/admin/books",
            headers={"X-CSRF-Token": csrf},
            json={
                "title": "=Quantum Pharmacology",
                "isbn": "978-93-00000-01-1",
                "doi": "10.1234/curevita.book.2027",
                "publication_year": 2027,
                "purchase_links": [{"label": "Amazon", "url": "https://example.org/book"}],
                "author_ids": [aid],
                "status": "published",
            },
        )
        assert b.status_code == 200
        bid = b.json()["data"]["id"]
        assert b.json()["data"]["authors"][0]["full_name"] == "Dr. Neha Kulkarni"

        # Export CSV neutralizes formula
        csv_resp = ed.get("/admin/books/export")
        assert csv_resp.status_code == 200
        assert "'=Quantum Pharmacology" in csv_resp.text

        html = ed.get("/admin/books")
        assert html.status_code == 200
        assert "978-93-00000-01-1" in html.text
        assert "Dr. Neha Kulkarni" in html.text

        assert (
            ed.delete(f"/api/v1/admin/books/{bid}", headers={"X-CSRF-Token": csrf}).status_code
            == 200
        )
        assert (
            ed.delete(f"/api/v1/admin/authors/{aid}", headers={"X-CSRF-Token": csrf}).status_code
            == 200
        )
    finally:
        engine.dispose()
