"""Integration tests for Phase 7 Technology Business Incubator (P16, P98–P106, ADM20)."""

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
from app.models.incubator import IncubatorProject, Mentor, Milestone, Startup
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "incubator.db"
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
        assert first_seed["incubator_mentors_created"] >= 3
        assert first_seed["incubator_startups_created"] >= 2
        second_seed = run_seed(db)
        assert second_seed["incubator_mentors_created"] == 0
        assert second_seed["incubator_startups_created"] == 0

        user_role = db.scalar(select(Role).where(Role.name == "user"))
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        assert user_role is not None and editor_role is not None
        db.add_all(
            [
                User(
                    email="founder@example.org",
                    full_name="Founder User",
                    password_hash=hash_password("FounderPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[user_role],
                ),
                User(
                    email="other@example.org",
                    full_name="Other User",
                    password_hash=hash_password("OtherPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[user_role],
                ),
                User(
                    email="inceditor@example.org",
                    full_name="Incubator Editor",
                    password_hash=hash_password("EditorPass!123"),
                    is_active=True,
                    email_verified=True,
                    roles=[editor_role],
                ),
            ]
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        secret_key="test-incubator-secret-key-at-least-32-chars!!",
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


def test_public_incubator_pages_and_apis(tmp_path: Path) -> None:
    app, engine, _ = _setup(tmp_path)
    try:
        client = TestClient(app)

        assert client.get("/incubator").status_code == 200
        verts = client.get("/incubator/verticals")
        assert verts.status_code == 200
        assert "Biotech &amp; Therapeutics" in verts.text
        assert "Sustainable Bioeconomy" in verts.text

        assert client.get("/incubator/pre-incubation").status_code == 200
        assert client.get("/incubator/core-incubation").status_code == 200
        assert client.get("/incubator/scale-up").status_code == 200

        mentors = client.get("/incubator/mentorship?vertical=diagnostics_medtech")
        assert mentors.status_code == 200
        assert "Dr. Sample Mentor Two" in mentors.text

        # Public API
        ov = client.get("/api/v1/incubator")
        assert ov.status_code == 200
        assert len(ov.json()["data"]["verticals"]) == 6
        assert len(ov.json()["data"]["stages"]) == 3
        assert ov.json()["data"]["portfolio_count"] >= 2

        pf = client.get("/api/v1/incubator/portfolio?vertical=diagnostics_medtech")
        assert pf.status_code == 200
        assert len(pf.json()["data"]) == 1
        assert pf.json()["data"][0]["name"] == "Placeholder NovaBio Diagnostics"

        # Anonymous redirect on protected pages
        for path in ("/incubator/apply", "/incubator/projects/new", "/dashboard/incubator"):
            redir = client.get(path, follow_redirects=False)
            assert redir.status_code in (302, 303, 307)
            assert "/auth/login" in redir.headers["location"]
    finally:
        engine.dispose()


def test_founder_application_project_admin_tracking_and_milestones(tmp_path: Path) -> None:
    app, engine, sf = _setup(tmp_path)
    try:
        founder = TestClient(app)
        f_csrf = _login(founder, "/api/v1/auth/login", "founder@example.org", "FounderPass!123")
        assert founder.get("/admin/incubator").status_code == 403

        # Apply startup + founder profile via HTML
        app_resp = founder.post(
            "/incubator/apply",
            data={
                "_csrf_token": f_csrf,
                "name": "=BioSense AI",
                "vertical": "digital_health_ai",
                "stage": "pre_incubation",
                "website_url": "https://example.org/biosense",
                "summary": "AI-assisted early biomarker triage.",
                "founder_name": "Dr. Maya Patel",
                "founder_role": "CEO & Founder",
                "founder_email": "maya@biosense.example.org",
            },
        )
        assert app_resp.status_code == 200
        assert "Application submitted!" in app_resp.text

        with sf() as db:
            st = db.scalar(select(Startup).where(Startup.slug == "biosense-ai"))
            assert st is not None
            assert st.status == "applied"
            assert st.is_public is False
            startup_id = st.id

        # Submit innovation project via HTML
        proj_resp = founder.post(
            "/incubator/projects/new",
            data={
                "_csrf_token": f_csrf,
                "startup_id": str(startup_id),
                "title": "Edge Biosensor Firmware",
                "summary": "Low-power sensor inference pipeline.",
                "ip_status": "Prior Art Search",
                "funding_info": "Bootstrapped",
                "commercialization_stage": "Lab Prototype",
            },
        )
        assert proj_resp.status_code == 200
        assert "Edge Biosensor Firmware" in proj_resp.text

        with sf() as db:
            proj = db.scalar(
                select(IncubatorProject).where(IncubatorProject.startup_id == startup_id)
            )
            assert proj is not None
            proj_id = proj.id

        # Other user cannot access founder's project via API
        other = TestClient(app)
        _login(other, "/api/v1/auth/login", "other@example.org", "OtherPass!123")
        assert other.get(f"/api/v1/me/incubator/projects/{proj_id}").status_code == 403

        # Admin manages startup, mentor assignment, project IP/funding, milestone
        ed = TestClient(app)
        e_csrf = _login(ed, "/api/v1/admin/auth/login", "inceditor@example.org", "EditorPass!123")
        assert ed.get("/admin/incubator").status_code == 200

        # Approve & make public -> appears in public portfolio
        upd = ed.post(
            f"/admin/incubator/startups/{startup_id}/update",
            data={
                "_csrf_token": e_csrf,
                "status": "active",
                "stage": "core_incubation",
                "is_public": "on",
            },
            follow_redirects=False,
        )
        assert upd.status_code in (302, 303)
        pub_pf = ed.get("/api/v1/incubator/portfolio?vertical=digital_health_ai")
        assert pub_pf.status_code == 200
        assert any(s["slug"] == "biosense-ai" for s in pub_pf.json()["data"])

        # CSV export sanitizes formula
        csv_resp = ed.get("/admin/incubator/startups/export")
        assert csv_resp.status_code == 200
        assert "'=BioSense AI" in csv_resp.text

        # Create mentor & assign to project
        m_resp = ed.post(
            "/admin/incubator/mentors",
            data={
                "_csrf_token": e_csrf,
                "full_name": "Dr. AI Advisor",
                "expertise": "Healthcare ML",
                "vertical": "digital_health_ai",
                "affiliation": "MedAI Lab",
                "is_active": "on",
            },
            follow_redirects=False,
        )
        assert m_resp.status_code in (302, 303)
        with sf() as db:
            mentor = db.scalar(select(Mentor).where(Mentor.full_name == "Dr. AI Advisor"))
            assert mentor is not None
            mentor_id = mentor.id

        assert ed.post(
            f"/admin/incubator/projects/{proj_id}/mentors",
            data={"_csrf_token": e_csrf, "mentor_id": str(mentor_id)},
            follow_redirects=False,
        ).status_code in (302, 303)

        # Update project tracking & add milestone
        assert ed.post(
            f"/admin/incubator/projects/{proj_id}/update",
            data={
                "_csrf_token": e_csrf,
                "ip_status": "Provisional Patent Filed",
                "funding_info": "Seed Grant INR 20L",
                "commercialization_stage": "Pilot Validation",
                "status": "active",
            },
            follow_redirects=False,
        ).status_code in (302, 303)
        assert ed.post(
            f"/admin/incubator/projects/{proj_id}/milestones",
            data={
                "_csrf_token": e_csrf,
                "title": "Complete Bench Benchmark",
                "due_date": "2027-06-30",
                "notes": "Target >95% precision",
            },
            follow_redirects=False,
        ).status_code in (302, 303)

        with sf() as db:
            ms = db.scalar(select(Milestone).where(Milestone.project_id == proj_id))
            assert ms is not None
            ms_id = ms.id

        # Founder sees tracking info & updates milestone progress to 100% via API
        dash = founder.get("/dashboard/incubator")
        assert dash.status_code == 200
        assert "Provisional Patent Filed" in dash.text
        assert "Dr. AI Advisor" in dash.text
        assert "Complete Bench Benchmark" in dash.text

        patch_ms = founder.patch(
            f"/api/v1/me/incubator/projects/{proj_id}/milestones/{ms_id}",
            headers={"X-CSRF-Token": f_csrf},
            json={"progress_pct": 100, "notes": "Benchmark passed at 96.4%"},
        )
        assert patch_ms.status_code == 200, patch_ms.text
        assert patch_ms.json()["data"]["status"] == "completed"
        assert patch_ms.json()["data"]["progress_pct"] == 100
    finally:
        engine.dispose()
