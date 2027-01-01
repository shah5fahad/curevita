"""Integration tests for base layouts, reusable macros, static assets, and responsive markers."""

from fastapi.testclient import TestClient

from app.core.templates import DEFAULT_JOURNAL_LINKS, DEFAULT_NAVIGATION, templates
from app.main import create_app


def test_static_assets_served() -> None:
    app = create_app(enable_trusted_hosts=False)
    client = TestClient(app)

    for path in (
        "/static/css/base.css",
        "/static/css/components.css",
        "/static/js/common.js",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Missing static asset: {path}"
        assert len(resp.text) > 100


def test_auth_and_error_pages_render_with_bootstrap_and_sri() -> None:
    app = create_app(enable_trusted_hosts=False)
    client = TestClient(app)

    for path in (
        "/auth/login",
        "/auth/register",
        "/auth/verify-email",
        "/auth/forgot-password",
        "/auth/reset-password",
        "/admin/login",
    ):
        resp = client.get(path)
        assert resp.status_code == 200
        assert 'name="viewport"' in resp.text
        assert "bootstrap@5.3.3/dist/css/bootstrap.min.css" in resp.text
        assert "bootstrap-icons@1.11.3" in resp.text
        assert 'integrity="sha384-' in resp.text
        assert "/static/css/base.css" in resp.text
        assert "/static/js/common.js" in resp.text

    # 404 renders inside public layout with header, nav, and updated footer
    r404 = client.get("/nonexistent-page", headers={"Accept": "text/html"})
    assert r404.status_code == 404
    assert "mobileNavDrawer" in r404.text
    assert "CurevitaHelp" in r404.text
    assert "Testimonials" in r404.text
    assert "Journals &amp; Resources" not in r404.text
    assert "FHIMA" not in r404.text
    assert 'rel="noopener noreferrer"' in r404.text


def test_all_zone_layouts_and_component_macros_render() -> None:
    base_ctx = {
        "app_name": "Curevita Research",
        "journals_site_url": "https://curevitajournals.com",
        "csrf_token": "tok-123",
        "request_id": "req-123",
        "current_year": 2026,
        "current_path": "/dashboard",
        "nav_menus": DEFAULT_NAVIGATION,
        "footer_journals": DEFAULT_JOURNAL_LINKS,
        "current_user": {"full_name": "Dr. Test"},
        "flash_messages": [{"level": "info", "text": "Welcome"}],
        "breadcrumbs": [{"label": "Section", "url": "/section"}, {"label": "Current", "url": ""}],
    }

    for layout in (
        "public/base_public.html",
        "auth/base_auth.html",
        "user/base_user.html",
        "admin/base_admin.html",
    ):
        html = templates.get_template(layout).render(**base_ctx)
        assert "Skip to main content" in html
        assert "/static/css/components.css" in html
        assert "cv-toast-container" in html
        assert "/admin/manuscripts" not in html

    # Render reusable component macros
    macro_src = (
        '{% import "components/_card.html" as c %}'
        '{% import "components/_pagination.html" as p %}'
        '{% import "components/_filters.html" as f %}'
        '{% import "components/_forms.html" as frm %}'
        '{% import "components/_external_link.html" as ext %}'
        '{% import "components/_status_badge.html" as b %}'
        '{{ c.info_card("Title", "Summary", "/item", badge="New") }}'
        '{{ p.render_pagination(2, 6, "/list") }}'
        '{{ f.filter_bar("/list", q="bio", categories=[{"value":"a","label":"A"}]) }}'
        '{{ frm.text_input("email", "Email", required=True) }}'
        '{{ frm.select_field("cat", "Category", [{"value":"1","label":"One"}]) }}'
        '{{ frm.file_input("doc", "Document") }}'
        '{{ ext.external_journal_button("Visit", "https://curevitajournals.com/fhim/home") }}'
        '{{ b.status_badge("under_review") }}'
    )
    rendered = templates.env.from_string(macro_src).render()
    assert "cv-card" in rendered
    assert "pagination" in rendered
    assert "filter-category" in rendered
    assert 'name="email"' in rendered
    assert 'rel="noopener noreferrer"' in rendered
    assert "cv-badge-under_review" in rendered
