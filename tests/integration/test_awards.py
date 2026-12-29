"""Integration tests for Phase 4 Awards & Nominations (P08, P65–P74)."""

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
from app.models.awards import Nomination
from app.models.identity import Role, User
from app.models.payments import PaymentRecord
from app.scripts.seed import run_seed

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "awards.db"
    db_url = f"sqlite:///{db_file}"
    upload_dir = tmp_path / "uploads"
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
        db.add(
            User(
                email="nominator@example.org",
                full_name="Dr. Nominator",
                password_hash=hash_password("StrongPass!123"),
                is_active=True,
                email_verified=True,
                roles=[user_role],
            )
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="awards-test-key-" + ("a" * 32),
        database_url=db_url,
        upload_dir=upload_dir,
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
    return app, engine, session_factory, upload_dir


def test_awards_pages_nomination_upload_tracking_and_winners(tmp_path: Path) -> None:
    app, engine, session_factory, upload_dir = _setup(tmp_path)
    client = TestClient(app)

    slug = "curevita-research-excellence-awards-2027"
    for path in (
        "/awards",
        "/awards/categories",
        "/awards/honorary-doctorate",
        "/awards/track",
        "/awards/winners",
        "/awards/winners?year=2026",
        f"/awards/{slug}",
    ):
        assert client.get(path).status_code == 200, f"Failed {path}"

    assert client.get("/awards/missing-award").status_code == 404
    assert len(client.get("/api/v1/awards").json()["data"]) == 3
    assert len(client.get("/api/v1/awards/winners?year=2026").json()["data"]["items"]) == 1
    assert f"/awards/{slug}" in client.get("/sitemap.xml").text

    # Nomination requires authentication.
    redir = client.get(f"/awards/{slug}/nominate", follow_redirects=False)
    assert redir.status_code == 303
    assert "/auth/login" in redir.headers["location"]

    # Log in and submit an institutional nomination with dossier upload.
    client.get("/auth/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    assert (
        client.post(
            "/auth/login",
            data={
                "_csrf_token": csrf,
                "email": "nominator@example.org",
                "password": "StrongPass!123",
            },
            follow_redirects=False,
        ).status_code
        == 303
    )
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or csrf

    assert client.get(f"/awards/{slug}/nominate").status_code == 200
    nom_resp = client.post(
        f"/awards/{slug}/nominate",
        data={
            "_csrf_token": csrf,
            "nominee_type": "institution",
            "nominee_name": "Example Biomedical Institute",
            "nominee_email": "award@example.edu",
            "organization": "Example Biomedical Institute",
            "statement": "Sustained excellence in translational research and training.",
        },
        files={"document": ("dossier.pdf", _MINIMAL_PDF, "application/pdf")},
    )
    assert nom_resp.status_code == 200
    assert "CRN-NOM-" in nom_resp.text
    assert len(list(upload_dir.rglob("*.pdf"))) == 1

    with session_factory() as db:
        nom = db.scalar(select(Nomination).where(Nomination.nominee_email == "award@example.edu"))
        assert nom is not None and nom.application_id is not None
        nom_ref = nom.reference_no
        pay = db.scalar(
            select(PaymentRecord).where(
                PaymentRecord.payable_type == "nomination",
                PaymentRecord.payable_id == nom.id,
            )
        )
        assert pay is not None and pay.status == "pending"

    # Tracking works for matching email and returns 404 otherwise.
    trk = client.get(f"/awards/track?ref={nom_ref}&email=award@example.edu")
    assert trk.status_code == 200
    assert "Example Biomedical Institute" in trk.text
    assert (
        client.get(
            f"/api/v1/awards/nominations/track?ref={nom_ref}&email=other@example.edu"
        ).status_code
        == 404
    )

    assert len(client.get("/api/v1/me/nominations").json()["data"]) == 1

    engine.dispose()
