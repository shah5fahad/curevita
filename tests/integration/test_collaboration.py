"""Integration tests for Collaboration & Institutional MoU pages, uploads, and tracking."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import create_db_engine, get_db
from app.core.middleware import CSRF_COOKIE_NAME, InMemoryRateLimiter
from app.main import create_app
from app.models.collaboration import CollaborationEnquiry
from app.scripts.seed import run_seed

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "collab.db"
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

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="collab-test-key-" + ("k" * 32),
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


def test_collaboration_pages_mou_upload_and_tracking(tmp_path: Path) -> None:
    app, engine, session_factory, upload_dir = _setup(tmp_path)
    client = TestClient(app)

    for path in (
        "/collaboration",
        "/collaboration/academic",
        "/collaboration/hospital",
        "/collaboration/laboratory",
        "/collaboration/industry",
        "/collaboration/mou",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Failed {path}"

    assert "Gold Research Partner" in client.get("/collaboration/mou").text
    assert len(client.get("/api/v1/collaboration").json()["data"]["tiers"]) == 4
    assert client.get("/api/v1/collaboration/academic").status_code == 200
    assert client.get("/collaboration/unknown").status_code == 404

    client.get("/collaboration/enquiry")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""

    sub = client.post(
        "/collaboration/enquiry",
        data={
            "_csrf_token": csrf,
            "collaboration_type": "mou",
            "tier": "gold",
            "institution_name": "Example Institute of Science",
            "contact_name": "Dr. A. Menon",
            "designation": "Dean of Research",
            "email": "dean@example.edu",
            "proposal_text": "Interested in a 3-year joint conference and internship MoU.",
        },
        files={"document": ("loi.pdf", _MINIMAL_PDF, "application/pdf")},
    )
    assert sub.status_code == 200
    assert "CRN-COL-" in sub.text
    assert len(list(upload_dir.rglob("*.pdf"))) == 1

    with session_factory() as db:
        row = db.scalar(
            select(CollaborationEnquiry).where(CollaborationEnquiry.email == "dean@example.edu")
        )
        assert row is not None
        ref_no = row.reference_no
        assert row.tier == "gold"
        assert len(row.attachment_ids_json) == 1

    trk_html = client.get(f"/collaboration/track?ref={ref_no}&email=dean@example.edu")
    assert trk_html.status_code == 200
    assert "Example Institute of Science" in trk_html.text

    trk_api = client.get(
        f"/api/v1/collaboration/enquiries/track?ref={ref_no}&email=dean@example.edu"
    )
    assert trk_api.status_code == 200
    assert trk_api.json()["data"]["tier"] == "gold"
    assert (
        client.get(
            f"/api/v1/collaboration/enquiries/track?ref={ref_no}&email=other@example.edu"
        ).status_code
        == 404
    )

    engine.dispose()
