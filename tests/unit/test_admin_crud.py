"""Unit tests for the reusable Admin CRUD helpers and Jinja2 macros."""

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.database import create_db_engine
from app.core.exceptions import BadRequestError
from app.core.templates import templates
from app.models.base import Base
from app.models.cms import Page
from app.models.identity import Role, User
from app.models.platform import AuditLog
from app.services.admin_crud import (
    apply_search,
    apply_sort,
    build_csv_response,
    change_status_with_audit,
    csv_safe_cell,
    flash_redirect,
    paginate_query,
    parse_list_params,
    safe_admin_redirect,
)


def test_parse_list_params_and_redirect_helpers() -> None:
    params = parse_list_params(
        {
            "q": "  bio  ",
            "status": "published",
            "category": "invalid_val",
            "sort": "drop_table",
            "page": "abc",
            "per_page": "999",
        },
        filter_keys=("status", "category"),
        allowed_filters={"status": ("draft", "published"), "category": ("news", "notice")},
        allowed_sorts=("newest", "title"),
        default_sort="newest",
        default_per_page=20,
        max_per_page=50,
    )
    assert params.q == "bio"
    assert params.filters == {"status": "published", "category": ""}
    assert params.sort == "newest"
    assert params.page == 1
    assert params.per_page == 50
    assert "q=bio" in params.query_params
    assert "status=published" in params.query_params
    assert "category=" not in params.export_qs

    assert (
        safe_admin_redirect(
            "/admin/news?page=2",
            allowed_prefix="/admin/news",
            fallback="/admin/news",
        )
        == "/admin/news?page=2"
    )
    assert (
        safe_admin_redirect(
            "//evil.example.com",
            allowed_prefix="/admin/news",
            fallback="/admin/news",
        )
        == "/admin/news"
    )
    redir = flash_redirect("/admin/news?page=2", msg="Saved ok")
    assert redir.status_code == 303
    assert redir.headers["location"] == "/admin/news?page=2&msg=Saved%20ok"


def test_csv_export_neutralizes_formula_injection() -> None:
    assert csv_safe_cell("=SUM(A1)") == "'=SUM(A1)"
    assert csv_safe_cell("+123") == "'+123"
    assert csv_safe_cell("-1") == "'-1"
    assert csv_safe_cell("@cmd") == "'@cmd"
    assert csv_safe_cell("normal") == "normal"

    resp = build_csv_response(
        ["Title", "Value"],
        [["Safe", "=cmd|' /C calc'!A0"], ["Row2", "ok"]],
        filename="../../weird name",
    )
    assert resp.headers["content-type"] == "text/csv; charset=utf-8"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["content-disposition"].endswith('.csv"')
    assert "'=cmd|' /C calc'!A0" in resp.body.decode("utf-8")


def test_search_sort_paginate_and_status_audit(tmp_path: Path) -> None:
    db_file = tmp_path / "crud_unit.db"
    engine = create_db_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    try:
        with session_factory() as db:
            role = Role(name="editor", description="Editor")
            actor = User(
                full_name="Editor One",
                email="editor@example.org",
                password_hash="hashed",
                roles=[role],
            )
            db.add_all([role, actor])
            db.add_all(
                [
                    Page(slug="alpha-page", title="Alpha Bio", status="draft"),
                    Page(slug="beta-page", title="Beta Bio", status="published"),
                    Page(slug="gamma-page", title="Gamma Chemistry", status="draft"),
                ]
            )
            db.commit()

            stmt = apply_search(select(Page), "bio", (Page.title, Page.slug))
            stmt = apply_sort(
                stmt,
                "title_desc",
                {"title_asc": (Page.title.asc(),), "title_desc": (Page.title.desc(),)},
                default_key="title_asc",
            )
            page1 = paginate_query(db, stmt, page=1, per_page=1)
            assert page1.total == 2
            assert page1.total_pages == 2
            assert page1.start_index == 1
            assert page1.end_index == 1
            assert page1.items[0].slug == "beta-page"

            # Out-of-range page clamps safely to last page
            page99 = paginate_query(db, stmt, page=99, per_page=1)
            assert page99.page == 2
            assert page99.items[0].slug == "alpha-page"

            alpha = page99.items[0]
            with pytest.raises(BadRequestError):
                change_status_with_audit(
                    db,
                    actor=actor,
                    entity=alpha,
                    new_status="archived",
                    allowed_statuses=("draft", "published"),
                    entity_type="page",
                    action="cms.page.status",
                )

            prev, new = change_status_with_audit(
                db,
                actor=actor,
                entity=alpha,
                new_status="published",
                allowed_statuses=("draft", "published"),
                entity_type="page",
                action="cms.page.status",
                note="Approved by editorial desk",
            )
            assert (prev, new) == ("draft", "published")
            assert alpha.status == "published"

            log = db.scalar(select(AuditLog).where(AuditLog.action == "cms.page.status"))
            assert log is not None
            assert log.entity_id == alpha.id
            assert log.change_summary_json["from"] == "draft"
            assert log.change_summary_json["to"] == "published"
            assert log.change_summary_json["note"] == "Approved by editorial desk"
    finally:
        engine.dispose()


def test_admin_crud_jinja_macros_render() -> None:
    macro_src = (
        '{% import "components/_admin_crud.html" as crud %}'
        '{{ crud.crud_header("Items", "Manage items", export_url="/admin/items/export", '
        'create_url="/admin/items/new", badge_text="L2") }}'
        '{{ crud.crud_filter_bar("/admin/items", q="test", '
        'filters=[{"name":"status","label":"Status","value":"open",'
        '"options":[{"value":"open","label":"Open"}]}], '
        'sort_options=[{"value":"newest","label":"Newest"}], '
        'selected_sort="newest", shown=1, total=5) }}'
        '{{ crud.status_change_form("/admin/items/1/status", "csrf-tok", "open", '
        '["open", "closed"], note_name="note") }}'
        "{{ crud.empty_row(4) }}"
        '{{ crud.crud_pagination_footer(2, 4, 75, 20, "/admin/items", "&q=test") }}'
    )
    html = templates.env.from_string(macro_src).render()
    assert "Manage items" in html
    assert "/admin/items/export" in html
    assert "/admin/items/new" in html
    assert "crud-filter-status" in html
    assert "Showing 1 of 5 record(s)" in html
    assert 'name="_csrf_token" value="csrf-tok"' in html
    assert "Showing 21–40 of 75" in html
    assert "No records match the selected filters." in html
