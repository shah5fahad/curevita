"""FastAPI application factory and module-level ASGI app."""

import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

# Support direct execution (`python app/main.py`) by ensuring the project root is on sys.path.
if __package__ in (None, ""):
    _PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
    if _PROJECT_ROOT not in sys.path:
        sys.path.insert(0, _PROJECT_ROOT)

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.trustedhost import TrustedHostMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.api import system  # noqa: E402
from app.api.v1 import admin_audit as admin_audit_api  # noqa: E402
from app.api.v1 import admin_awards as admin_awards_api  # noqa: E402
from app.api.v1 import admin_books as admin_books_api  # noqa: E402
from app.api.v1 import admin_content as admin_content_api  # noqa: E402
from app.api.v1 import admin_dashboard as admin_dashboard_api  # noqa: E402
from app.api.v1 import admin_emails as admin_emails_api  # noqa: E402
from app.api.v1 import admin_events as admin_events_api  # noqa: E402
from app.api.v1 import admin_internships as admin_internships_api  # noqa: E402
from app.api.v1 import admin_laboratory as admin_laboratory_api  # noqa: E402
from app.api.v1 import admin_publications as admin_publications_api  # noqa: E402
from app.api.v1 import admin_reports as admin_reports_api  # noqa: E402
from app.api.v1 import admin_settings as admin_settings_api  # noqa: E402
from app.api.v1 import admin_users as admin_users_api  # noqa: E402
from app.api.v1 import applications as app_fw_api  # noqa: E402
from app.api.v1 import auth as auth_api  # noqa: E402
from app.api.v1 import awards as awards_api  # noqa: E402
from app.api.v1 import collaboration as collab_api  # noqa: E402
from app.api.v1 import dashboard as dashboard_api  # noqa: E402
from app.api.v1 import earn as earn_api  # noqa: E402
from app.api.v1 import education as edu_api  # noqa: E402
from app.api.v1 import events as events_api  # noqa: E402
from app.api.v1 import help as help_api  # noqa: E402
from app.api.v1 import incubator as incubator_api  # noqa: E402
from app.api.v1 import laboratory as lab_api  # noqa: E402
from app.api.v1 import public as public_api  # noqa: E402
from app.api.v1 import publishing as pub_api  # noqa: E402
from app.api.v1 import shop as shop_api  # noqa: E402
from app.core.config import Settings, settings  # noqa: E402
from app.core.database import SessionLocal, upgrade_database_to_head  # noqa: E402
from app.core.exceptions import register_exception_handlers  # noqa: E402
from app.core.logging import configure_logging  # noqa: E402
from app.core.middleware import (  # noqa: E402
    AuditHookCallback,
    AuditHookMiddleware,
    CSRFMiddleware,
    InMemoryRateLimiter,
    RateLimitMiddleware,
    RequestIDMiddleware,
    SecurityHeadersMiddleware,
)
from app.scripts.seed import ensure_default_super_admin, run_seed  # noqa: E402
from app.services.audit_service import make_audit_hook  # noqa: E402
from app.views import auth as auth_views  # noqa: E402
from app.views.admin import audit_logs as admin_audit_views  # noqa: E402
from app.views.admin import awards as admin_awards_views  # noqa: E402
from app.views.admin import books as admin_books_views  # noqa: E402
from app.views.admin import cms as admin_cms_views  # noqa: E402
from app.views.admin import collaboration as admin_collaboration_views  # noqa: E402
from app.views.admin import earn as admin_earn_views  # noqa: E402
from app.views.admin import emails as admin_emails_views  # noqa: E402
from app.views.admin import events as admin_events_views  # noqa: E402
from app.views.admin import help as admin_help_views  # noqa: E402
from app.views.admin import incubator as admin_incubator_views  # noqa: E402
from app.views.admin import internships as admin_internships_views  # noqa: E402
from app.views.admin import laboratory as admin_laboratory_views  # noqa: E402
from app.views.admin import publications as admin_publications_views  # noqa: E402
from app.views.admin import reports as admin_reports_views  # noqa: E402
from app.views.admin import settings as admin_settings_views  # noqa: E402
from app.views.admin import shop as admin_shop_views  # noqa: E402
from app.views.admin import users as admin_users_views  # noqa: E402
from app.views.public import apply as apply_views  # noqa: E402
from app.views.public import awards as awards_views  # noqa: E402
from app.views.public import collaboration as collab_views  # noqa: E402
from app.views.public import contact as contact_views  # noqa: E402
from app.views.public import earn as earn_views  # noqa: E402
from app.views.public import events as events_views  # noqa: E402
from app.views.public import free as free_views  # noqa: E402
from app.views.public import help as help_views  # noqa: E402
from app.views.public import incubator as incubator_views  # noqa: E402
from app.views.public import journals_books as jb_views  # noqa: E402
from app.views.public import laboratory as lab_views  # noqa: E402
from app.views.public import pages as pages_views  # noqa: E402
from app.views.public import programs as edu_views  # noqa: E402
from app.views.public import publishing as pub_views  # noqa: E402
from app.views.public import search as search_views  # noqa: E402
from app.views.public import shop as shop_views  # noqa: E402
from app.views.user import dashboard as dashboard_views  # noqa: E402
from app.views.user import earn as user_earn_views  # noqa: E402
from app.views.user import incubator as user_incubator_views  # noqa: E402

logger = logging.getLogger(__name__)
_STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(
    app_settings: Settings | None = None,
    *,
    rate_limiter: InMemoryRateLimiter | None = None,
    audit_hook: AuditHookCallback | None = None,
    enable_trusted_hosts: bool | None = None,
    db_session_factory: sessionmaker[Session] | None = None,
    auto_migrate: bool = False,
    auto_seed_dev: bool = False,
) -> FastAPI:
    """Build and configure a Curevita Research FastAPI application instance."""
    cfg = app_settings or settings

    def _init_logging() -> None:
        configure_logging(
            cfg.log_level,
            log_dir=cfg.resolved_log_dir,
            log_file=cfg.log_file,
            max_bytes=cfg.log_max_bytes,
            backup_count=cfg.log_backup_count,
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        _init_logging()
        cfg.ensure_directories()
        if auto_migrate:
            logger.info("Running Alembic migrations to head...")
            upgrade_database_to_head(cfg)
            logger.info("Database schema is up to date (head).")
        if db_session_factory is not None:
            with db_session_factory() as db:
                if auto_seed_dev and cfg.app_env == "development":
                    logger.info("APP_ENV=development: running idempotent database seed...")
                    summary = run_seed(
                        db,
                        admin_email=cfg.seed_admin_email,
                        admin_password=cfg.seed_admin_password,
                        admin_name=cfg.seed_admin_name,
                    )
                    logger.info("Development seed complete: %s", summary)
                else:
                    ensure_default_super_admin(db, app_settings=cfg)
        yield

    _init_logging()
    expose_docs = cfg.show_docs and not cfg.is_production

    app = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        debug=cfg.debug,
        docs_url="/docs" if expose_docs else None,
        redoc_url="/redoc" if expose_docs else None,
        openapi_url="/openapi.json" if expose_docs else None,
        lifespan=lifespan,
    )
    app.state.settings = cfg

    # Middleware execution order is LIFO (last registered runs first on incoming requests).
    app.add_middleware(AuditHookMiddleware, on_event=audit_hook)
    app.add_middleware(
        CSRFMiddleware,
        secret_key=cfg.secret_key,
        header_name=cfg.csrf_header_name,
        cookie_secure=cfg.session_cookie_secure,
        cookie_samesite=cfg.session_cookie_samesite,
    )
    app.add_middleware(RateLimitMiddleware, limiter=rate_limiter)
    app.add_middleware(SecurityHeadersMiddleware, app_settings=cfg)

    use_trusted_hosts = cfg.is_production if enable_trusted_hosts is None else enable_trusted_hosts
    if use_trusted_hosts and cfg.allowed_hosts:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=cfg.allowed_hosts)

    app.add_middleware(RequestIDMiddleware)

    register_exception_handlers(app)

    if _STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

    app.include_router(system.router)
    app.include_router(auth_api.router)
    app.include_router(public_api.router)
    app.include_router(lab_api.router)
    app.include_router(edu_api.router)
    app.include_router(collab_api.router)
    app.include_router(pub_api.router)
    app.include_router(shop_api.router)
    app.include_router(app_fw_api.router)
    app.include_router(events_api.router)
    app.include_router(help_api.router)
    app.include_router(incubator_api.router)
    app.include_router(awards_api.router)
    app.include_router(dashboard_api.router)
    app.include_router(earn_api.router)
    app.include_router(admin_audit_api.router)
    app.include_router(admin_awards_api.router)
    app.include_router(admin_books_api.router)
    app.include_router(admin_content_api.router)
    app.include_router(admin_dashboard_api.router)
    app.include_router(admin_emails_api.router)
    app.include_router(admin_events_api.router)
    app.include_router(admin_internships_api.router)
    app.include_router(admin_laboratory_api.router)
    app.include_router(admin_publications_api.router)
    app.include_router(admin_reports_api.router)
    app.include_router(admin_settings_api.router)
    app.include_router(admin_users_api.router)
    app.include_router(auth_views.router)
    app.include_router(pages_views.router)
    app.include_router(lab_views.router)
    app.include_router(edu_views.router)
    app.include_router(collab_views.router)
    app.include_router(pub_views.router)
    app.include_router(jb_views.router)
    app.include_router(events_views.router)
    app.include_router(free_views.router)
    app.include_router(help_views.router)
    app.include_router(incubator_views.router)
    app.include_router(awards_views.router)
    app.include_router(apply_views.router)
    app.include_router(dashboard_views.router)
    app.include_router(user_earn_views.router)
    app.include_router(user_incubator_views.router)
    app.include_router(search_views.router)
    app.include_router(shop_views.router)
    app.include_router(contact_views.router)
    app.include_router(earn_views.router)
    app.include_router(admin_audit_views.router)
    app.include_router(admin_awards_views.router)
    app.include_router(admin_books_views.router)
    app.include_router(admin_cms_views.router)
    app.include_router(admin_collaboration_views.router)
    app.include_router(admin_earn_views.router)
    app.include_router(admin_emails_views.router)
    app.include_router(admin_events_views.router)
    app.include_router(admin_help_views.router)
    app.include_router(admin_incubator_views.router)
    app.include_router(admin_internships_views.router)
    app.include_router(admin_laboratory_views.router)
    app.include_router(admin_publications_views.router)
    app.include_router(admin_reports_views.router)
    app.include_router(admin_settings_views.router)
    app.include_router(admin_shop_views.router)
    app.include_router(admin_users_views.router)
    return app


app = create_app(
    audit_hook=make_audit_hook(SessionLocal),
    db_session_factory=SessionLocal,
    auto_migrate=True,
    auto_seed_dev=True,
)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=settings.debug)
