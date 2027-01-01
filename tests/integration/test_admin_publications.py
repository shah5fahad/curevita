"""Integration tests for Phase 6 ADM10 Publications Management."""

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
from app.models.platform import UploadedFile
from app.models.publishing import BookRegistration, PublishingEnquiry
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_pub_adm10.db"
    db_url = f"sqlite:///{db_file}"
    root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    alembic_cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    with sf() as db:
        run_seed(db)
        user_role = db.scalar(select(Role).where(Role.name == "user"))
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        assert user_role is not None and editor_role is not None
        author = User(
            email="author@example.org",
            full_name="Author User",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        editor = User(
            email="editor@example.org",
            full_name="Pub Editor",
            password_hash=hash_password("EditorPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        db.add_all([author, editor])
        db.flush()
        upload_dir = tmp_path / "uploads"
        (upload_dir / "2026" / "12").mkdir(parents=True, exist_ok=True)
        (upload_dir / "2026" / "12" / "adm-prop-1.docx").write_bytes(b"PK\x03\x04demo")
        (upload_dir / "2026" / "12" / "adm-proof-1.png").write_bytes(b"\x89PNG\r\n\x1a\ndemo")
        (upload_dir / "2026" / "12" / "adm-enq-1.pdf").write_bytes(b"%PDF-1.4\ndemo")

        prop_file = UploadedFile(
            uuid="adm-prop-1",
            original_name="biodata_proposal.docx",
            stored_path="2026/12/adm-prop-1.docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            size_bytes=204800,
            sha256="1" * 64,
            purpose="enquiry",
            uploaded_by=author.id,
            is_public=False,
        )
        proof_file = UploadedFile(
            uuid="adm-proof-1",
            original_name="bank_receipt.png",
            stored_path="2026/12/adm-proof-1.png",
            mime_type="image/png",
            size_bytes=40960,
            sha256="2" * 64,
            purpose="receipt",
            uploaded_by=author.id,
            is_public=False,
        )
        enq_file = UploadedFile(
            uuid="adm-enq-1",
            original_name="enquiry_brief.pdf",
            stored_path="2026/12/adm-enq-1.pdf",
            mime_type="application/pdf",
            size_bytes=12288,
            sha256="3" * 64,
            purpose="enquiry",
            uploaded_by=author.id,
            is_public=False,
        )
        db.add_all([prop_file, proof_file, enq_file])
        db.flush()

        enq = PublishingEnquiry(
            reference_no="CRN-PUB-2027-00001",
            contact_email="author@example.org",
            applicant_json={
                "full_name": "=Author",
                "email": "author@example.org",
                "organization": "Example Univ",
                "country": "India",
            },
            services_json={"selected_services": ["editing-proofreading"]},
            research_json={"working_title": "Protein Folding Study", "discipline": "Biochemistry"},
            file_ids_json=[enq_file.id],
            declaration_json={"accepted": True, "offline_fee_acknowledged": True},
            status="new",
        )
        reg = BookRegistration(
            reference_no="CRN-BKR-2027-00001",
            user_id=author.id,
            working_title="Advances in BioData",
            subtitle="Second Edition",
            genre_subject="Bioinformatics",
            format="hardcover",
            estimated_pages=340,
            language="English",
            synopsis="Comprehensive textbook on modern biodata pipelines.",
            authors_json=[
                {
                    "name": "Author User",
                    "organization": "Example Univ",
                    "orcid": "0000-0001-2222-3333",
                    "email": "author@example.org",
                    "whatsapp": "+919999900011",
                    "mailing_address": "1 Campus Way, Pune",
                    "short_profile": "Researcher in bioinformatics.",
                    "is_corresponding": True,
                }
            ],
            proposal_file_id=prop_file.id,
            payment_proof_file_id=proof_file.id,
            attachment_ids_json=[prop_file.id, proof_file.id],
            contact_email="author@example.org",
            status="submitted",
        )
        db.add_all([enq, reg])
        db.commit()
        ids = {"enq": enq.id, "reg": reg.id, "prop_file": prop_file.id, "proof_file": proof_file.id, "enq_file": enq_file.id}

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm10-secret-key-at-least-32-chars!!",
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
        with sf() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return app, engine, ids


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


def test_adm10_packages_enquiries_book_regs_and_export(tmp_path: Path) -> None:
    app, engine, ids = _setup(tmp_path)
    try:
        usr = TestClient(app)
        _login(usr, "/api/v1/auth/login", "author@example.org", "StrongPass!123")
        assert usr.get("/admin/publications").status_code == 403
        assert usr.get("/api/v1/admin/publications/packages").status_code == 403

        ed = TestClient(app)
        csrf = _login(ed, "/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123")

        pkg = ed.post(
            "/api/v1/admin/publications/packages",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Premium Book Suite",
                "price_amount": 18000,
                "currency": "INR",
                "features": ["ISBN Registration", "Cover Design"],
                "is_featured": True,
            },
        )
        assert pkg.status_code == 200
        pid = pkg.json()["data"]["id"]

        assert (
            ed.patch(
                f"/api/v1/admin/publications/enquiries/{ids['enq']}/status",
                headers={"X-CSRF-Token": csrf},
                json={"status": "quoted"},
            ).status_code
            == 200
        )
        assert (
            ed.patch(
                f"/api/v1/admin/publications/book-registrations/{ids['reg']}/status",
                headers={"X-CSRF-Token": csrf},
                json={"status": "approved"},
            ).status_code
            == 200
        )

        csv_resp = ed.get("/admin/publications/enquiries/export")
        assert csv_resp.status_code == 200
        assert "'=Author" in csv_resp.text

        html = ed.get("/admin/publications")
        assert html.status_code == 200
        assert "Services Package" in html.text
        assert "Book Registrations" in html.text
        assert "Publishing Enquiries" in html.text
        assert "Publishing Packages" in html.text
        assert "Premium Book Suite" in html.text
        assert "Advances in BioData" in html.text
        assert "Second Edition" in html.text
        assert "Corresponding Author" in html.text
        assert "0000-0001-2222-3333" in html.text
        assert "biodata_proposal.docx" in html.text
        assert "bank_receipt.png" in html.text
        assert "Protein Folding Study" in html.text
        assert "enquiry_brief.pdf" in html.text
        assert f"/admin/publications/files/{ids['prop_file']}/download" in html.text

        dl = ed.get(f"/admin/publications/files/{ids['prop_file']}/download")
        assert dl.status_code == 200
        assert dl.headers["x-content-type-options"] == "nosniff"
        assert usr.get(f"/admin/publications/files/{ids['prop_file']}/download").status_code == 403

        tab_pkg = ed.get(f"/admin/publications?edit_package={pid}")
        assert tab_pkg.status_code == 200
        assert 'id="tab-packages-btn"' in tab_pkg.text

        assert (
            ed.delete(
                f"/api/v1/admin/publications/packages/{pid}", headers={"X-CSRF-Token": csrf}
            ).status_code
            == 200
        )
    finally:
        engine.dispose()
