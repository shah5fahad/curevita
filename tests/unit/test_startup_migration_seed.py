"""Unit tests for automatic Alembic upgrade and dev-only seeding on startup."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import BASE_DIR, Settings
from app.core.database import create_db_engine
from app.main import create_app
from app.models.identity import Role, User
from app.models.settings import JournalReference, SiteSetting


def _cfg(
    tmp_path: Path,
    db_url: str,
    *,
    app_env: str = "development",
    email: str = "admin@example.org",
    password: str = "",
    name: str = "Dev Admin",
) -> Settings:
    return Settings(
        app_env=app_env,
        debug=False,
        database_url=db_url,
        secret_key="test-startup-migration-secret-key-32-chars!",
        session_cookie_secure=(app_env == "production"),
        upload_dir=str(tmp_path / "uploads"),
        log_dir=str(tmp_path / "logs"),
        seed_admin_email=email,
        seed_admin_password=password,
        seed_admin_name=name,
    )


def _alembic_head_revision() -> str:
    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    assert head is not None
    return head


def test_startup_migrates_and_seeds_in_development_idempotently(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'dev.db').as_posix()}"
    cfg = _cfg(tmp_path, db_url, app_env="development", password="StrongAdminPassword!1")
    engine = create_db_engine(db_url)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    expected_head = _alembic_head_revision()

    try:
        app1 = create_app(
            cfg,
            enable_trusted_hosts=False,
            db_session_factory=sf,
            auto_migrate=True,
            auto_seed_dev=True,
        )
        with TestClient(app1) as client:
            assert client.get("/health").status_code == 200

        with engine.connect() as conn:
            current_rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            assert current_rev == expected_head

        with sf() as db:
            assert len(db.scalars(select(Role)).all()) == 5
            assert len(db.scalars(select(JournalReference)).all()) == 5
            assert len(db.scalars(select(SiteSetting)).all()) >= 7
            admin = db.scalar(select(User).where(User.email == "admin@example.org"))
            assert admin is not None
            assert admin.full_name == "Dev Admin"
            assert admin.has_role("super_admin")
            initial_settings_count = len(db.scalars(select(SiteSetting)).all())

        # Restarting again should remain at head and not duplicate seeded records.
        app2 = create_app(
            cfg,
            enable_trusted_hosts=False,
            db_session_factory=sf,
            auto_migrate=True,
            auto_seed_dev=True,
        )
        with TestClient(app2) as client:
            assert client.get("/health").status_code == 200

        with sf() as db:
            assert len(db.scalars(select(Role)).all()) == 5
            assert len(db.scalars(select(JournalReference)).all()) == 5
            assert len(db.scalars(select(SiteSetting)).all()) == initial_settings_count
            assert len(db.scalars(select(User)).all()) == 1
    finally:
        engine.dispose()


def test_startup_migrates_without_dev_seed_outside_development(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'staging.db').as_posix()}"
    cfg = _cfg(tmp_path, db_url, app_env="staging", password="StrongAdminPassword!1")
    engine = create_db_engine(db_url)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    expected_head = _alembic_head_revision()

    try:
        app = create_app(
            cfg,
            enable_trusted_hosts=False,
            db_session_factory=sf,
            auto_migrate=True,
            auto_seed_dev=True,
        )
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200

        with engine.connect() as conn:
            current_rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            assert current_rev == expected_head

        with sf() as db:
            # Staging skips full dev seed (no journals/site settings), only ensures super_admin.
            assert len(db.scalars(select(JournalReference)).all()) == 0
            assert len(db.scalars(select(SiteSetting)).all()) == 0
            admin = db.scalar(select(User).where(User.email == "admin@example.org"))
            assert admin is not None
            assert admin.has_role("super_admin")
    finally:
        engine.dispose()
