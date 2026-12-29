"""Integration tests for Phase 5 A15 Support Tickets (create, reply, close, IDOR)."""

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
from app.models.support import SupportTicket
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "support_a15.db"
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
        secret_key="support-a15-key-" + ("t" * 32),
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


def test_support_tickets_create_reply_close_and_idor(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    anon = TestClient(app)

    redir = anon.get("/dashboard/support", follow_redirects=False)
    assert redir.status_code == 303
    assert "next=%2Fdashboard%2Fsupport" in redir.headers["location"]

    alice = TestClient(app)
    a_csrf = _login(alice, "alice@example.org", "StrongPass!123")
    assert alice.get("/dashboard/support").status_code == 200

    created = alice.post(
        "/dashboard/support",
        data={
            "_csrf_token": a_csrf,
            "subject": "Question about certificate name",
            "category": "application",
            "priority": "high",
            "body": "Please verify spelling on my upcoming certificate.",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303

    with session_factory() as db:
        tkt = db.scalar(select(SupportTicket).limit(1))
        assert tkt is not None
        tkt_id = tkt.id

    detail = alice.get(f"/dashboard/support/{tkt_id}")
    assert detail.status_code == 200
    assert "CRN-TKT-" in detail.text
    assert "Question about certificate name" in detail.text

    # Reply works while open.
    reply_ok = alice.post(
        f"/dashboard/support/{tkt_id}/reply",
        data={"_csrf_token": a_csrf, "body": "Following up with my ORCID."},
        follow_redirects=False,
    )
    assert reply_ok.status_code == 303
    assert "Following up with my ORCID." in alice.get(f"/dashboard/support/{tkt_id}").text

    # Bob cannot view, reply, or close Alice's ticket (404 IDOR guard).
    bob = TestClient(app)
    b_csrf = _login(bob, "bob@example.org", "StrongPass!123")
    assert bob.get(f"/dashboard/support/{tkt_id}").status_code == 404
    assert (
        bob.post(
            f"/dashboard/support/{tkt_id}/reply",
            data={"_csrf_token": b_csrf, "body": "spoof"},
        ).status_code
        == 404
    )
    assert (
        bob.post(f"/dashboard/support/{tkt_id}/close", data={"_csrf_token": b_csrf}).status_code
        == 404
    )

    # Close ticket and confirm further replies return 400.
    closed = alice.post(
        f"/dashboard/support/{tkt_id}/close",
        data={"_csrf_token": a_csrf},
        follow_redirects=False,
    )
    assert closed.status_code == 303
    blocked = alice.post(
        f"/dashboard/support/{tkt_id}/reply",
        data={"_csrf_token": a_csrf, "body": "trying after close"},
    )
    assert blocked.status_code == 400

    engine.dispose()
