"""CMS foundation models: pages, sections, banners, menus, news, testimonials, SEO, contact."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel, SoftDeleteBaseModel, utcnow


class Page(SoftDeleteBaseModel):
    """CMS-managed informational page."""

    __tablename__ = "pages"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'published')", name="valid_page_status"),
    )

    slug: Mapped[str] = mapped_column(String(150), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    body_html: Mapped[str] = mapped_column(Text, default="", nullable=False)
    template: Mapped[str] = mapped_column(String(120), default="public/page.html", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False, index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sections: Mapped[list["PageSection"]] = relationship(
        back_populates="page",
        cascade="all, delete-orphan",
        order_by="PageSection.sort_order",
    )


class PageSection(BaseModel):
    """Structured repeatable section belonging to a CMS Page."""

    __tablename__ = "page_sections"
    __table_args__ = (UniqueConstraint("page_id", "section_key", name="uq_page_section_key"),)

    page_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("pages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    section_key: Mapped[str] = mapped_column(String(100), nullable=False)
    title: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    content_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    page: Mapped[Page] = relationship(back_populates="sections")


class Banner(SoftDeleteBaseModel):
    """Homepage hero / promotional banner (ADM05)."""

    __tablename__ = "banners"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    subtitle: Mapped[str] = mapped_column(Text, default="", nullable=False)
    image_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    image_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    cta_label: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    cta_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)


class Menu(BaseModel):
    """Named navigation menu (`primary`, `secondary`, `utility`, `footer`)."""

    __tablename__ = "menus"

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)

    items: Mapped[list["MenuItem"]] = relationship(
        back_populates="menu",
        cascade="all, delete-orphan",
        order_by="MenuItem.sort_order",
    )


class MenuItem(BaseModel):
    """Database-driven menu entry supporting optional nested dropdown items."""

    __tablename__ = "menu_items"

    menu_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("menus.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parent_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("menu_items.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    open_in_new_tab: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_cta: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    menu: Mapped[Menu] = relationship(back_populates="items")


class NewsCategory(BaseModel):
    """Category taxonomy for News & Notifications (P10, P75–P76)."""

    __tablename__ = "news_categories"

    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class NewsItem(SoftDeleteBaseModel):
    """News announcement or academic notification (ADM06)."""

    __tablename__ = "news"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'published')", name="valid_news_status"),
    )

    category_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("news_categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    body_html: Mapped[str] = mapped_column(Text, default="", nullable=False)
    attachment_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False, index=True)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )
    author_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    category: Mapped[NewsCategory | None] = relationship()


class Testimonial(SoftDeleteBaseModel):
    """Customer, author, student, or institutional testimonial (P14, ADM18)."""

    __tablename__ = "testimonials"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="valid_testimonial_status",
        ),
    )

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    designation: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    organization: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="academic_publishing", nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    photo_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class SEOMeta(BaseModel):
    """Per-path or per-entity SEO & Open Graph metadata."""

    __tablename__ = "seo_meta"

    entity_type: Mapped[str] = mapped_column(String(60), default="", nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    path: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, index=True)
    meta_title: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    meta_description: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    og_title: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    og_description: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    og_image_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    noindex: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class NewsletterSubscriber(BaseModel):
    """Newsletter subscription list."""

    __tablename__ = "newsletter_subscribers"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'unsubscribed')", name="valid_newsletter_status"),
    )

    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    subscribed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        nullable=False,
    )
    unsubscribed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ContactMessage(SoftDeleteBaseModel):
    """Submitted Contact Us enquiry message (ADM24)."""

    __tablename__ = "contact_messages"
    __table_args__ = (
        CheckConstraint(
            "status IN ('new', 'in_progress', 'resolved', 'closed')",
            name="valid_contact_status",
        ),
    )

    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="new", nullable=False, index=True)
    handled_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class LeadershipMember(BaseModel):
    """Leadership, executive board, and advisory council profiles for About Us (P02)."""

    __tablename__ = "leadership_members"
    __table_args__ = (
        CheckConstraint(
            "group_type IN ('founder', 'executive_board', "
            "'national_advisory', 'international_advisory')",
            name="valid_leadership_group",
        ),
    )

    group_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    role_title: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    affiliation: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    bio: Mapped[str] = mapped_column(Text, default="", nullable=False)
    photo_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)


class Achievement(BaseModel):
    """Organizational milestones and achievement counters for About Us (P02)."""

    __tablename__ = "achievements"

    title: Mapped[str] = mapped_column(String(150), nullable=False)
    metric_value: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
