"""Integration tests for Phase 5 A13 My Documents (upload, download, delete, IDOR)."""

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
from app.models.platform import UploadedFile
from app.scripts.seed import run_seed

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "docs_a13.db"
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
        db.add_all(
            [
                User(
                    email="alice@example.org",
                    full_name="Alice",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[user_role],
                ),
                User(
                    email="bob@example.org",
                    full_name="Bob",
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
        secret_key="docs-a13-key-" + ("f" * 32),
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
    return app, engine, session_factory


def _login(client: TestClient, email: str, password: str) -> str:
    client.get("/auth/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    assert (
        client.post(
            "/auth/login",
            data={"_csrf_token": csrf, "email": email, "password": password},
            follow_redirects=False,
        ).status_code
        == 303
    )
    return client.cookies.get(CSRF_COOKIE_NAME) or csrf


def test_my_documents_upload_validation_delete_and_idor(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    anon = TestClient(app)

    redir = anon.get("/dashboard/documents", follow_redirects=False)
    assert redir.status_code == 303
    assert "next=%2Fdashboard%2Fdocuments" in redir.headers["location"]

    alice = TestClient(app)
    a_csrf = _login(alice, "alice@example.org", "StrongPass!123")
    assert alice.get("/dashboard/documents").status_code == 200

    # Spoofed PDF rejected with 415.
    bad = alice.post(
        "/dashboard/documents",
        data={"_csrf_token": a_csrf, "purpose": "application"},
        files={"document": ("fake.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert bad.status_code == 415

    # Valid PDF upload succeeds via PRG redirect.
    ok = alice.post(
        "/dashboard/documents",
        data={"_csrf_token": a_csrf, "purpose": "application"},
        files={"document": ("alice_resume.pdf", _MINIMAL_PDF, "application/pdf")},
        follow_redirects=False,
    )
    assert ok.status_code == 303
    assert "alice_resume.pdf" in alice.get("/dashboard/documents").text

    with session_factory() as db:
        rec = db.scalar(select(UploadedFile).limit(1))
        assert rec is not None
        file_id = rec.id

    # Owner can download.
    assert alice.get(f"/dashboard/documents/{file_id}/download").status_code == 200

    # Bob cannot view, download, or delete Alice's document (404 IDOR guard).
    bob = TestClient(app)
    b_csrf = _login(bob, "bob@example.org", "StrongPass!123")
    assert "alice_resume.pdf" not in bob.get("/dashboard/documents").text
    assert bob.get(f"/dashboard/documents/{file_id}/download").status_code == 404
    assert (
        bob.post(f"/dashboard/documents/{file_id}/delete", data={"_csrf_token": b_csrf}).status_code
        == 404
    )

    # Alice can soft-delete her own document.
    deleted = alice.post(
        f"/dashboard/documents/{file_id}/delete",
        data={"_csrf_token": a_csrf},
        follow_redirects=False,
    )
    assert deleted.status_code == 303
    assert "alice_resume.pdf" not in alice.get("/dashboard/documents").text

    engine.dispose()
