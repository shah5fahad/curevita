"""Integration tests for Phase 6 ADM02 Admin Overview Dashboard (stats, charts, RBAC)."""

from datetime import UTC, datetime, timedelta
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
from app.models.applications import Application
from app.models.awards import Award, Nomination
from app.models.cms import ContactMessage
from app.models.cms import Testimonial as TestimonialModel
from app.models.collaboration import CollaborationEnquiry
from app.models.identity import Role, User
from app.models.laboratory import LabEnquiry
from app.models.payments import PaymentRecord
from app.models.platform import AuditLog
from app.models.publishing import PublishingEnquiry
from app.models.support import SupportTicket
from app.scripts.seed import run_seed
from app.services.application_service import ApplicationService


def _setup(tmp_path: Path):
    db_file = tmp_path / "admin_dashboard_adm02.db"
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
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        admin_role = db.scalar(select(Role).where(Role.name == "admin"))
        assert user_role is not None and editor_role is not None and admin_role is not None

        now = datetime.now(UTC)
        old_dt = now - timedelta(days=65)

        regular_user = User(
            email="researcher@example.org",
            full_name="Dr. Asha Mehta",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        old_user = User(
            email="senior@example.org",
            full_name="Dr. Vikram Nair",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=False,
            created_at=old_dt,
            roles=[user_role],
        )
        editor_user = User(
            email="editor@example.org",
            full_name="Editor Curevita",
            password_hash=hash_password("EditorPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        admin_user = User(
            email="opsadmin@example.org",
            full_name="Ops Admin",
            password_hash=hash_password("AdminPass!123"),
            is_active=True,
            email_verified=True,
            roles=[admin_role],
        )
        db.add_all([regular_user, old_user, editor_user, admin_user])
        db.flush()

        app_svc = ApplicationService(db)
        a1 = app_svc.create_application(
            form_key="internship",
            user_id=regular_user.id,
            answers={"full_name": "Dr. Asha Mehta"},
            status="submitted",
            commit=False,
        )
        a2 = app_svc.create_application(
            form_key="internship",
            user_id=old_user.id,
            answers={"full_name": "Dr. Vikram Nair"},
            status="approved",
            commit=False,
        )
        a2.created_at = old_dt
        a_deleted = app_svc.create_application(
            form_key="internship",
            user_id=regular_user.id,
            answers={"full_name": "Deleted App"},
            status="submitted",
            commit=False,
        )
        a_deleted.soft_delete()
        db.flush()

        # Manual payment records (no gateway)
        db.add_all(
            [
                PaymentRecord(
                    reference_no="CRN-PAY-ADM02-001",
                    user_id=regular_user.id,
                    payable_type="application",
                    payable_id=a1.id,
                    amount=Decimal("1500.00"),
                    currency="INR",
                    status="pending",
                ),
                PaymentRecord(
                    reference_no="CRN-PAY-ADM02-002",
                    user_id=old_user.id,
                    payable_type="application",
                    payable_id=a2.id,
                    amount=Decimal("2500.00"),
                    currency="INR",
                    status="paid",
                    reference_note="NEFT #123456",
                ),
                PaymentRecord(
                    reference_no="CRN-PAY-ADM02-003",
                    user_id=regular_user.id,
                    payable_type="application",
                    payable_id=a1.id,
                    amount=Decimal("500.00"),
                    currency="INR",
                    status="waived",
                    reference_note="Fee waiver approved",
                ),
            ]
        )

        # Support tickets
        db.add_all(
            [
                SupportTicket(
                    reference_no="CRN-TKT-ADM02-01",
                    user_id=regular_user.id,
                    subject="Application query",
                    category="application",
                    priority="normal",
                    status="open",
                ),
                SupportTicket(
                    reference_no="CRN-TKT-ADM02-02",
                    user_id=regular_user.id,
                    subject="Payment verification",
                    category="payment",
                    priority="high",
                    status="in_progress",
                ),
                SupportTicket(
                    reference_no="CRN-TKT-ADM02-03",
                    user_id=old_user.id,
                    subject="Closed question",
                    category="general",
                    priority="low",
                    status="closed",
                ),
            ]
        )

        # Award nomination awaiting review
        award = db.scalar(select(Award).limit(1))
        if award is not None:
            db.add(
                Nomination(
                    reference_no="CRN-NOM-ADM02-01",
                    award_id=award.id,
                    user_id=regular_user.id,
                    nominee_type="individual",
                    nominee_name="Dr. Asha Mehta",
                    nominee_email="researcher@example.org",
                    status="under_review",
                )
            )
            expected_nominations_pending = 1
        else:
            expected_nominations_pending = 0

        # Enquiries & CMS pending items
        db.add(
            ContactMessage(
                full_name="Contact One",
                email="contact1@example.org",
                subject="Partnership inquiry",
                message="Please share collaboration details.",
                status="new",
            )
        )
        db.add(
            ContactMessage(
                full_name="Contact Two",
                email="contact2@example.org",
                subject="Resolved inquiry",
                message="Thanks for your help.",
                status="resolved",
            )
        )
        db.add(
            TestimonialModel(
                name="Dr. Pending Review",
                designation="Professor",
                organization="Test University",
                category="academic_publishing",
                quote="Great research publishing support throughout our project.",
                status="pending",
            )
        )
        db.add(
            LabEnquiry(
                reference_no="CRN-LAB-ADM02-01",
                full_name="Lab Client",
                email="lab@example.org",
                request_type="quotation",
                status="new",
            )
        )
        db.add(
            PublishingEnquiry(
                reference_no="CRN-PUB-ADM02-01",
                contact_email="pub@example.org",
                status="new",
            )
        )
        db.add(
            CollaborationEnquiry(
                reference_no="CRN-COL-ADM02-01",
                collaboration_type="academic",
                institution_name="Demo Institute",
                contact_name="Dean Demo",
                email="dean@example.org",
                status="in_progress",
            )
        )

        # Audit log entry for Recent Activity feed
        db.add(
            AuditLog(
                actor_id=admin_user.id,
                actor_role="admin",
                action="payment.verify",
                entity_type="payment_record",
                entity_id=2,
                change_summary_json={"status": "paid"},
            )
        )

        db.commit()

        # Verify soft-deleted applications stay excluded
        assert db.query(Application).filter(Application.deleted_at.is_(None)).count() == 2

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-adm02-secret-key-at-least-32-chars!!",
        session_cookie_secure=False,
        upload_dir=str(tmp_path / "uploads"),
        log_dir=str(tmp_path / "logs"),
    )
    app = create_app(
        cfg, rate_limiter=InMemoryRateLimiter(default_limit=500), enable_trusted_hosts=False
    )

    def override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return app, engine, expected_nominations_pending


def _login(client: TestClient, path: str, email: str, password: str) -> None:
    client.get("/auth/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME, "")
    resp = client.post(
        path,
        headers={"X-CSRF-Token": csrf},
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text


def test_admin_dashboard_rbac_and_redirects(tmp_path: Path) -> None:
    app, engine, _ = _setup(tmp_path)
    try:
        anon = TestClient(app)
        redir = anon.get("/admin", follow_redirects=False)
        assert redir.status_code == 303
        assert "/admin/login" in redir.headers["location"]

        unauth_api = anon.get("/api/v1/admin/dashboard/stats")
        assert unauth_api.status_code == 401

        # Regular user denied on both HTML and JSON API
        user_client = TestClient(app)
        _login(user_client, "/api/v1/auth/login", "researcher@example.org", "StrongPass!123")
        assert user_client.get("/admin").status_code == 403
        assert user_client.get("/api/v1/admin/dashboard/stats").status_code == 403

        # Editor role allowed
        editor_client = TestClient(app)
        _login(editor_client, "/api/v1/admin/auth/login", "editor@example.org", "EditorPass!123")
        assert editor_client.get("/admin").status_code == 200
        assert editor_client.get("/api/v1/admin/dashboard/stats").status_code == 200
    finally:
        engine.dispose()


def test_admin_dashboard_stats_charts_and_template(tmp_path: Path) -> None:
    app, engine, expected_noms_pending = _setup(tmp_path)
    try:
        admin = TestClient(app)
        _login(admin, "/api/v1/admin/auth/login", "opsadmin@example.org", "AdminPass!123")

        # Validate month query parameter bounds
        assert admin.get("/api/v1/admin/dashboard/stats?months=2").status_code == 422
        assert admin.get("/api/v1/admin/dashboard/stats?months=24").status_code == 422

        # 6-month default overview
        resp = admin.get("/api/v1/admin/dashboard/stats")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["period"]["months"] == 6

        stats = data["stats"]
        assert stats["users_total"] >= 4
        assert stats["users_new_30d"] >= 3  # excludes old_user (65d ago)
        assert stats["applications_total"] == 2  # excludes soft-deleted app
        assert stats["applications_pending"] == 1
        assert stats["applications_approved"] == 1

        # Manual payment breakdown
        assert stats["payments_pending"] == 1
        assert stats["payments_paid"] == 1
        assert stats["payments_waived"] == 1
        assert stats["payments_pending_amount"] == 1500.0
        assert stats["payments_paid_amount"] == 2500.0
        assert stats["payments_waived_amount"] == 500.0
        assert stats["payments_currency"] == "INR"

        # Support tickets
        assert stats["tickets_open"] == 1
        assert stats["tickets_in_progress"] == 1
        assert stats["tickets_unresolved"] == 2
        assert stats["tickets_total"] == 3

        # Enquiries & comms
        assert stats["lab_enquiries"] == 1
        assert stats["publishing_enquiries"] == 1
        assert stats["collaboration_enquiries"] == 1
        assert stats["contact_new"] == 1
        assert stats["contact_total"] == 2
        assert stats["testimonials_pending"] == 1

        # Charts structure & monthly trend accuracy
        charts = data["charts"]
        assert len(charts["applications_monthly"]) == 6
        assert len(charts["users_monthly"]) == 6
        assert sum(pt["count"] for pt in charts["applications_monthly"]) == 2
        assert {item["key"] for item in charts["payment_status"]} == {"pending", "paid", "waived"}
        assert len(charts["enquiries_by_module"]) == 6

        # 12-month window supported
        resp_12 = admin.get("/api/v1/admin/dashboard/stats?months=12")
        assert resp_12.status_code == 200
        assert len(resp_12.json()["data"]["charts"]["applications_monthly"]) == 12

        # Needs attention queue
        attention = {item["key"]: item for item in data["needs_attention"]}
        assert attention["payments_pending"]["count"] == 1
        assert attention["nominations_pending"]["count"] == expected_noms_pending
        assert attention["contact_unresolved"]["count"] == 1
        assert attention["tickets_open"]["count"] == 2
        assert attention["testimonials_pending"]["count"] == 1
        assert attention["enquiries_new"]["count"] == 2  # lab (new) + publishing (new)

        # Recent activity feed includes actor display name
        activity = data["recent_activity"]
        assert len(activity) >= 1
        assert activity[0]["action"] == "payment.verify"
        assert activity[0]["actor_name"] == "Ops Admin"

        # HTML dashboard renders cleanly with CSP-safe assets & embedded JSON
        page = admin.get("/admin?months=99")  # normalizes safely to 6M
        assert page.status_code == 200
        html = page.text
        assert 'id="admin-dashboard-data"' in html
        assert "/static/css/pages/admin_dashboard.css" in html
        assert "/static/js/pages/admin_dashboard.js" in html
        assert "Needs Attention Queue" in html
        assert "Manual Payment Status" in html
        assert "Recent Activity" in html
        assert 'data-dashboard-months="6"' in html
        assert "/admin/manuscripts" not in html
        assert 'rel="noopener noreferrer"' in html

        # New static assets served properly
        assert admin.get("/static/css/pages/admin_dashboard.css").status_code == 200
        assert admin.get("/static/js/pages/admin_dashboard.js").status_code == 200
    finally:
        engine.dispose()
