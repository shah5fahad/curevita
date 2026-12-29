"""Reusable Admin CRUD helpers: list params, search, sort, pagination, status & CSV export."""

import csv
import io
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import Response
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError
from app.models.identity import User
from app.services.audit_service import AuditService

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class AdminListParams:
    """Normalized query state shared by admin list views, APIs, pagination, and CSV export."""

    q: str
    filters: dict[str, str]
    sort: str
    page: int
    per_page: int
    query_params: str  # prefixed with '&' when non-empty (for pagination macro)
    export_qs: str  # without leading '?' (for CSV export URLs)


@dataclass(frozen=True)
class PaginatedResult:
    """Paginated SQLAlchemy result envelope."""

    items: list[Any]
    total: int
    page: int
    per_page: int
    total_pages: int

    @property
    def start_index(self) -> int:
        return 0 if self.total == 0 else (self.page - 1) * self.per_page + 1

    @property
    def end_index(self) -> int:
        return 0 if self.total == 0 else min(self.page * self.per_page, self.total)


def parse_list_params(
    raw_params: Mapping[str, Any],
    *,
    filter_keys: Sequence[str] = (),
    allowed_filters: Mapping[str, Sequence[str]] | None = None,
    allowed_sorts: Sequence[str] = ("newest", "oldest"),
    default_sort: str = "newest",
    default_per_page: int = 20,
    max_per_page: int = 100,
) -> AdminListParams:
    """Parse and sanitize list/search/filter/sort/pagination parameters from a mapping."""
    q = str(raw_params.get("q", "") or "").strip()[:120]

    filters: dict[str, str] = {}
    for key in filter_keys:
        val = str(raw_params.get(key, "") or "").strip()
        if allowed_filters and key in allowed_filters and val and val not in allowed_filters[key]:
            val = ""
        filters[key] = val

    raw_sort = str(raw_params.get("sort", default_sort) or default_sort).strip()
    sort = raw_sort if raw_sort in allowed_sorts else default_sort

    try:
        page = max(1, int(str(raw_params.get("page", 1) or 1)))
    except ValueError:
        page = 1

    try:
        per_page = int(str(raw_params.get("per_page", default_per_page) or default_per_page))
    except ValueError:
        per_page = default_per_page
    per_page = min(max_per_page, max(1, per_page))

    active_items: dict[str, str] = {}
    export_items: dict[str, str] = {}
    if q:
        active_items["q"] = q
        export_items["q"] = q
    for key, val in filters.items():
        if val:
            active_items[key] = val
            export_items[key] = val
    if sort and sort != default_sort:
        active_items["sort"] = sort

    qs = urlencode(active_items)
    return AdminListParams(
        q=q,
        filters=filters,
        sort=sort,
        page=page,
        per_page=per_page,
        query_params=f"&{qs}" if qs else "",
        export_qs=urlencode(export_items),
    )


def apply_search(stmt: Any, query_text: str, columns: Sequence[Any]) -> Any:
    """Apply case-insensitive OR ILIKE search across the specified SQLAlchemy columns."""
    cleaned = (query_text or "").strip()
    if not cleaned or not columns:
        return stmt
    pattern = f"%{cleaned}%"
    return stmt.where(or_(*(col.ilike(pattern) for col in columns)))


def apply_sort(
    stmt: Any,
    sort_key: str,
    sort_map: Mapping[str, Sequence[Any]],
    *,
    default_key: str,
) -> Any:
    """Apply allow-listed ORDER BY clauses using a caller-supplied mapping."""
    clauses = sort_map.get(sort_key) or sort_map.get(default_key) or ()
    return stmt.order_by(*clauses) if clauses else stmt


def paginate_query(
    db: Session,
    stmt: Any,
    *,
    page: int = 1,
    per_page: int = 20,
    max_per_page: int = 100,
) -> PaginatedResult:
    """Execute count + paginated slice query with safe out-of-range page clamping."""
    safe_per_page = min(max_per_page, max(1, per_page))
    safe_page = max(1, page)

    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int(db.scalar(count_stmt) or 0)
    total_pages = max(1, math.ceil(total / safe_per_page)) if total else 1
    if safe_page > total_pages:
        safe_page = total_pages

    rows = list(db.scalars(stmt.offset((safe_page - 1) * safe_per_page).limit(safe_per_page)).all())
    return PaginatedResult(
        items=rows,
        total=total,
        page=safe_page,
        per_page=safe_per_page,
        total_pages=total_pages,
    )


def change_status_with_audit(
    db: Session,
    *,
    actor: User,
    entity: Any,
    new_status: str,
    allowed_statuses: Sequence[str],
    entity_type: str,
    action: str,
    field: str = "status",
    note: str = "",
    extra_summary: dict[str, Any] | None = None,
    commit: bool = True,
) -> tuple[str, str]:
    """Validate and apply an entity status change while recording an append-only audit entry."""
    cleaned = (new_status or "").strip()
    if cleaned not in allowed_statuses:
        raise BadRequestError(
            f"Invalid status '{cleaned}'. Allowed values: {', '.join(allowed_statuses)}."
        )

    previous = str(getattr(entity, field))
    setattr(entity, field, cleaned)

    summary: dict[str, Any] = {
        "field": field,
        "from": previous,
        "to": cleaned,
    }
    if note.strip():
        summary["note"] = note.strip()[:255]
    if extra_summary:
        summary.update(extra_summary)

    AuditService(db).record(
        action=action,
        actor=actor,
        entity_type=entity_type,
        entity_id=getattr(entity, "id", None),
        change_summary=summary,
        commit=False,
    )
    if commit:
        db.commit()
        db.refresh(entity)
    return previous, cleaned


def csv_safe_cell(value: Any) -> str:
    """Neutralize spreadsheet formula injection characters in CSV exports."""
    text_val = "" if value is None else str(value)
    if text_val and text_val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text_val}"
    return text_val


def build_csv_response(
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
    *,
    filename: str,
) -> Response:
    """Build a hardened downloadable CSV Response with formula-injection neutralization."""
    safe_name = _SAFE_FILENAME_RE.sub("-", (filename or "export.csv").strip()).strip("-")
    if not safe_name.lower().endswith(".csv"):
        safe_name = f"{safe_name or 'export'}.csv"

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([csv_safe_cell(h) for h in headers])
    for row in rows:
        writer.writerow([csv_safe_cell(cell) for cell in row])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def flash_redirect(url: str, *, msg: str = "", err: str = "") -> RedirectResponse:
    """Return a 303 redirect with URL-encoded flash query param (`msg` or `err`)."""
    sep = "&" if "?" in url else "?"
    if err:
        return RedirectResponse(url=f"{url}{sep}err={quote(err)}", status_code=303)
    if msg:
        return RedirectResponse(url=f"{url}{sep}msg={quote(msg)}", status_code=303)
    return RedirectResponse(url=url, status_code=303)


def safe_admin_redirect(raw: str, *, allowed_prefix: str, fallback: str) -> str:
    """Restrict post-action redirect targets to a same-site admin path prefix."""
    candidate = (raw or "").strip()
    if candidate.startswith(allowed_prefix) and not candidate.startswith("//"):
        return candidate
    return fallback
