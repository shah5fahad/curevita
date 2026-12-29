"""Integration tests for Phase 7 CurevitaHelp (P11, P77–P83) & Admin management."""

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
from app.models.help import AdvertisementEnquiry, Institution, MembershipPlan, Opportunity
from app.models.identity import Role, User
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "curevita_help.db"
    db_url = f"sqlite:///{db_file}"
    root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    alembic_cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    with sf() as db:
        first_seed = run_seed(db)
        assert first_seed["help_opportunities_created"] >= 3
        assert first_seed["help_institutions_created"] >= 2
        assert first_seed["help_plans_created"] >= 3
        # Idempotency check
        second_seed = run_seed(db)
        assert second_seed["help_opportunities_created"] == 0
        assert second_seed["help_institutions_created"] == 0
        assert second_seed["help_plans_created"] == 0

        user_role = db.scalar(select(Role).where(Role.name == "user"))
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        assert user_role is not None and editor_role is not None
        member = User(
            email="member@example.org",
            full_name="Member User",
            password_hash=hash_password("MemberPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        editor = User(
            email="helpeditor@example.org",
            full_name="Help Editor",
            password_hash=hash_password("EditorPass!123"),
            is_active=True,
            email_verified=True,
            roles=[editor_role],
        )
        db.add_all([member, editor])
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-help-secret-key-at-least-32-chars!!!",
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
    return app, engine, sf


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


def test_public_help_pages_and_filters(tmp_path: Path) -> None:
    app, engine, _ = _setup(tmp_path)
    try:
        client = TestClient(app)

        assert client.get("/curevitahelp").status_code == 200
        careers = client.get("/curevitahelp/careers?q=Bioanalytics&location=Hyderabad")
        assert careers.status_code == 200
        assert "Research Associate" in careers.text

        research = client.get("/curevitahelp/research?location=Bengaluru")
        assert research.status_code == 200
        assert "Translational Pharmacology" in research.text

        internships = client.get("/curevitahelp/internships?q=Clinical")
        assert internships.status_code == 200
        assert "Clinical Data Management" in internships.text

        detail = client.get("/curevitahelp/opportunities/research-associate-bioanalytics")
        assert detail.status_code == 200
        assert "LC-MS/MS" in detail.text

        inst_list = client.get("/curevitahelp/institutions?type=university&state=Telangana")
        assert inst_list.status_code == 200
        assert "Placeholder Institute of Pharmaceutical Sciences" in inst_list.text

        inst_detail = client.get(
            "/curevitahelp/institutions/placeholder-institute-of-pharmaceutical-sciences"
        )
        assert inst_detail.status_code == 200
        assert "Hyderabad" in inst_detail.text

        plans = client.get("/curevitahelp/plans")
        assert plans.status_code == 200
        assert "Campus &amp; Opportunity Spotlight" in plans.text

        # Public JSON API checks
        api_opps = client.get("/api/v1/help/opportunities?type=job")
        assert api_opps.status_code == 200
        assert api_opps.json()["meta"]["total"] >= 1

        api_insts = client.get("/api/v1/help/institutions?state=Karnataka")
        assert api_insts.status_code == 200
        assert api_insts.json()["meta"]["total"] == 1

        api_plans = client.get("/api/v1/help/plans")
        assert api_plans.status_code == 200
        assert len(api_plans.json()["data"]) >= 3
    finally:
        engine.dispose()


def test_institution_submission_ad_enquiries_and_admin_workflow(tmp_path: Path) -> None:
    app, engine, sf = _setup(tmp_path)
    try:
        # Anonymous redirect on institution submission
        anon = TestClient(app)
        redir = anon.get("/curevitahelp/institutions/submit", follow_redirects=False)
        assert redir.status_code in (302, 303, 307)
        assert "/auth/login" in redir.headers["location"]

        # Public ad enquiry via API
        csrf_anon = anon.cookies.get(CSRF_COOKIE_NAME, "")
        api_enq = anon.post(
            "/api/v1/help/advertisement-enquiries",
            headers={"X-CSRF-Token": csrf_anon},
            json={
                "organization": "=FormulaCorp",
                "contact_name": "Alex",
                "email": "alex@formulacorp.org",
                "message": "Interested in banner promo",
            },
        )
        assert api_enq.status_code == 200, api_enq.text
        enq_ref = api_enq.json()["data"]["reference_no"]
        assert enq_ref.startswith("CRN-ADV-")

        # Public ad enquiry via HTML form
        plans_page = anon.get("/curevitahelp/plans")
        assert plans_page.status_code == 200
        html_enq = anon.post(
            "/curevitahelp/plans",
            data={
                "_csrf_token": anon.cookies.get(CSRF_COOKIE_NAME, ""),
                "organization": "BioPromo Labs",
                "contact_name": "Sam",
                "email": "sam@biopromo.org",
                "message": "Need annual showcase details",
            },
        )
        assert html_enq.status_code == 200
        assert "CRN-ADV-" in html_enq.text

        # Logged-in member submits institution -> pending (not public)
        usr = TestClient(app)
        usr_csrf = _login(usr, "/api/v1/auth/login", "member@example.org", "MemberPass!123")
        assert usr.get("/admin/help").status_code == 403

        sub = usr.post(
            "/curevitahelp/institutions/submit",
            data={
                "_csrf_token": usr_csrf,
                "name": "Apex Clinical Research Institute",
                "institution_type": "research_institute",
                "state": "Maharashtra",
                "city": "Mumbai",
                "website_url": "https://example.org/apex",
                "contact_email": "info@apex.example.org",
                "description": "Pending approval test entry.",
            },
        )
        assert sub.status_code == 200
        assert "Apex Clinical Research Institute" in sub.text

        with sf() as db:
            inst = db.scalar(
                select(Institution).where(Institution.slug == "apex-clinical-research-institute")
            )
            assert inst is not None and inst.status == "pending"
            inst_id = inst.id
            enq = db.scalar(
                select(AdvertisementEnquiry).where(AdvertisementEnquiry.reference_no == enq_ref)
            )
            assert enq is not None
            enq_id = enq.id

        # Still hidden publicly while pending
        assert (
            anon.get("/curevitahelp/institutions/apex-clinical-research-institute").status_code
            == 404
        )

        # Editor manages everything in /admin/help
        ed = TestClient(app)
        ed_csrf = _login(ed, "/api/v1/admin/auth/login", "helpeditor@example.org", "EditorPass!123")

        admin_get = ed.get("/admin/help")
        assert admin_get.status_code == 200
        assert "Apex Clinical Research Institute" in admin_get.text
        assert enq_ref in admin_get.text

        # Approve institution -> now visible publicly
        app_resp = ed.post(
            f"/admin/help/institutions/{inst_id}/status",
            data={"_csrf_token": ed_csrf, "status": "approved"},
            follow_redirects=False,
        )
        assert app_resp.status_code in (302, 303)
        assert (
            anon.get("/curevitahelp/institutions/apex-clinical-research-institute").status_code
            == 200
        )

        # Create opportunity with unsafe script tag -> sanitized on save
        opp_resp = ed.post(
            "/admin/help/opportunities",
            data={
                "_csrf_token": ed_csrf,
                "opportunity_type": "job",
                "title": "QA Microbiologist",
                "organization": "Sterile Labs",
                "location": "Ahmedabad",
                "summary": "GMP microbiology QA role.",
                "details_html": "<p>Valid text</p><script>alert(1)</script>",
                "apply_url": "https://example.org/apply-qa",
                "status": "active",
                "is_featured": "on",
            },
            follow_redirects=False,
        )
        assert opp_resp.status_code in (302, 303)
        with sf() as db:
            opp = db.scalar(select(Opportunity).where(Opportunity.slug == "qa-microbiologist"))
            assert opp is not None
            assert "<script>" not in opp.details_html
            assert "Valid text" in opp.details_html
            opp_id = opp.id

        # Delete opportunity
        assert ed.post(
            f"/admin/help/opportunities/{opp_id}/delete",
            data={"_csrf_token": ed_csrf},
            follow_redirects=False,
        ).status_code in (302, 303)

        # Create & delete membership plan
        plan_resp = ed.post(
            "/admin/help/plans",
            data={
                "_csrf_token": ed_csrf,
                "name": "Quarterly Spotlight",
                "price_amount": "9500",
                "currency": "INR",
                "duration_text": "3 Months",
                "benefits": "Benefit One\nBenefit Two",
                "is_active": "on",
            },
            follow_redirects=False,
        )
        assert plan_resp.status_code in (302, 303)
        with sf() as db:
            plan = db.scalar(
                select(MembershipPlan).where(MembershipPlan.slug == "quarterly-spotlight")
            )
            assert plan is not None
            assert plan.benefits_json == ["Benefit One", "Benefit Two"]
            plan_id = plan.id
        assert ed.post(
            f"/admin/help/plans/{plan_id}/delete",
            data={"_csrf_token": ed_csrf},
            follow_redirects=False,
        ).status_code in (302, 303)

        # Update ad enquiry status & export formula-safe CSV
        assert ed.post(
            f"/admin/help/enquiries/{enq_id}/status",
            data={"_csrf_token": ed_csrf, "status": "quoted"},
            follow_redirects=False,
        ).status_code in (302, 303)
        csv_resp = ed.get("/admin/help/enquiries/export")
        assert csv_resp.status_code == 200
        assert "'=FormulaCorp" in csv_resp.text
        assert enq_ref in csv_resp.text
    finally:
        engine.dispose()
