"""Integration tests for Programs (P04, P25–P30), Eligibility Check, and Certificate P31."""

from datetime import date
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
from app.models.education import Certificate, Program, ProgramApplication
from app.scripts.seed import run_seed

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "edu.db"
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
        assert first["programs_created"] == 5
        assert first["certificates_created"] == 1
        second = run_seed(db)
        assert second["programs_created"] == 0
        assert second["certificates_created"] == 0

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="edu-test-secret-" + ("e" * 32),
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


def test_program_listings_details_and_eligibility(tmp_path: Path) -> None:
    app, engine, session_factory, _ud = _setup(tmp_path)
    client = TestClient(app)

    for path in (
        "/programs",
        "/programs/internships",
        "/programs/training",
        "/programs/certifications",
        "/programs/fdp",
        "/programs/assessments",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Failed {path}"

    # Detail page with HTML eligibility checker
    ok_check = client.get(
        "/programs/research-methodology-internship?qualification=pg&discipline=Biotechnology"
    )
    assert ok_check.status_code == 200
    assert "You meet the listed eligibility criteria." in ok_check.text

    not_ok_check = client.get(
        "/programs/research-methodology-internship?qualification=high_school&discipline=History"
    )
    assert not_ok_check.status_code == 200
    assert "You may not meet all standard criteria." in not_ok_check.text

    # JSON API eligibility check
    client.get("/health")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    with session_factory() as db:
        prog = db.scalar(select(Program).where(Program.slug == "research-methodology-internship"))
        assert prog is not None
        prog_id = prog.id

    api_ok = client.post(
        f"/api/v1/programs/{prog_id}/eligibility-check",
        headers={"X-CSRF-Token": csrf},
        json={"qualification": "ug", "discipline": "Pharmacy"},
    )
    assert api_ok.status_code == 200
    assert api_ok.json()["data"]["eligible"] is True

    api_no = client.post(
        f"/api/v1/programs/{prog_id}/eligibility-check",
        headers={"X-CSRF-Token": csrf},
        json={"qualification": "high_school", "discipline": "Arts"},
    )
    assert api_no.status_code == 200
    assert api_no.json()["data"]["eligible"] is False
    assert len(api_no.json()["data"]["reasons"]) >= 1

    engine.dispose()


def test_internship_application_and_certificate_verification(tmp_path: Path) -> None:
    app, engine, session_factory, upload_dir = _setup(tmp_path)
    client = TestClient(app)

    apply_page = client.get("/programs/research-methodology-internship/apply")
    assert apply_page.status_code == 200
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""

    # Submit multipart internship application with CV PDF
    sub = client.post(
        "/programs/research-methodology-internship/apply",
        data={
            "_csrf_token": csrf,
            "full_name": "Priya Nair",
            "email": "priya@example.org",
            "mobile": "+919876543210",
            "organization": "Example University",
            "qualification": "pg",
            "discipline": "Biotechnology",
            "statement": "Looking forward to practical bioanalytics training.",
        },
        files={"cv_file": ("priya_cv.pdf", _MINIMAL_PDF, "application/pdf")},
    )
    assert sub.status_code == 200
    assert "CRN-INT-" in sub.text
    assert "Eligible" in sub.text
    assert len(list(upload_dir.rglob("*.pdf"))) == 1

    with session_factory() as db:
        saved = db.scalar(
            select(ProgramApplication).where(ProgramApplication.email == "priya@example.org")
        )
        assert saved is not None
        assert saved.is_eligible is True
        assert saved.cv_file_id is not None

        db.add(
            Certificate(
                certificate_no="CRN-CERT-2026-999999",
                holder_name="Revoked Holder",
                source_type="program",
                program_title="Test Course",
                issued_on=date(2026, 11, 1),
                status="revoked",
                revoked_reason="Issued in error",
            )
        )
        db.commit()

    # Valid certificate (HTML + API)
    v_ok = client.get("/certificates/verify/CRN-CERT-2026-000001")
    assert v_ok.status_code == 200
    assert "Authentic Certificate" in v_ok.text
    v_api = client.get("/api/v1/certificates/verify/CRN-CERT-2026-000001")
    assert v_api.status_code == 200
    assert v_api.json()["data"]["valid"] is True

    # Revoked certificate clearly flagged
    v_rev = client.get("/certificates/verify/CRN-CERT-2026-999999")
    assert v_rev.status_code == 200
    assert "Certificate Revoked" in v_rev.text
    assert "Issued in error" in v_rev.text

    # Unknown certificate returns 404
    assert client.get("/certificates/verify/NO-SUCH-CERT").status_code == 404
    assert (
        client.get("/api/v1/certificates/verify/NO-SUCH-CERT").json()["error"]["code"]
        == "certificate_not_found"
    )

    engine.dispose()
