"""Integration tests for CMS foundation: models, DB nav, SEO, sitemap, robots, contact, API."""

from pathlib import Path
from xml.etree import ElementTree as ET

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import create_db_engine, get_db
from app.core.middleware import CSRF_COOKIE_NAME, InMemoryRateLimiter
from app.core.sanitize import sanitize_html
from app.main import create_app
from app.models.cms import ContactMessage, Menu, MenuItem, NewsItem, Page
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "cms.db"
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
        assert first["menus_created"] == 3
        assert first["menu_items_created"] > 10
        assert first["news_categories_created"] == 7
        assert first["seo_meta_created"] == 3
        # Idempotent second run
        second = run_seed(db)
        assert second["menus_created"] == 0
        assert second["menu_items_created"] == 0

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="cms-test-secret-" + ("c" * 32),
        site_url="https://curevita.org",
        database_url=db_url,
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


def _csrf_headers(client: TestClient) -> dict[str, str]:
    client.get("/health")
    return {"X-CSRF-Token": client.cookies.get(CSRF_COOKIE_NAME) or ""}


def test_db_navigation_seo_sitemap_and_robots(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    client = TestClient(app)

    # Add a dynamic DB menu item, a published CMS page (with unsafe script), and news item
    with session_factory() as db:
        primary = db.scalar(select(Menu).where(Menu.code == "primary"))
        assert primary is not None
        db.add(
            MenuItem(
                menu_id=primary.id,
                label="Custom DB Link",
                url="/custom-db-link",
                sort_order=99,
                is_active=True,
            )
        )
        db.add(
            Page(
                slug="mission-page",
                title="Our Mission",
                summary="Mission summary",
                body_html='<p>Hello</p><script>alert(1)</script><a href="https://example.com">Link</a>',
                status="published",
            )
        )
        db.add(
            NewsItem(
                slug="launch-update",
                title="Platform Launch",
                summary="Exciting news",
                status="published",
            )
        )
        db.commit()

    # /api/v1/navigation reflects DB menu item dynamically
    nav_resp = client.get("/api/v1/navigation")
    assert nav_resp.status_code == 200
    labels = [item["label"] for item in nav_resp.json()["data"]["primary"]]
    assert "Custom DB Link" in labels

    # /contact renders DB nav + SEO Open Graph tags + canonical URL
    contact_html = client.get("/contact").text
    assert "Custom DB Link" in contact_html
    assert "Contact Us | Curevita Research" in contact_html
    assert 'property="og:title"' in contact_html
    assert '<link rel="canonical" href="https://curevita.org/contact">' in contact_html

    # /api/v1/pages/{slug} sanitizes unsafe scripts
    page_resp = client.get("/api/v1/pages/mission-page")
    assert page_resp.status_code == 200
    body_html = page_resp.json()["data"]["body_html"]
    assert "<script>" not in body_html
    assert "<p>Hello</p>" in body_html
    assert "noopener noreferrer" in body_html

    # Direct sanitizer unit check
    assert "<script>" not in sanitize_html("<script>bad()</script><b>ok</b>")

    # /sitemap.xml valid XML with static, page, news, and journal ref URLs
    sm_resp = client.get("/sitemap.xml")
    assert sm_resp.status_code == 200
    root = ET.fromstring(sm_resp.text)  # noqa: S314 (self-generated XML in test)
    locs = {el.text for el in root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")}
    assert "https://curevita.org/" in locs
    assert "https://curevita.org/contact" in locs
    assert "https://curevita.org/mission-page" in locs
    assert "https://curevita.org/news/launch-update" in locs
    assert "https://curevita.org/journals/FHIMA" in locs

    # /robots.txt disallows private zones & advertises sitemap
    rb = client.get("/robots.txt")
    assert rb.status_code == 200
    assert "Disallow: /admin/" in rb.text
    assert "Disallow: /dashboard/" in rb.text
    assert "Sitemap: https://curevita.org/sitemap.xml" in rb.text

    engine.dispose()


def test_contact_form_api_journals_and_newsletter(tmp_path: Path) -> None:
    app, engine, session_factory = _setup(tmp_path)
    client = TestClient(app)
    headers = _csrf_headers(client)
    csrf_token = headers["X-CSRF-Token"]

    # Verified FHIMA journal reference link API
    jrn = client.get("/api/v1/journals/FHIMA")
    assert jrn.status_code == 200
    assert jrn.json()["data"]["links"]["home"] == "https://curevitajournals.com/fhim/home"
    assert len(client.get("/api/v1/journals").json()["data"]) == 5

    # Public settings API exposes journals_site_url
    settings_resp = client.get("/api/v1/site/settings")
    assert settings_resp.status_code == 200
    assert settings_resp.json()["data"]["journals_site_url"] == "https://curevitajournals.com"

    # Contact JSON API persists message
    c_api = client.post(
        "/api/v1/contact",
        headers=headers,
        json={
            "full_name": "A. Sharma",
            "email": "a.sharma@example.org",
            "phone": "+911234567890",
            "subject": "Lab query",
            "message": "Interested in bioanalytical services.",
        },
    )
    assert c_api.status_code == 201
    assert c_api.json()["data"]["status"] == "new"

    # Contact HTML form persists message & drops honeypot spam silently
    c_html = client.post(
        "/contact",
        data={
            "_csrf_token": csrf_token,
            "full_name": "Dr. B. Patel",
            "email": "b.patel@example.org",
            "subject": "Collaboration",
            "message": "Would like to discuss MoU.",
        },
    )
    assert c_html.status_code == 200
    assert "Thank you for contacting" in c_html.text

    # Honeypot-filled submission must NOT persist
    client.post(
        "/api/v1/contact",
        headers=headers,
        json={
            "full_name": "Spam Bot",
            "email": "bot@example.org",
            "subject": "Buy links",
            "message": "Spam content here.",
            "website": "https://spam.example",
        },
    )

    with session_factory() as db:
        rows = db.scalars(select(ContactMessage)).all()
        emails = {r.email for r in rows}
        assert emails == {"a.sharma@example.org", "b.patel@example.org"}

    # Newsletter subscribe is idempotent
    n1 = client.post(
        "/api/v1/newsletter/subscribe",
        headers=headers,
        json={"email": "reader@example.org"},
    )
    n2 = client.post(
        "/api/v1/newsletter/subscribe",
        headers=headers,
        json={"email": "reader@example.org"},
    )
    assert n1.status_code == 201 and n1.json()["data"]["created"] is True
    assert n2.status_code == 201 and n2.json()["data"]["created"] is False

    engine.dispose()
