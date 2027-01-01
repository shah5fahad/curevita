"""Integration tests for Free Facilities & Digital Health Risk Assessment Suite (/free)."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import create_db_engine, get_db
from app.core.middleware import InMemoryRateLimiter
from app.main import create_app
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "free.db"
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

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="free-test-key-" + ("f" * 32),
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
    return app, engine


def test_free_facilities_page_renders(tmp_path: Path) -> None:
    app, engine = _setup(tmp_path)
    client = TestClient(app)

    for path in ("/free", "/free/"):
        resp = client.get(path)
        assert resp.status_code == 200, f"Failed {path}"
        body = resp.text
        for phrase in (
            "Free Academic &amp; Research Facilities",
            "Free Event Participation",
            "Complimentary News &amp; eNews Updates",
            "Mentorship &amp; Expert Guidance",
            "Open-Access Reading &amp; Seamless Submission",
            "Free Digital Health Risk Assessment Suite",
            "Anthropometric &amp; Metabolic Calculators",
            "Mental Health &amp; Wellbeing Screening",
            "Holistic &amp; Integrative Lifestyle Audit",
            "Unified Curevita Research Health Report",
            "Start Accessing Your Free Facilities Today",
            "does not constitute a medical diagnosis",
            "/static/css/pages/free.css",
            "/static/js/pages/free_health_suite.js",
            "/static/images/free/free-hero-visual.jpg",
            "/static/images/free/free-brochure-cover.jpg",
        ):
            assert phrase in body, f"Missing phrase: {phrase}"

    engine.dispose()
