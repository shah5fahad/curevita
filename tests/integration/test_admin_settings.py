"""Integration tests for Phase 6 ADM26 Website Settings (super_admin only, journal links)."""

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
from app.models.settings import JournalReference
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_settings_adm26.db"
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
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        admin_role = db.scalar(select(Role).where(Role.name == "admin"))
        super_role = db.scalar(select(Role).where(Role.name == "super_admin"))
        assert all((user_role, editor_role, admin_role, super_role))

        db.add_all(
            [
                User(
                    email="user@example.org",
                    full_name="Regular User",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[user_role],
                ),
                User(
                    email="editor@example.org",
                    full_name="Editor User",
                    password_hash=hash_password("EditorPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[editor_role],
                ),
                User(
                    email="admin@example.org",
                    full_name="Admin User",
                    password_hash=hash_password("AdminPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[admin_role],
                ),
                User(
                    email="super@example.org",
                    full_name="Super Admin",
                    password_hash=hash_password("SuperPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[super_role],
                ),
            ]
        )
        db.commit()
        fhima = db.scalar(select(JournalReference).where(JournalReference.code == "FHIMA"))
        assert fhima is not None
        fhima_id = fhima.id

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm26-secret-key-at-least-32-chars!!",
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
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return app, engine, session_factory, fhima_id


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


def test_admin_settings_restricted_to_super_admin(tmp_path: Path) -> None:
    app, engine, _sf, _fhima_id = _setup(tmp_path)
    try:
        anon = TestClient(app)
        redir = anon.get("/admin/settings", follow_redirects=False)
        assert redir.status_code == 303
        assert "/admin/login" in redir.headers["location"]
        assert anon.get("/api/v1/admin/settings").status_code == 401

        for path, email, pw in (
            ("/api/v1/auth/login", "user@example.org", "StrongPass!123"),
            ("/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123"),
            ("/api/v1/admin/auth/login", "admin@example.org", "AdminPass!123"),
        ):
            client = TestClient(app)
            _login(client, path, email, pw)
            assert client.get("/admin/settings").status_code == 403
            assert client.get("/api/v1/admin/settings").status_code == 403
    finally:
        engine.dispose()


def test_admin_settings_crud_validation_and_journals(tmp_path: Path) -> None:
    app, engine, session_factory, fhima_id = _setup(tmp_path)
    try:
        sup = TestClient(app)
        csrf = _login(sup, "/api/v1/admin/auth/login", "super@example.org", "SuperPass!123")

        # Initial HTML & API render
        page = sup.get("/admin/settings")
        assert page.status_code == 200
        assert "journals_site_url" in page.text
        assert "FHIMA" in page.text

        listed = sup.get("/api/v1/admin/settings")
        assert listed.status_code == 200
        assert len(listed.json()["data"]["journals"]) >= 5

        # Validation: journals_site_url must start with https://
        bad_url = sup.patch(
            "/api/v1/admin/settings/journals_site_url",
            headers={"X-CSRF-Token": csrf},
            json={"value": "http://insecure.example.com"},
        )
        assert bad_url.status_code == 400

        # Validation: bad social_links JSON URL rejected
        bad_social = sup.patch(
            "/api/v1/admin/settings/social_links",
            headers={"X-CSRF-Token": csrf},
            json={"value": '{"linkedin":"javascript:alert(1)"}'},
        )
        assert bad_social.status_code == 400

        # Bulk update core settings via HTML form
        bulk = sup.post(
            "/admin/settings/bulk",
            data={
                "_csrf_token": csrf,
                "setting__site_name": "Curevita Research Org",
                "public__site_name": "1",
                "setting__journals_site_url": "https://curevitajournals.com",
                "public__journals_site_url": "1",
            },
            follow_redirects=False,
        )
        assert bulk.status_code == 303
        # Live reflection in public homepage
        assert "Curevita Research Org" in sup.get("/").text

        # Core settings cannot be deleted
        core_del = sup.delete(
            "/api/v1/admin/settings/journals_site_url",
            headers={"X-CSRF-Token": csrf},
        )
        assert core_del.status_code == 400

        # Create custom int setting, reject invalid int, then delete it
        bad_int = sup.post(
            "/api/v1/admin/settings",
            headers={"X-CSRF-Token": csrf},
            json={"key": "max_home_cards", "value": "not-an-int", "value_type": "int"},
        )
        assert bad_int.status_code == 400

        created = sup.post(
            "/api/v1/admin/settings",
            headers={"X-CSRF-Token": csrf},
            json={
                "key": "max_home_cards",
                "value": "8",
                "value_type": "int",
                "is_public": True,
                "description": "Cards on home grid",
            },
        )
        assert created.status_code == 200
        assert created.json()["data"]["value"] == "8"

        deleted = sup.delete(
            "/api/v1/admin/settings/max_home_cards",
            headers={"X-CSRF-Token": csrf},
        )
        assert deleted.status_code == 200

        # Quick-update external journal links (HTTPS enforced)
        bad_j = sup.post(
            f"/admin/settings/journals/{fhima_id}",
            data={"_csrf_token": csrf, "home_url": "http://bad.example.com"},
            follow_redirects=False,
        )
        assert bad_j.status_code == 303
        assert "err=" in bad_j.headers["location"]

        good_j = sup.post(
            f"/admin/settings/journals/{fhima_id}",
            data={
                "_csrf_token": csrf,
                "home_url": "https://curevitajournals.com/fhim/home",
                "submission_url": "https://curevitajournals.com/login",
                "is_active": "1",
                "is_featured": "1",
            },
            follow_redirects=False,
        )
        assert good_j.status_code == 303
        assert "msg=" in good_j.headers["location"]

        with session_factory() as db:
            actions = {a.action for a in db.scalars(select(AuditLog)).all()}
            assert {
                "admin.settings.bulk_update",
                "admin.settings.create",
                "admin.settings.delete",
                "journal_reference.update",
            }.issubset(actions)
    finally:
        engine.dispose()
