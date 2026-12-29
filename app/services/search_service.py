"""Business logic for unified SQLite FTS5 global search across news, programs, books, events."""

import html
import math
import re
from typing import Any

from sqlalchemy.orm import Session

from app.repositories.search import SearchRepository

ENTITY_LABELS: dict[str, str] = {
    "news": "News & Notifications",
    "program": "Programs & Internships",
    "book": "Books",
    "event": "Events & Conferences",
}

ENTITY_URL_PREFIX: dict[str, str] = {
    "news": "/news/",
    "program": "/programs/",
    "book": "/books/",
    "event": "/events/",
}

_FTS_RESERVED: frozenset[str] = frozenset({"AND", "OR", "NOT", "NEAR"})
_TOKEN_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")


def sanitize_fts_query(raw_query: str) -> str:
    """Convert raw user search text into a safe FTS5 prefix-query expression.

    Strips all FTS5 operators, quotes, wildcards, column filters, and punctuation so
    untrusted input can never trigger FTS5 syntax errors or operator injection.
    """
    if not raw_query:
        return ""
    tokens = [
        tok
        for tok in _TOKEN_RE.findall(raw_query)
        if tok and tok.upper() not in _FTS_RESERVED and len(tok) <= 64
    ]
    # Limit to 10 tokens to avoid pathological query expansion.
    safe_tokens = tokens[:10]
    if not safe_tokens:
        return ""
    return " ".join(f'"{tok}"*' for tok in safe_tokens)


def strip_html_text(value: str, *, max_len: int = 220) -> str:
    """Return clean plain text suitable for autoescaped snippet rendering."""
    if not value:
        return ""
    unescaped = html.unescape(_HTML_TAG_RE.sub(" ", value))
    cleaned = _WHITESPACE_RE.sub(" ", unescaped).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


class SearchService:
    """Provides safe FTS5 full-text search across supported public content types."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = SearchRepository(db)

    def search(
        self,
        q: str | None = None,
        *,
        entity_type: str | None = None,
        page: int = 1,
        page_size: int = 12,
    ) -> dict[str, Any]:
        raw_q = (q or "").strip()
        normalized_type = (entity_type or "").strip().lower()
        active_type = normalized_type if normalized_type in ENTITY_LABELS else None

        safe_page = max(1, page)
        safe_size = max(1, min(50, page_size))
        match_expr = sanitize_fts_query(raw_q)

        if not match_expr:
            return {
                "query": raw_q,
                "entity_type": active_type or "",
                "items": [],
                "counts_by_type": {},
                "type_options": [
                    {"value": k, "label": v, "count": 0} for k, v in ENTITY_LABELS.items()
                ],
                "meta": {
                    "page": 1,
                    "page_size": safe_size,
                    "total": 0,
                    "total_pages": 1,
                },
            }

        counts = self.repo.count_by_type(match_expr)
        total = counts.get(active_type, 0) if active_type else sum(counts.values())
        total_pages = max(1, math.ceil(total / safe_size)) if total else 1
        safe_page = min(safe_page, total_pages)
        offset = (safe_page - 1) * safe_size

        rows = self.repo.query_matches(
            match_expr,
            entity_type=active_type,
            limit=safe_size,
            offset=offset,
        )

        items: list[dict[str, Any]] = []
        for row in rows:
            etype = str(row["entity_type"])
            prefix = ENTITY_URL_PREFIX.get(etype, "/")
            summary_text = strip_html_text(str(row.get("summary") or ""))
            body_excerpt = strip_html_text(str(row.get("body_excerpt") or ""))
            items.append(
                {
                    "entity_type": etype,
                    "entity_label": ENTITY_LABELS.get(etype, etype.title()),
                    "entity_id": int(row["entity_id"]),
                    "slug": str(row["slug"]),
                    "title": str(row["title"]),
                    "excerpt": summary_text or body_excerpt,
                    "url": f"{prefix}{row['slug']}",
                }
            )

        return {
            "query": raw_q,
            "entity_type": active_type or "",
            "items": items,
            "counts_by_type": counts,
            "type_options": [
                {"value": k, "label": v, "count": counts.get(k, 0)}
                for k, v in ENTITY_LABELS.items()
            ],
            "meta": {
                "page": safe_page,
                "page_size": safe_size,
                "total": total,
                "total_pages": total_pages,
            },
        }

    def rebuild_index(self) -> int:
        return self.repo.rebuild_from_sources()
