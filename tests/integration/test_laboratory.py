"""Integration tests for R&D and Laboratory catalog, detail pages, uploads, and tracking."""

from decimal import Decimal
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
from app.models.laboratory import LabEnquiry, Quotation
from app.scripts.seed import run_seed

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "lab.db"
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
        first = run_seed(db)
        assert first["lab_services_created"] == 6
        second = run_seed(db)
        assert second["lab_services_created"] == 0

        user_role = db.query(Role).filter_by(name="user").one()
        db.add(
            User(
                full_name="Dr. Lab User",
                email="labuser@example.org",
                password_hash=hash_password("LabUser-Passphrase-2026!"),
                email_verified=True,
                is_active=True,
                roles=[user_role],
            )
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="lab-test-secret-" + ("l" * 32),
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


def test_lab_catalog_and_all_six_detail_pages(tmp_path: Path) -> None:
    app, engine, _sf, _upload_dir = _setup(tmp_path)
    client = TestClient(app)

    idx = client.get("/laboratory")
    assert idx.status_code == 200
    assert "Biologics Bioanalytical Laboratory" in idx.text

    for slug in (
        "research-and-development",
        "biologics",
        "small-molecule",
        "drug-discovery",
        "advanced-analysis",
        "equipment-reagents",
    ):
        resp = client.get(f"/laboratory/{slug}")
        assert resp.status_code == 200, f"Missing lab page: {slug}"
        assert client.get(f"/api/v1/lab/services/{slug}").status_code == 200

    assert len(client.get("/api/v1/lab/categories").json()["data"]) == 6
    assert len(client.get("/api/v1/lab/services?category=biologics").json()["data"]) == 1
    assert client.get("/laboratory/nonexistent").status_code == 404

    engine.dispose()


def test_lab_enquiry_upload_tracking_and_me_endpoint(tmp_path: Path) -> None:
    app, engine, session_factory, upload_dir = _setup(tmp_path)
    client = TestClient(app)
    client.get("/laboratory/enquiry")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""

    # Spoofed upload rejected cleanly with 415
    bad = client.post(
        "/laboratory/enquiry",
        data={
            "_csrf_token": csrf,
            "full_name": "Dr. S. Rao",
            "email": "s.rao@example.org",
            "request_type": "quotation",
            "description": "PK assay for 24 serum samples with protocol.",
        },
        files={"document": ("evil.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert bad.status_code == 415

    # Valid HTML enquiry with PDF upload succeeds & generates CRN-LAB ref
    ok = client.post(
        "/laboratory/enquiry",
        data={
            "_csrf_token": csrf,
            "full_name": "Dr. S. Rao",
            "organization": "Example Pharma",
            "email": "s.rao@example.org",
            "mobile": "+919999999999",
            "request_type": "quotation",
            "sample_type": "Serum",
            "sample_count": "24",
            "description": "PK assay for 24 serum samples with validated method.",
        },
        files={"document": ("protocol.pdf", _MINIMAL_PDF, "application/pdf")},
    )
    assert ok.status_code == 200
    assert "CRN-LAB-" in ok.text
    assert len(list(upload_dir.rglob("*.pdf"))) == 1

    with session_factory() as db:
        enq = db.scalar(select(LabEnquiry).where(LabEnquiry.email == "s.rao@example.org"))
        assert enq is not None
        ref_no = enq.reference_no
        assert len(enq.attachment_ids_json) == 1
        enq.status = "quoted"
        db.add(
            Quotation(
                enquiry_id=enq.id,
                quote_no="QT-2026-0001",
                amount=Decimal("25000.00"),
                currency="INR",
            )
        )
        db.commit()

    # Tracking HTML & JSON match ref + email and display quotation
    trk_html = client.get(f"/laboratory/track?ref={ref_no}&email=s.rao@example.org")
    assert trk_html.status_code == 200
    assert "QT-2026-0001" in trk_html.text
    assert "25000.00" in trk_html.text

    trk_api = client.get(f"/api/v1/lab/enquiries/track?ref={ref_no}&email=s.rao@example.org")
    assert trk_api.status_code == 200
    assert trk_api.json()["data"]["status"] == "quoted"

    # Wrong email cannot track someone else's enquiry
    assert (
        client.get(f"/api/v1/lab/enquiries/track?ref={ref_no}&email=wrong@example.org").status_code
        == 404
    )

    # Authenticated user API submission appears in /api/v1/me/lab-enquiries
    assert client.get("/api/v1/me/lab-enquiries").status_code == 401
    client.post(
        "/api/v1/auth/login",
        headers={"X-CSRF-Token": csrf},
        json={"email": "labuser@example.org", "password": "LabUser-Passphrase-2026!"},
    )
    api_enq = client.post(
        "/api/v1/lab/enquiries",
        headers={"X-CSRF-Token": csrf},
        json={
            "full_name": "Dr. Lab User",
            "email": "labuser@example.org",
            "request_type": "enquiry",
            "description": "Need FTIR characterization for polymer samples.",
        },
    )
    assert api_enq.status_code == 201
    mine = client.get("/api/v1/me/lab-enquiries")
    assert mine.status_code == 200
    assert len(mine.json()["data"]) == 1

    engine.dispose()
