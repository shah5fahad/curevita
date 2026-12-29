"""Integration tests for Phase 5 User Dashboard A07 My Profile (personal, academic, ORCID)."""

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
from app.models.platform import AuditLog
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "profile_a07.db"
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
        user_role = db.scalar(select(Role).where(Role.name == "user"))
        assert user_role is not None
        db.add(
            User(
                email="scholar@example.org",
                full_name="Scholar One",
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
        secret_key="profile-a07-key-" + ("p" * 32),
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


def test_user_profile_update_orcid_validation_and_audit(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    anon = TestClient(app)

    redir = anon.get("/dashboard/profile", follow_redirects=False)
    assert redir.status_code == 303
    assert "next=%2Fdashboard%2Fprofile" in redir.headers["location"]
    assert anon.get("/api/v1/me/profile").status_code == 401

    client = TestClient(app)
    client.get("/auth/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    assert (
        client.post(
            "/auth/login",
            data={
                "_csrf_token": csrf,
                "email": "scholar@example.org",
                "password": "StrongPass!123",
            },
            follow_redirects=False,
        ).status_code
        == 303
    )
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or csrf

    assert client.get("/dashboard/profile").status_code == 200

    # Invalid ORCID rejected with 422.
    bad = client.post(
        "/dashboard/profile",
        data={
            "_csrf_token": csrf,
            "full_name": "Dr. Scholar One",
            "orcid": "not-an-orcid",
        },
    )
    assert bad.status_code == 422
    assert "ORCID" in bad.text

    # Full https://orcid.org/ URL normalized cleanly and saved.
    ok = client.post(
        "/dashboard/profile",
        data={
            "_csrf_token": csrf,
            "full_name": "Dr. Scholar One",
            "mobile": "+919876543210",
            "country": "India",
            "organization": "Example University",
            "department": "Pharmacology",
            "designation": "Associate Professor",
            "qualification": "Ph.D.",
            "orcid": "https://orcid.org/0000-0002-1825-009x",
            "bio": "Researcher focusing on translational bioanalytics.",
        },
    )
    assert ok.status_code == 200
    assert "0000-0002-1825-009X" in ok.text
    assert "Your profile has been updated." in ok.text

    # JSON PATCH updates academic bio while ignoring privileged fields.
    patch_resp = client.patch(
        "/api/v1/me/profile",
        json={
            "full_name": "Dr. Scholar Updated",
            "orcid": "0000-0002-1825-009X",
            "bio": "Updated API bio.",
            "roles": ["super_admin"],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert patch_resp.status_code == 200
    data = patch_resp.json()["data"]
    assert data["full_name"] == "Dr. Scholar Updated"
    assert data["roles"] == ["user"]
    assert data["orcid_url"] == "https://orcid.org/0000-0002-1825-009X"

    with session_factory() as db:
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert "user.profile.update" in actions

    engine.dispose()
