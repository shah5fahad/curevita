"""Integration tests for Phase 4 Shared Building Blocks: Application Framework & Payments."""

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
from app.models.applications import Application, ApplicationStatusHistory
from app.models.collaboration import CollaborationEnquiry
from app.models.education import Program, ProgramApplication
from app.models.identity import Role, User
from app.models.payments import PaymentRecord
from app.models.platform import AuditLog
from app.models.publishing import PublishingEnquiry
from app.scripts.seed import run_seed

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "phase4_shared.db"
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
        admin_role = db.scalar(select(Role).where(Role.name == "admin"))
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        user_role = db.scalar(select(Role).where(Role.name == "user"))
        assert admin_role and editor_role and user_role
        db.add_all(
            [
                User(
                    email="opsadmin@curevita.test",
                    full_name="Ops Admin",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[admin_role],
                ),
                User(
                    email="editor@curevita.test",
                    full_name="Editor",
                    password_hash=hash_password("StrongPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[editor_role],
                ),
                User(
                    email="member@example.org",
                    full_name="Regular Member",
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
        secret_key="p4-shared-test-key-" + ("s" * 32),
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


def _login(client: TestClient, email: str, password: str, *, staff: bool = False) -> str:
    path = "/admin/login" if staff else "/auth/login"
    client.get(path)
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    resp = client.post(
        path,
        data={"_csrf_token": csrf, "email": email, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)
    return client.cookies.get(CSRF_COOKIE_NAME) or csrf


def test_application_framework_module_integration_and_manual_payments(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    anon = TestClient(app)

    # Seeded configurable forms are available via API.
    forms_resp = anon.get("/api/v1/forms")
    assert forms_resp.status_code == 200
    keys = {f["form_key"] for f in forms_resp.json()["data"]}
    assert {"internship", "collaboration", "publishing_enquiry", "book_registration"} <= keys

    # book_registration requires login via /api/v1/applications.
    anon.get("/")
    csrf = anon.cookies.get(CSRF_COOKIE_NAME) or ""
    unauth = anon.post(
        "/api/v1/applications",
        json={"form_key": "book_registration", "answers": {}},
        headers={"X-CSRF-Token": csrf},
    )
    assert unauth.status_code == 401

    # Submitting a Collaboration enquiry links to unified Application + doc + history.
    anon.get("/collaboration/enquiry")
    csrf = anon.cookies.get(CSRF_COOKIE_NAME) or ""
    assert (
        anon.post(
            "/collaboration/enquiry",
            data={
                "_csrf_token": csrf,
                "collaboration_type": "academic",
                "institution_name": "Test University",
                "contact_name": "Dr. Bose",
                "email": "bose@test.edu",
                "proposal_text": "Joint research collaboration proposal.",
            },
            files={"document": ("loi.pdf", _MINIMAL_PDF, "application/pdf")},
        ).status_code
        == 200
    )

    # Submitting a Publishing enquiry links to unified Application.
    assert (
        anon.post(
            "/publishing/enquiry",
            data={
                "_csrf_token": csrf,
                "full_name": "Dr. Sen",
                "email": "sen@test.edu",
                "working_title": "AI in Drug Discovery",
                "declaration_accepted": "true",
            },
        ).status_code
        == 200
    )

    # Submitting a paid Program application links to Application & auto-creates pending Payment.
    with session_factory() as db:
        prog = db.scalar(select(Program).where(Program.status == "open").limit(1))
        assert prog is not None
        prog_slug = prog.slug
        prog_fee = prog.fee_amount or 0

    member = TestClient(app)
    m_csrf = _login(member, "member@example.org", "StrongPass!123", staff=False)
    apply_resp = member.post(
        f"/programs/{prog_slug}/apply",
        data={
            "_csrf_token": m_csrf,
            "full_name": "Regular Member",
            "email": "member@example.org",
            "qualification": "pg",
            "discipline": "Biotechnology",
            "statement": "Excited to join.",
        },
        files={"cv_file": ("cv.pdf", _MINIMAL_PDF, "application/pdf")},
    )
    assert apply_resp.status_code == 200, apply_resp.text[:600]

    with session_factory() as db:
        col = db.scalar(
            select(CollaborationEnquiry).where(CollaborationEnquiry.email == "bose@test.edu")
        )
        pub = db.scalar(
            select(PublishingEnquiry).where(PublishingEnquiry.contact_email == "sen@test.edu")
        )
        pa = db.scalar(
            select(ProgramApplication).where(ProgramApplication.email == "member@example.org")
        )
        assert col is not None and col.application_id is not None
        assert pub is not None and pub.application_id is not None
        assert pa is not None and pa.application_id is not None
        app_id = pa.application_id
        if prog_fee > 0:
            pay = db.scalar(
                select(PaymentRecord).where(
                    PaymentRecord.payable_type == "application",
                    PaymentRecord.payable_id == app_id,
                )
            )
            assert pay is not None and pay.status == "pending"
            pay_id = pay.id
        else:
            pay_id = None

    # Member sees their unified application & payment via /api/v1/me/*.
    my_apps = member.get("/api/v1/me/applications")
    assert my_apps.status_code == 200
    assert len(my_apps.json()["data"]) == 1

    # Editor cannot access /admin/payments (no payments.verify permission).
    editor = TestClient(app)
    _login(editor, "editor@curevita.test", "StrongPass!123", staff=True)
    assert editor.get("/admin/payments").status_code == 403

    # Admin transitions application status (appends history) and manages manual payments.
    admin = TestClient(app)
    a_csrf = _login(admin, "opsadmin@curevita.test", "StrongPass!123", staff=True)

    assert admin.get("/admin/payments").status_code == 200
    st_ok = admin.patch(
        f"/api/v1/admin/applications/{app_id}/status",
        json={"status": "under_review", "note": "Initial screening started."},
        headers={"X-CSRF-Token": a_csrf},
    )
    assert st_ok.status_code == 200

    # Invalid transition (under_review -> completed directly) is rejected.
    st_bad = admin.patch(
        f"/api/v1/admin/applications/{app_id}/status",
        json={"status": "completed", "note": "skip"},
        headers={"X-CSRF-Token": a_csrf},
    )
    assert st_bad.status_code == 400

    # Verify history recorded both submitted and under_review.
    with session_factory() as db:
        hist = list(
            db.scalars(
                select(ApplicationStatusHistory).where(
                    ApplicationStatusHistory.application_id == app_id
                )
            ).all()
        )
        assert [h.to_status for h in hist] == ["submitted", "under_review"]

    # Create/mark manual payment: paid without reference_note must fail (400).
    if pay_id is None:
        created = admin.post(
            "/api/v1/admin/payments",
            json={
                "payable_type": "application",
                "payable_id": app_id,
                "amount": "1500.00",
                "currency": "INR",
            },
            headers={"X-CSRF-Token": a_csrf},
        )
        assert created.status_code == 201
        pay_id = created.json()["data"]["id"]

    no_note = admin.patch(
        f"/api/v1/admin/payments/{pay_id}",
        json={"status": "paid", "reference_note": ""},
        headers={"X-CSRF-Token": a_csrf},
    )
    assert no_note.status_code == 400

    marked_paid = admin.patch(
        f"/api/v1/admin/payments/{pay_id}",
        json={
            "status": "paid",
            "payment_method_note": "UPI",
            "reference_note": "UTR435900112233",
        },
        headers={"X-CSRF-Token": a_csrf},
    )
    assert marked_paid.status_code == 200
    assert marked_paid.json()["data"]["status"] == "paid"

    # Audit logs recorded both status & payment transitions.
    with session_factory() as db:
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert "application.status_change" in actions
        assert "payment.status_update" in actions

        # Confirm programs FTS5 trigger survived batch_alter_table('programs').
        db.add(
            Program(
                program_type="training",
                slug="fts-trigger-check-program",
                title="CryoEM Trigger Validation Program",
                summary="Verifies FTS5 trigger after migration.",
                status="open",
            )
        )
        db.commit()

    assert anon.get("/api/v1/search?q=CryoEM+Trigger&type=program").json()["meta"]["total"] == 1
    assert db is not None
    assert session_factory is not None
    with session_factory() as db:
        assert db.get(Application, app_id) is not None

    engine.dispose()
