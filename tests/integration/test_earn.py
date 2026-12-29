"""Integration tests for Phase 7 Earn with Curevita (P13, P91–P97, ADM17)."""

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
from app.models.earn import Affiliate, Commission, PayoutRequest, Referral, ReferralCode
from app.models.identity import Role, User
from app.scripts.seed import run_seed
from app.services.payment_service import PaymentService


def _setup(tmp_path: Path):
    db_file = tmp_path / "earn.db"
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
        admin_role = db.scalar(select(Role).where(Role.name == "admin"))
        assert user_role is not None and editor_role is not None and admin_role is not None

        partner = User(
            email="partner@example.org",
            full_name="Partner User",
            password_hash=hash_password("PartnerPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        buyer = User(
            email="buyer@example.org",
            full_name="Buyer User",
            password_hash=hash_password("BuyerPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        editor = User(
            email="earneditor@example.org",
            full_name="Editor User",
            password_hash=hash_password("EditorPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        ops_admin = User(
            email="earnadmin@example.org",
            full_name="Ops Admin",
            password_hash=hash_password("AdminPass!123"),
            is_active=True,
            email_verified=True,
            roles=[admin_role],
        )
        db.add_all([partner, buyer, editor, ops_admin])
        db.commit()
        ids = {
            "partner_id": partner.id,
            "buyer_id": buyer.id,
            "admin_id": ops_admin.id,
        }

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-earn-secret-key-at-least-32-chars!!!!",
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
    return app, engine, sf, ids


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


def test_public_earn_pages_and_auth_redirects(tmp_path: Path) -> None:
    app, engine, _, _ = _setup(tmp_path)
    try:
        client = TestClient(app)
        assert client.get("/earn").status_code == 200
        for slug in (
            "faculty",
            "research-scholars",
            "student-ambassador",
            "campus-mobilizer",
            "content-creator",
        ):
            assert client.get(f"/earn/{slug}").status_code == 200

        api_progs = client.get("/api/v1/earn/programs")
        assert api_progs.status_code == 200
        assert len(api_progs.json()["data"]) == 5

        for protected in ("/earn/register", "/dashboard/affiliate"):
            redir = client.get(protected, follow_redirects=False)
            assert redir.status_code in (302, 303, 307)
            assert "/auth/login" in redir.headers["location"]
    finally:
        engine.dispose()


def test_earn_end_to_end_referral_commission_payout_and_rbac(tmp_path: Path) -> None:
    app, engine, sf, ids = _setup(tmp_path)
    try:
        partner = TestClient(app)
        p_csrf = _login(partner, "/api/v1/auth/login", "partner@example.org", "PartnerPass!123")
        assert partner.get("/admin/earn").status_code == 403

        # Editor without payments.verify cannot access ADM17
        ed = TestClient(app)
        _login(ed, "/api/v1/admin/auth/login", "earneditor@example.org", "EditorPass!123")
        assert ed.get("/admin/earn").status_code == 403

        # Register as faculty affiliate (formula-like note to test CSV sanitization)
        reg = partner.post(
            "/earn/register",
            data={
                "_csrf_token": p_csrf,
                "program_type": "faculty",
                "notes": "=Outreach plan for 50 faculty",
            },
        )
        assert reg.status_code == 200
        assert "Registration received!" in reg.text

        with sf() as db:
            aff = db.scalar(
                select(Affiliate).where(
                    Affiliate.user_id == ids["partner_id"], Affiliate.program_type == "faculty"
                )
            )
            assert aff is not None and aff.status == "pending"
            aff_id = aff.id

        # Admin approves affiliate -> auto-generates CVR-FAC-... referral code at 15%
        adm = TestClient(app)
        a_csrf = _login(adm, "/api/v1/admin/auth/login", "earnadmin@example.org", "AdminPass!123")
        assert adm.get("/admin/earn").status_code == 200

        appr = adm.post(
            f"/admin/earn/affiliates/{aff_id}/status",
            data={"_csrf_token": a_csrf, "status": "approved", "commission_pct": "15"},
            follow_redirects=False,
        )
        assert appr.status_code in (302, 303)

        with sf() as db:
            rc = db.scalar(select(ReferralCode).where(ReferralCode.affiliate_id == aff_id))
            assert rc is not None and rc.code.startswith("CVR-FAC-")
            assert rc.commission_pct == Decimal("15.00")
            ref_code = rc.code

            # Self-referral payment marked paid -> MUST NOT accrue commission
            admin_user = db.get(User, ids["admin_id"])
            assert admin_user is not None
            pay_svc = PaymentService(db)
            self_pay = pay_svc.create_record(
                user_id=ids["partner_id"],
                payable_type="event_registration",
                payable_id=101,
                amount=Decimal("1000.00"),
                status="paid",
                reference_note="UTR-SELF-001",
                referral_code=ref_code,
                actor=admin_user,
            )
            assert (
                db.scalar(select(Referral).where(Referral.payment_record_id == self_pay.id)) is None
            )

            # Buyer payment created pending, then marked paid -> MUST accrue 15% (INR 300.00)
            buyer_pay = pay_svc.create_record(
                user_id=ids["buyer_id"],
                payable_type="event_registration",
                payable_id=102,
                amount=Decimal("2000.00"),
                status="pending",
                referral_code=ref_code,
                actor=admin_user,
            )
            pay_svc.update_status(
                buyer_pay.id,
                status="paid",
                actor=admin_user,
                reference_note="UTR-BUYER-002",
            )
            # Re-running update_status must not double-accrue
            pay_svc.update_status(
                buyer_pay.id,
                status="paid",
                actor=admin_user,
                reference_note="UTR-BUYER-002",
            )
            comms = list(db.scalars(select(Commission)).all())
            assert len(comms) == 1
            assert comms[0].amount == Decimal("300.00")
            assert comms[0].status == "accrued"

        # Affiliate dashboard & API show code + earnings
        dash = partner.get("/dashboard/affiliate")
        assert dash.status_code == 200
        assert ref_code in dash.text
        assert "300.00" in dash.text

        earnings_api = partner.get("/api/v1/me/affiliate/earnings")
        assert earnings_api.status_code == 200
        assert earnings_api.json()["data"]["totals"]["available"] == 300.0

        # Payout exceeding balance fails
        over_req = partner.post(
            "/api/v1/me/affiliate/payout-requests",
            headers={"X-CSRF-Token": p_csrf},
            json={"affiliate_id": aff_id, "amount": 500.0},
        )
        assert over_req.status_code == 400

        # Valid payout request succeeds
        ok_req = partner.post(
            "/api/v1/me/affiliate/payout-requests",
            headers={"X-CSRF-Token": p_csrf},
            json={"affiliate_id": aff_id, "amount": 250.0},
        )
        assert ok_req.status_code == 200
        payout_id = ok_req.json()["data"]["id"]

        # Marking payout paid without reference note is rejected (redirect with err=)
        bad_settle = adm.post(
            f"/admin/earn/payouts/{payout_id}/status",
            data={"_csrf_token": a_csrf, "status": "paid", "reference_note": ""},
            follow_redirects=False,
        )
        assert bad_settle.status_code in (302, 303)
        assert "err=" in bad_settle.headers["location"]

        # Marking payout paid with reference note settles payout & marks commission paid
        good_settle = adm.post(
            f"/admin/earn/payouts/{payout_id}/status",
            data={
                "_csrf_token": a_csrf,
                "status": "paid",
                "reference_note": "NEFT-PAYOUT-999",
            },
            follow_redirects=False,
        )
        assert good_settle.status_code in (302, 303)
        assert "msg=" in good_settle.headers["location"]

        with sf() as db:
            pr = db.get(PayoutRequest, payout_id)
            assert pr is not None and pr.status == "paid"
            comm = db.scalar(select(Commission))
            assert comm is not None and comm.status == "paid"

        # CSV export is formula-safe
        csv_resp = adm.get("/admin/earn/affiliates/export")
        assert csv_resp.status_code == 200
        assert "'=Outreach plan for 50 faculty" in csv_resp.text
    finally:
        engine.dispose()
