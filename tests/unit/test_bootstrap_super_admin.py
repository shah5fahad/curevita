"""Unit tests for idempotent startup super_admin bootstrap."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import create_db_engine
from app.core.security import verify_password
from app.main import create_app
from app.models.base import Base
from app.models.identity import Role, User
from app.scripts.seed import ensure_default_super_admin


def _cfg(tmp_path: Path, db_url: str, *, email: str = "", password: str = "", name: str = ""):
    return Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-bootstrap-secret-key-at-least-32-chars!",
        session_cookie_secure=False,
        upload_dir=str(tmp_path / "uploads"),
        log_dir=str(tmp_path / "logs"),
        seed_admin_email=email,
        seed_admin_password=password,
        seed_admin_name=name or "System Administrator",
    )


def test_bootstrap_skips_when_tables_missing(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'empty.db'}"
    engine = create_db_engine(db_url)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    try:
        cfg = _cfg(tmp_path, db_url, email="boss@example.org", password="StrongAdminPassword!1")
        with sf() as db:
            assert ensure_default_super_admin(db, app_settings=cfg) is False
    finally:
        engine.dispose()


def test_bootstrap_skips_without_env_credentials(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'no_env.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    try:
        cfg = _cfg(tmp_path, db_url)
        with sf() as db:
            assert ensure_default_super_admin(db, app_settings=cfg) is False
            assert db.query(User).count() == 0
    finally:
        engine.dispose()


def test_bootstrap_creates_once_via_lifespan_and_is_idempotent(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'startup.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    try:
        cfg1 = _cfg(
            tmp_path,
            db_url,
            email="Super@Example.org",
            password="Initial-Strong-Password-2026!",
            name="Default Super Admin",
        )
        app1 = create_app(cfg1, enable_trusted_hosts=False, db_session_factory=sf)
        with TestClient(app1) as client:
            assert client.get("/health").status_code in (200, 503)

        with sf() as db:
            user = db.scalar(select(User).where(User.email == "super@example.org"))
            assert user is not None
            assert user.full_name == "Default Super Admin"
            assert user.is_active is True
            assert user.email_verified is True
            assert user.has_role("super_admin")
            assert verify_password("Initial-Strong-Password-2026!", user.password_hash)

        # Second startup with different credentials must not duplicate or overwrite password.
        cfg2 = _cfg(
            tmp_path,
            db_url,
            email="other@example.org",
            password="Different-Password-2027!",
        )
        app2 = create_app(cfg2, enable_trusted_hosts=False, db_session_factory=sf)
        with TestClient(app2):
            pass

        with sf() as db:
            assert db.query(User).count() == 1
            user = db.scalar(select(User).where(User.email == "super@example.org"))
            assert user is not None
            assert verify_password("Initial-Strong-Password-2026!", user.password_hash)
    finally:
        engine.dispose()


def test_bootstrap_promotes_existing_non_admin_email(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'promote.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    try:
        with sf() as db:
            role = Role(name="user", description="Standard user")
            db.add(role)
            db.add(
                User(
                    full_name="Existing Owner",
                    email="owner@example.org",
                    password_hash="existing-hash",
                    is_active=True,
                    email_verified=True,
                    roles=[role],
                )
            )
            db.commit()

        cfg = _cfg(tmp_path, db_url, email="owner@example.org", password="IgnoredPassword!123")
        with sf() as db:
            assert ensure_default_super_admin(db, app_settings=cfg) is False
            owner = db.scalar(select(User).where(User.email == "owner@example.org"))
            assert owner is not None
            assert owner.has_role("super_admin")
            assert owner.password_hash == "existing-hash"
    finally:
        engine.dispose()
