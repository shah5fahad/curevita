"""Integration tests for Phase 5 Event & Internship Registration Views."""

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
from app.models.education import Program, ProgramApplication
from app.models.events import Event, EventRegistration
from app.models.identity import Role, User
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "regs_p5.db"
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
        ev = db.scalar(select(Event).limit(1))
        prog = db.scalar(select(Program).limit(1))
        assert user_role and ev and prog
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
        db.add(
            EventRegistration(
                reference_no="CRN-EVT-2026-00001",
                event_id=ev.id,
                user_id=alice.id,
                ticket_type="delegate",
                participant_name="Alice",
                participant_email="alice@example.org",
                attendance_status="registered",
            )
        )
        db.add(
            ProgramApplication(
                reference_no="CRN-INT-2026-00001",
                program_id=prog.id,
                user_id=alice.id,
                full_name="Alice",
                email="alice@example.org",
                qualification="pg",
                is_eligible=True,
                status="submitted",
            )
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="regs-p5-key-" + ("r" * 32),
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
    return app, engine


def _login(client: TestClient, email: str, password: str) -> None:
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


def test_my_registrations_views_and_isolation(tmp_path: Path) -> None:
    app, engine = _setup(tmp_path)
    anon = TestClient(app)

    redir = anon.get("/dashboard/registrations", follow_redirects=False)
    assert redir.status_code == 303
    assert "next=%2Fdashboard%2Fregistrations" in redir.headers["location"]

    alice = TestClient(app)
    _login(alice, "alice@example.org", "StrongPass!123")
    page = alice.get("/dashboard/registrations")
    assert page.status_code == 200
    assert "CRN-EVT-2026-00001" in page.text
    assert "CRN-INT-2026-00001" in page.text

    bob = TestClient(app)
    _login(bob, "bob@example.org", "StrongPass!123")
    bob_page = bob.get("/dashboard/registrations")
    assert bob_page.status_code == 200
    assert "CRN-EVT-2026-00001" not in bob_page.text
    assert "CRN-INT-2026-00001" not in bob_page.text

    engine.dispose()
