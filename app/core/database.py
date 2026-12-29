"""SQLAlchemy 2.x engine and session management configured for SQLite (WAL + FK)."""

from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BASE_DIR, Settings, settings


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    """Apply required SQLite pragmas on every new DBAPI connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA temp_store=MEMORY")
    finally:
        cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a SQLAlchemy engine with SQLite safety settings when applicable."""
    url = database_url if database_url is not None else settings.resolved_database_url
    is_sqlite = url.startswith("sqlite")
    connect_args: dict[str, Any] = {"check_same_thread": False} if is_sqlite else {}

    if database_url is None and settings.is_sqlite:
        settings.ensure_directories()

    db_engine = create_engine(
        url,
        connect_args=connect_args,
        future=True,
        pool_pre_ping=True,
    )
    if is_sqlite:
        event.listen(db_engine, "connect", _configure_sqlite_pragmas)
    return db_engine


engine: Engine = create_db_engine()
SessionLocal: sessionmaker[Session] = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy session and always close it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_db_connection(db_engine: Engine | None = None) -> bool:
    """Verify database connectivity with a lightweight SELECT 1 query."""
    target = db_engine or engine
    with target.connect() as conn:
        result = conn.execute(text("SELECT 1")).scalar()
        return result == 1


def upgrade_database_to_head(app_settings: Settings | None = None) -> None:
    """Apply pending Alembic migrations up to head for the configured database."""
    from alembic import command
    from alembic.config import Config

    cfg = app_settings or settings
    cfg.ensure_directories()

    alembic_cfg = Config(str(BASE_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    alembic_cfg.attributes["configure_logger"] = False
    alembic_cfg.attributes["db_url"] = cfg.resolved_database_url
    command.upgrade(alembic_cfg, "head")
