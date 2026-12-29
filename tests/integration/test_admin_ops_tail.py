"""Integration tests for Phase 6 ADM16 Collaboration, ADM22 export, and ADM25 Reports."""

import io
import zipfile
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
from app.models.collaboration import CollaborationEnquiry
from app.models.identity import Role, User
from app.models.payments import PaymentRecord
from app.models.platform import AuditLog
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_ops_tail.db"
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
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        admin_role = db.scalar(select(Role).where(Role.name == "admin"))
        assert editor_role is not None and admin_role is not None
        db.add_all(
            [
                User(
                    email="editor@example.org",
                    full_name="Ops Editor",
                    password_hash=hash_password("EditorPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[editor_role],
                ),
                User(
                    email="admin@example.org",
                    full_name="Ops Admin",
                    password_hash=hash_password("AdminPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[admin_role],
                ),
            ]
        )
        col = CollaborationEnquiry(
            reference_no="CRN-COL-2027-00001",
            collaboration_type="academic",
            institution_name="=Demo University",
            contact_name="Dean Demo",
            email="dean@example.org",
            tier="Gold",
            proposal_text="Joint research center proposal.",
            status="new",
        )
        pay = PaymentRecord(
            reference_no="CRN-PAY-2027-00001",
            payable_type="application",
            payable_id=1,
            amount=Decimal("2500.00"),
            currency="INR",
            status="paid",
            reference_note="=NEFT12345",
        )
        db.add_all([col, pay])
        db.commit()
        col_id = col.id

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm-ops-secret-key-at-least-32-chars!!",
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
    return app, engine, sf, col_id


def _login(client: TestClient, email: str, password: str) -> str:
    client.get("/admin/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME, "")
    resp = client.post(
        "/api/v1/admin/auth/login",
        headers={"X-CSRF-Token": csrf},
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return client.cookies.get(CSRF_COOKIE_NAME, "")


def test_adm16_adm22_and_adm25_reports_csv_xlsx_pdf(tmp_path: Path) -> None:
    app, engine, sf, col_id = _setup(tmp_path)
    try:
        ed = TestClient(app)
        ed_csrf = _login(ed, "editor@example.org", "EditorPass!123")

        # ADM16 collaboration access & status update
        assert ed.get(f"/admin/collaboration?view={col_id}").status_code == 200
        upd = ed.post(
            f"/admin/collaboration/{col_id}/status",
            data={"_csrf_token": ed_csrf, "status": "approved"},
            follow_redirects=False,
        )
        assert upd.status_code == 303
        col_csv = ed.get("/admin/collaboration/export")
        assert col_csv.status_code == 200
        assert "'=Demo University" in col_csv.text

        # Editor denied ADM25 reports & ADM22 payments
        assert ed.get("/admin/reports").status_code == 403
        assert ed.get("/api/v1/admin/reports").status_code == 403
        assert ed.get("/admin/payments/export").status_code == 403

        # Admin verifies ADM22 export & ADM25 CSV/XLSX/PDF exports
        adm = TestClient(app)
        _login(adm, "admin@example.org", "AdminPass!123")

        pay_csv = adm.get("/admin/payments/export")
        assert pay_csv.status_code == 200
        assert "'=NEFT12345" in pay_csv.text

        html = adm.get("/admin/reports?report=payments")
        assert html.status_code == 200
        assert "CRN-PAY-2027-00001" in html.text

        # CSV export
        r_csv = adm.get("/admin/reports/payments/export?format=csv")
        assert r_csv.status_code == 200
        assert "text/csv" in r_csv.headers["content-type"]
        assert "'=NEFT12345" in r_csv.text

        # XLSX export is a valid ZIP OOXML workbook
        r_xlsx = adm.get("/admin/reports/payments/export?format=xlsx")
        assert r_xlsx.status_code == 200
        assert "spreadsheetml" in r_xlsx.headers["content-type"]
        with zipfile.ZipFile(io.BytesIO(r_xlsx.content)) as zf:
            names = set(zf.namelist())
            assert {"[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml"}.issubset(
                names
            )
            sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            assert "'=NEFT12345" in sheet_xml

        # PDF export produces genuine PDF bytes
        r_pdf = adm.get("/admin/reports/payments/export?format=pdf")
        assert r_pdf.status_code == 200
        assert r_pdf.headers["content-type"] == "application/pdf"
        assert r_pdf.content.startswith(b"%PDF-")

        # Audit logs recorded exports
        with sf() as db:
            export_count = (
                db.query(AuditLog).filter(AuditLog.action == "admin.report.export").count()
            )
            assert export_count == 3
    finally:
        engine.dispose()
