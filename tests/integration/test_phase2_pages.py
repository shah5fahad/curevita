"""Integration tests for Phase 2 pages: Home, About, News, and Testimonials."""

import asyncio
from io import BytesIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import UploadFile
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import create_db_engine, get_db
from app.core.middleware import CSRF_COOKIE_NAME, InMemoryRateLimiter
from app.main import create_app
from app.models.cms import NewsCategory, NewsItem
from app.models.cms import Testimonial as TestimonialModel
from app.scripts.seed import run_seed
from app.services.file_service import FileService

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _setup(tmp_path: Path):
    db_file = tmp_path / "pages.db"
    db_url = f"sqlite:///{db_file}"
    root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    alembic_cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    with session_factory() as db:
        first = run_seed(db)
        assert first["sample_content"]["banners"] == 1
        assert first["sample_content"]["news"] == 3
        assert first["sample_content"]["testimonials"] == 3
        second = run_seed(db)
        assert second["sample_content"]["banners"] == 0
        assert second["sample_content"]["news"] == 0

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="pages-test-secret-" + ("p" * 32),
        site_url="https://curevita.org",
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
    return app, cfg, engine, session_factory


def test_home_about_and_newsletter_pages(tmp_path: Path) -> None:
    app, _cfg, engine, _sf = _setup(tmp_path)
    client = TestClient(app)

    # P01 Home renders banners, verified FHIMA journal link, news, testimonials (newsletter banner removed)
    home = client.get("/")
    assert home.status_code == 200
    assert "Advancing Research, Academic Publishing" in home.text
    assert "https://curevitajournals.com/fhim/home" in home.text
    assert 'rel="noopener noreferrer"' in home.text
    assert "Welcome to the New Curevita Research Platform" in home.text
    assert "Subscribe to Our Newsletter" not in home.text

    # Newsletter form fallback redirects cleanly with confirmation banner
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    sub = client.post(
        "/newsletter/subscribe",
        data={"_csrf_token": csrf, "email": "home-reader@example.org"},
        follow_redirects=True,
    )
    assert sub.status_code == 200
    assert "Thank you for subscribing" in sub.text

    # Home JSON API works
    home_api = client.get("/api/v1/home")
    assert home_api.status_code == 200
    assert len(home_api.json()["data"]["featured_journals"]) == 5

    # P02 About Us renders vision, mission, values, achievements, and councils
    about = client.get("/about")
    assert about.status_code == 200
    assert "Our Vision" in about.text
    assert "Our Mission" in about.text
    assert "Core Values" in about.text
    assert "Executive Board" in about.text
    assert "National Advisory Council" in about.text
    assert "International Advisory Council" in about.text

    # About JSON APIs work
    assert client.get("/api/v1/about/achievements").status_code == 200
    assert "founder" in client.get("/api/v1/about/leadership").json()["data"]

    engine.dispose()


def test_news_filters_detail_attachment_and_testimonials_approval(tmp_path: Path) -> None:
    app, cfg, engine, session_factory = _setup(tmp_path)
    client = TestClient(app)

    with session_factory() as db:
        file_rec = asyncio.run(
            FileService(db, app_settings=cfg).save_upload(
                UploadFile(filename="notice.pdf", file=BytesIO(_MINIMAL_PDF)),
                purpose="news_attachment",
                is_public=True,
            )
        )
        cat = db.scalar(select(NewsCategory).where(NewsCategory.slug == "conference"))
        assert cat is not None
        db.add(
            NewsItem(
                category_id=cat.id,
                slug="biotech-summit-2026",
                title="Biotech Summit Call",
                summary="Submit abstracts for the 2026 summit.",
                body_html="<p>Details</p><script>evil()</script>",
                attachment_file_id=file_rec.id,
                status="published",
            )
        )
        db.add(
            NewsItem(
                slug="secret-draft-news",
                title="Draft Only News",
                status="draft",
            )
        )
        db.add(
            TestimonialModel(
                name="Pending Person",
                category="student",
                quote="Should NOT appear publicly.",
                status="pending",
            )
        )
        db.commit()

    # News list filtering & search
    filtered = client.get("/news?category=conference&q=Biotech")
    assert filtered.status_code == 200
    assert "Biotech Summit Call" in filtered.text
    assert "Draft Only News" not in filtered.text

    # News JSON API pagination/filter
    api_news = client.get("/api/v1/news?category=conference")
    assert api_news.status_code == 200
    assert api_news.json()["meta"]["total"] == 1
    assert client.get("/api/v1/news/categories").status_code == 200
    assert client.get("/api/v1/news/secret-draft-news").status_code == 404

    # News detail sanitizes script & exposes sharing + attachment download
    detail = client.get("/news/biotech-summit-2026")
    assert detail.status_code == 200
    assert "<script>" not in detail.text
    assert "Download Attachment" in detail.text
    assert "linkedin.com/sharing/share-offsite" in detail.text

    att = client.get("/news/biotech-summit-2026/attachment")
    assert att.status_code == 200
    assert att.content == _MINIMAL_PDF
    assert "attachment" in att.headers["content-disposition"]

    # Testimonials shows only approved records & supports category filter
    t_page = client.get("/testimonials?category=author")
    assert t_page.status_code == 200
    assert "Sample Author Profile" in t_page.text
    assert "Pending Person" not in t_page.text

    t_api = client.get("/api/v1/testimonials")
    assert t_api.status_code == 200
    assert all(row["name"] != "Pending Person" for row in t_api.json()["data"])

    engine.dispose()
