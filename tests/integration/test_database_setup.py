"""Integration tests for SQLite engine pragmas, migrations, base mixins, and seed script."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.database import check_db_connection, create_db_engine
from app.models.identity import Permission, Role, User
from app.models.settings import JournalReference, SiteSetting
from app.scripts.seed import run_seed


def _alembic_config(db_url: str) -> Config:
    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={db_url}"]})()
    return cfg


def test_sqlite_pragmas_enabled(tmp_path: Path) -> None:
    db_file = tmp_path / "pragmas.db"
    test_engine = create_db_engine(f"sqlite:///{db_file}")
    try:
        assert check_db_connection(test_engine) is True
        with test_engine.connect() as conn:
            assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
            assert conn.execute(text("PRAGMA journal_mode")).scalar().lower() == "wal"
            assert conn.execute(text("PRAGMA busy_timeout")).scalar() == 5000
    finally:
        test_engine.dispose()


def test_migration_cycle_and_idempotent_seed(tmp_path: Path) -> None:
    db_file = tmp_path / "cycle.db"
    db_url = f"sqlite:///{db_file}"
    cfg = _alembic_config(db_url)

    command.upgrade(cfg, "head")
    test_engine = create_db_engine(db_url)
    session_factory = sessionmaker(bind=test_engine, future=True)

    try:
        with session_factory() as db:
            first = run_seed(
                db,
                admin_email="admin@example.org",
                admin_password="VeryStrong-Test-Password-2026!",
            )
            assert first["roles"] == 5
            assert first["settings_created"] >= 7
            assert first["journals_created"] == 5
            assert first["admin_created"] is True

            # Running seed twice must be idempotent.
            second = run_seed(
                db,
                admin_email="admin@example.org",
                admin_password="VeryStrong-Test-Password-2026!",
            )
            assert second["settings_created"] == 0
            assert second["journals_created"] == 0
            assert second["admin_created"] is False

            assert len(db.scalars(select(Role)).all()) == 5
            assert len(db.scalars(select(Permission)).all()) >= 15
            assert len(db.scalars(select(SiteSetting)).all()) >= 7

            fhima = db.scalar(select(JournalReference).where(JournalReference.code == "FHIMA"))
            assert fhima is not None
            assert fhima.slug_external == "fhim"
            assert fhima.home_url == "https://curevitajournals.com/fhim/home"

            admin = db.scalar(select(User).where(User.email == "admin@example.org"))
            assert admin is not None
            assert admin.has_role("super_admin") is True
            assert admin.password_hash.startswith("$argon2id$")

            # Soft-delete mixin behavior.
            assert admin.is_deleted is False
            admin.soft_delete()
            assert admin.is_deleted is True
            admin.restore()
            assert admin.is_deleted is False

            # Foreign-key enforcement check.
            with pytest.raises(IntegrityError):
                db.execute(text("INSERT INTO user_roles (user_id, role_id) VALUES (99999, 99999)"))
                db.commit()
            db.rollback()
    finally:
        test_engine.dispose()

    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
