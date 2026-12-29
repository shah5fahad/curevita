"""Integration tests for Phase 5 A14 Notifications & email preferences."""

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
from app.models.platform import Notification, NotificationPreference
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "notif_a14.db"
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
        alice = User(
            email="alice@example.org",
            full_name="Alice",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        bob = User(
            email="bob@example.org",
            full_name="Bob",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        db.add_all([alice, bob])
        db.flush()
        n1 = Notification(user_id=alice.id, title="Alert One", body="First unread", is_read=False)
        n2 = Notification(user_id=alice.id, title="Alert Two", body="Second unread", is_read=False)
        db.add_all([n1, n2])
        db.commit()
        n1_id = n1.id
        alice_id = alice.id

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="notif-a14-key-" + ("n" * 32),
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
    return app, engine, session_factory, n1_id, alice_id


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


def test_notifications_read_preferences_and_isolation(tmp_path: Path) -> None:
    app, engine, session_factory, n1_id, alice_id = _setup(tmp_path)
    anon = TestClient(app)

    redir = anon.get("/dashboard/notifications", follow_redirects=False)
    assert redir.status_code == 303
    assert "next=%2Fdashboard%2Fnotifications" in redir.headers["location"]

    alice = TestClient(app)
    a_csrf = _login(alice, "alice@example.org", "StrongPass!123")
    page = alice.get("/dashboard/notifications")
    assert page.status_code == 200
    assert "Alert One" in page.text
    assert "Alert Two" in page.text

    # Bob cannot mark Alice's notification read (404 IDOR guard).
    bob = TestClient(app)
    b_csrf = _login(bob, "bob@example.org", "StrongPass!123")
    assert (
        bob.post(f"/dashboard/notifications/{n1_id}/read", data={"_csrf_token": b_csrf}).status_code
        == 404
    )

    # Mark single notification read; unread filter now hides Alert One.
    alice.post(
        f"/dashboard/notifications/{n1_id}/read",
        data={"_csrf_token": a_csrf},
        follow_redirects=False,
    )
    unread_page = alice.get("/dashboard/notifications?unread=1")
    assert "Alert One" not in unread_page.text
    assert "Alert Two" in unread_page.text

    # Mark all read.
    alice.post(
        "/dashboard/notifications/read-all",
        data={"_csrf_token": a_csrf},
        follow_redirects=False,
    )
    assert "0 unread alert" in alice.get("/dashboard/notifications").text

    # Save email preferences.
    alice.post(
        "/dashboard/notifications/preferences",
        data={
            "_csrf_token": a_csrf,
            "email_application_alerts": "true",
        },
        follow_redirects=False,
    )
    with session_factory() as db:
        prefs = db.scalar(
            select(NotificationPreference).where(NotificationPreference.user_id == alice_id)
        )
        assert prefs is not None
        assert prefs.email_application_alerts is True
        assert prefs.email_event_alerts is False
        assert prefs.email_newsletter is False

    engine.dispose()
