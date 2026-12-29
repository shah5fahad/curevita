"""Integration tests for Phase 6 ADM03 Admin User Management (roles, status, RBAC, CSV)."""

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
from app.models.identity import Role, User, UserSession, user_roles
from app.models.platform import AuditLog
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_users_adm03.db"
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

        alice = User(
            email="alice@example.org",
            full_name="Dr. Alice Verma",
            organization="BioTech Lab",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        formula_user = User(
            email="=formula@example.org",
            full_name="+Formula User",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=False,
            roles=[user_role],
        )
        editor = User(
            email="editor@example.org",
            full_name="Editor User",
            password_hash=hash_password("EditorPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        admin = User(
            email="admin@example.org",
            full_name="Admin User",
            password_hash=hash_password("AdminPass!123"),
            is_active=True,
            email_verified=True,
            roles=[admin_role],
        )
        super_admin = User(
            email="super@example.org",
            full_name="Super Admin User",
            password_hash=hash_password("SuperPass!123"),
            is_active=True,
            email_verified=True,
            roles=[super_role],
        )
        db.add_all([alice, formula_user, editor, admin, super_admin])
        db.commit()
        ids = {
            "alice": alice.id,
            "formula": formula_user.id,
            "editor": editor.id,
            "admin": admin.id,
            "super": super_admin.id,
        }

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm03-secret-key-at-least-32-chars!!",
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
    return app, engine, session_factory, ids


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


def test_admin_users_rbac_boundaries(tmp_path: Path) -> None:
    app, engine, _sf, ids = _setup(tmp_path)
    try:
        anon = TestClient(app)
        redir = anon.get("/admin/users", follow_redirects=False)
        assert redir.status_code == 303
        assert "/admin/login" in redir.headers["location"]
        assert anon.get("/api/v1/admin/users").status_code == 401

        # Regular user & editor cannot manage users
        for path, email, pw in (
            ("/api/v1/auth/login", "alice@example.org", "StrongPass!123"),
            ("/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123"),
        ):
            client = TestClient(app)
            _login(client, path, email, pw)
            assert client.get("/admin/users").status_code == 403
            assert client.get("/api/v1/admin/users").status_code == 403

        # Admin can view/list/export users, but cannot modify roles or deactivate super_admin
        admin_client = TestClient(app)
        csrf = _login(
            admin_client, "/api/v1/admin/auth/login", "admin@example.org", "AdminPass!123"
        )
        assert admin_client.get("/admin/users").status_code == 200
        assert admin_client.get("/api/v1/admin/users").status_code == 200
        assert admin_client.get(f"/admin/users/{ids['alice']}").status_code == 200

        role_denied_api = admin_client.patch(
            f"/api/v1/admin/users/{ids['alice']}/roles",
            headers={"X-CSRF-Token": csrf},
            json={"roles": ["editor"]},
        )
        assert role_denied_api.status_code == 403

        role_denied_html = admin_client.post(
            f"/admin/users/{ids['alice']}/roles",
            data={"_csrf_token": csrf, "roles": ["editor"]},
            follow_redirects=False,
        )
        assert role_denied_html.status_code == 403

        super_touch_denied = admin_client.patch(
            f"/api/v1/admin/users/{ids['super']}/status",
            headers={"X-CSRF-Token": csrf},
            json={"is_active": False, "reason": "Unauthorized attempt"},
        )
        assert super_touch_denied.status_code == 403
    finally:
        engine.dispose()


def test_admin_users_status_roles_sessions_and_export(tmp_path: Path) -> None:
    app, engine, session_factory, ids = _setup(tmp_path)
    try:
        # Alice signs in so she has an active server-side session
        alice_client = TestClient(app)
        _login(alice_client, "/api/v1/auth/login", "alice@example.org", "StrongPass!123")
        assert alice_client.get("/api/v1/me/profile").status_code == 200

        # Super admin signs in
        sup = TestClient(app)
        csrf = _login(sup, "/api/v1/admin/auth/login", "super@example.org", "SuperPass!123")

        # Search, filter & verify password_hash is never exposed
        listed = sup.get("/api/v1/admin/users?q=BioTech&role=user&status=active&verified=yes")
        assert listed.status_code == 200
        body = listed.json()
        assert body["meta"]["total"] == 1
        assert body["data"][0]["email"] == "alice@example.org"
        assert "password_hash" not in body["data"][0]

        # Cannot deactivate self or last active super_admin
        self_deact = sup.patch(
            f"/api/v1/admin/users/{ids['super']}/status",
            headers={"X-CSRF-Token": csrf},
            json={"is_active": False},
        )
        assert self_deact.status_code == 400

        # Deactivate Alice -> revokes her active session immediately
        deact = sup.patch(
            f"/api/v1/admin/users/{ids['alice']}/status",
            headers={"X-CSRF-Token": csrf},
            json={"is_active": False, "reason": "Temporary hold"},
        )
        assert deact.status_code == 200
        assert deact.json()["data"]["is_active"] is False
        assert alice_client.get("/api/v1/me/profile").status_code == 401

        with session_factory() as db:
            active_sessions = (
                db.query(UserSession)
                .filter(UserSession.user_id == ids["alice"], UserSession.revoked_at.is_(None))
                .count()
            )
            assert active_sessions == 0

        # Reactivate Alice via HTML form
        react = sup.post(
            f"/admin/users/{ids['alice']}/status",
            data={"_csrf_token": csrf, "is_active": "true", "reason": "Hold lifted"},
            follow_redirects=False,
        )
        assert react.status_code == 303
        assert sup.get(f"/api/v1/admin/users/{ids['alice']}").json()["data"]["user"]["is_active"]

        # Role guardrails: cannot remove own super_admin or pass unknown role
        self_demote = sup.patch(
            f"/api/v1/admin/users/{ids['super']}/roles",
            headers={"X-CSRF-Token": csrf},
            json={"roles": ["admin"]},
        )
        assert self_demote.status_code == 400

        bad_role = sup.patch(
            f"/api/v1/admin/users/{ids['alice']}/roles",
            headers={"X-CSRF-Token": csrf},
            json={"roles": ["nonexistent_role"]},
        )
        assert bad_role.status_code == 400

        # Super admin promotes Alice to editor + reviewer
        promoted = sup.patch(
            f"/api/v1/admin/users/{ids['alice']}/roles",
            headers={"X-CSRF-Token": csrf},
            json={"roles": ["editor", "reviewer"]},
        )
        assert promoted.status_code == 200
        assert set(promoted.json()["data"]["roles"]) == {"editor", "reviewer"}

        # Check assigned_by persisted and audit logs recorded
        with session_factory() as db:
            links = db.execute(
                select(user_roles.c.assigned_by).where(user_roles.c.user_id == ids["alice"])
            ).all()
            assert len(links) == 2
            assert all(row[0] == ids["super"] for row in links)

            actions = {
                a.action
                for a in db.scalars(
                    select(AuditLog).where(
                        AuditLog.entity_type == "user", AuditLog.entity_id == ids["alice"]
                    )
                ).all()
            }
            assert {
                "admin.user.deactivate",
                "admin.user.activate",
                "admin.user.roles_update",
            }.issubset(actions)

        # CSV export neutralizes formula injection
        csv_resp = sup.get("/admin/users/export")
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["content-type"]
        assert "'=formula@example.org" in csv_resp.text
        assert "'+Formula User" in csv_resp.text

        # Detail & list HTML render cleanly
        list_html = sup.get("/admin/users")
        assert list_html.status_code == 200
        assert "Dr. Alice Verma" in list_html.text
        assert "super_admin" in list_html.text

        detail_html = sup.get(f"/admin/users/{ids['alice']}")
        assert detail_html.status_code == 200
        assert "Save Roles" in detail_html.text
        assert "Hold lifted" in detail_html.text
    finally:
        engine.dispose()
