"""Data-access layer for unified SQLite FTS5 global search (`search_index`)."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


class SearchRepository:
    """Executes safe bound-parameter FTS5 queries against `search_index`."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def count_matches(self, match_expr: str, *, entity_type: str | None = None) -> int:
        sql = text(
            """
            SELECT COUNT(*)
            FROM search_index
            WHERE search_index MATCH :q
              AND (:entity_type IS NULL OR entity_type = :entity_type)
            """
        )
        return int(
            self.db.execute(sql, {"q": match_expr, "entity_type": entity_type}).scalar() or 0
        )

    def count_by_type(self, match_expr: str) -> dict[str, int]:
        sql = text(
            """
            SELECT entity_type, COUNT(*) AS cnt
            FROM search_index
            WHERE search_index MATCH :q
            GROUP BY entity_type
            """
        )
        rows = self.db.execute(sql, {"q": match_expr}).all()
        return {str(r.entity_type): int(r.cnt) for r in rows}

    def query_matches(
        self,
        match_expr: str,
        *,
        entity_type: str | None = None,
        limit: int = 12,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        # Use empty snippet markers so we never mix raw HTML into FTS output.
        sql = text(
            """
            SELECT
                entity_type,
                entity_id,
                slug,
                title,
                summary,
                snippet(search_index, 5, '', '', '…', 24) AS body_excerpt,
                rank
            FROM search_index
            WHERE search_index MATCH :q
              AND (:entity_type IS NULL OR entity_type = :entity_type)
            ORDER BY rank
            LIMIT :limit OFFSET :offset
            """
        )
        rows = self.db.execute(
            sql,
            {
                "q": match_expr,
                "entity_type": entity_type,
                "limit": limit,
                "offset": offset,
            },
        ).mappings()
        return [dict(r) for r in rows]

    def rebuild_from_sources(self) -> int:
        """Rebuild `search_index` from currently published source tables."""
        self.db.execute(text("DELETE FROM search_index"))
        self.db.execute(
            text(
                """
                INSERT INTO search_index (entity_type, entity_id, slug, title, summary, body)
                SELECT
                    'news',
                    id,
                    slug,
                    COALESCE(title, ''),
                    COALESCE(summary, ''),
                    COALESCE(body_html, '')
                FROM news
                WHERE status = 'published' AND deleted_at IS NULL
                """
            )
        )
        self.db.execute(
            text(
                """
                INSERT INTO search_index (entity_type, entity_id, slug, title, summary, body)
                SELECT
                    'program',
                    id,
                    slug,
                    COALESCE(title, ''),
                    COALESCE(summary, ''),
                    TRIM(COALESCE(description_html, '') || ' ' || COALESCE(eligibility_text, ''))
                FROM programs
                WHERE status = 'open' AND deleted_at IS NULL
                """
            )
        )
        self.db.execute(
            text(
                """
                INSERT INTO search_index (entity_type, entity_id, slug, title, summary, body)
                SELECT
                    'book',
                    id,
                    slug,
                    COALESCE(title, ''),
                    COALESCE(summary, ''),
                    TRIM(
                        COALESCE(category, '') || ' ' || COALESCE(isbn, '') || ' ' ||
                        COALESCE(doi, '') || ' ' || COALESCE(publisher, '')
                    )
                FROM books
                WHERE status = 'published' AND deleted_at IS NULL
                """
            )
        )
        self.db.execute(
            text(
                """
                INSERT INTO search_index (entity_type, entity_id, slug, title, summary, body)
                SELECT
                    'event',
                    id,
                    slug,
                    COALESCE(title, ''),
                    COALESCE(summary, ''),
                    TRIM(
                        COALESCE(event_type, '') || ' ' || COALESCE(venue, '') || ' ' ||
                        COALESCE(description_html, '')
                    )
                FROM events
                WHERE status IN ('upcoming', 'ongoing', 'past') AND deleted_at IS NULL
                """
            )
        )
        total = int(self.db.execute(text("SELECT COUNT(*) FROM search_index")).scalar() or 0)
        self.db.commit()
        return total
