"""add_fts5_search_index

Revision ID: c4d8e2f1a903
Revises: 76a20279fe77
Create Date: 2026-12-23 16:20:00.000000
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4d8e2f1a903"
down_revision: str | Sequence[str] | None = "76a20279fe77"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create unified SQLite FTS5 search_index virtual table, sync triggers, and backfill."""
    op.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(
            entity_type UNINDEXED,
            entity_id   UNINDEXED,
            slug        UNINDEXED,
            title,
            summary,
            body,
            tokenize = 'porter unicode61'
        )
        """
    )

    # Triggers for `news` (books and events triggers will be added in Phases 3 & 4).
    op.execute(
        """
        CREATE TRIGGER IF NOT EXISTS news_ai_search
        AFTER INSERT ON news
        WHEN NEW.status = 'published' AND NEW.deleted_at IS NULL
        BEGIN
            INSERT INTO search_index (entity_type, entity_id, slug, title, summary, body)
            VALUES (
                'news',
                NEW.id,
                NEW.slug,
                COALESCE(NEW.title, ''),
                COALESCE(NEW.summary, ''),
                COALESCE(NEW.body_html, '')
            );
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER IF NOT EXISTS news_au_search
        AFTER UPDATE ON news
        BEGIN
            DELETE FROM search_index WHERE entity_type = 'news' AND entity_id = OLD.id;
            INSERT INTO search_index (entity_type, entity_id, slug, title, summary, body)
            SELECT
                'news',
                NEW.id,
                NEW.slug,
                COALESCE(NEW.title, ''),
                COALESCE(NEW.summary, ''),
                COALESCE(NEW.body_html, '')
            WHERE NEW.status = 'published' AND NEW.deleted_at IS NULL;
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER IF NOT EXISTS news_ad_search
        AFTER DELETE ON news
        BEGIN
            DELETE FROM search_index WHERE entity_type = 'news' AND entity_id = OLD.id;
        END
        """
    )

    # Triggers for `programs`.
    op.execute(
        """
        CREATE TRIGGER IF NOT EXISTS programs_ai_search
        AFTER INSERT ON programs
        WHEN NEW.status = 'open' AND NEW.deleted_at IS NULL
        BEGIN
            INSERT INTO search_index (entity_type, entity_id, slug, title, summary, body)
            VALUES (
                'program',
                NEW.id,
                NEW.slug,
                COALESCE(NEW.title, ''),
                COALESCE(NEW.summary, ''),
                TRIM(
                    COALESCE(NEW.description_html, '') || ' ' || COALESCE(NEW.eligibility_text, '')
                )
            );
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER IF NOT EXISTS programs_au_search
        AFTER UPDATE ON programs
        BEGIN
            DELETE FROM search_index WHERE entity_type = 'program' AND entity_id = OLD.id;
            INSERT INTO search_index (entity_type, entity_id, slug, title, summary, body)
            SELECT
                'program',
                NEW.id,
                NEW.slug,
                COALESCE(NEW.title, ''),
                COALESCE(NEW.summary, ''),
                TRIM(
                    COALESCE(NEW.description_html, '') || ' ' || COALESCE(NEW.eligibility_text, '')
                )
            WHERE NEW.status = 'open' AND NEW.deleted_at IS NULL;
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER IF NOT EXISTS programs_ad_search
        AFTER DELETE ON programs
        BEGIN
            DELETE FROM search_index WHERE entity_type = 'program' AND entity_id = OLD.id;
        END
        """
    )

    # Backfill existing published news and open programs.
    op.execute("DELETE FROM search_index")
    op.execute(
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
    op.execute(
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


def downgrade() -> None:
    """Drop FTS5 sync triggers and search_index virtual table."""
    op.execute("DROP TRIGGER IF EXISTS programs_ad_search")
    op.execute("DROP TRIGGER IF EXISTS programs_au_search")
    op.execute("DROP TRIGGER IF EXISTS programs_ai_search")
    op.execute("DROP TRIGGER IF EXISTS news_ad_search")
    op.execute("DROP TRIGGER IF EXISTS news_au_search")
    op.execute("DROP TRIGGER IF EXISTS news_ai_search")
    op.execute("DROP TABLE IF EXISTS search_index")
