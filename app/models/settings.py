"""Site configuration and external journal reference link models."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class SiteSetting(BaseModel):
    """Database-backed key/value settings editable via ADM26."""

    __tablename__ = "site_settings"
    __table_args__ = (
        CheckConstraint(
            "value_type IN ('string', 'int', 'bool', 'json')",
            name="valid_value_type",
        ),
    )

    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    value: Mapped[str] = mapped_column(Text, default="", nullable=False)
    value_type: Mapped[str] = mapped_column(String(20), default="string", nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    updated_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    def __repr__(self) -> str:
        return f"<SiteSetting key={self.key!r}>"


class JournalReference(BaseModel):
    """Lightweight reference entries & verified links to curevitajournals.com (ADM11)."""

    __tablename__ = "journal_references"
    __table_args__ = (
        CheckConstraint("home_url LIKE 'https://%'", name="home_url_https"),
        CheckConstraint(
            "submission_url = '' OR submission_url LIKE 'https://%'",
            name="submission_url_https",
        ),
    )

    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug_external: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)

    home_url: Mapped[str] = mapped_column(String(500), nullable=False)
    about_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    submission_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    author_guidelines_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    peer_review_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    current_issue_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    archive_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    editorial_board_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)

    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    def __repr__(self) -> str:
        return f"<JournalReference code={self.code!r}>"
