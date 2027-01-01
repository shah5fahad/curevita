"""Publishing models: services, packages, authors, enquiries & book registrations (P05, P32–44)."""

from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, SoftDeleteBaseModel


class PublicationService(SoftDeleteBaseModel):
    """Academic writing, editing, or publishing service catalog item (P32–P39)."""

    __tablename__ = "publication_services"

    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(50), default="writing", nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    details_html: Mapped[str] = mapped_column(Text, default="", nullable=False)
    turnaround_text: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)


class PublicationPackage(SoftDeleteBaseModel):
    """Informational publishing package & pricing tier (P40; no payment gateway)."""

    __tablename__ = "publication_packages"

    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    tagline: Mapped[str] = mapped_column(String(250), default="", nullable=False)
    price_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    features_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Author(SoftDeleteBaseModel):
    """Author profile powering Author Spotlight (P41) and Phase 3 Books catalog (P53)."""

    __tablename__ = "authors"

    slug: Mapped[str] = mapped_column(String(150), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    designation: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    organization: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    bio: Mapped[str] = mapped_column(Text, default="", nullable=False)
    orcid: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    photo_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    books_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_spotlight: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class PublishingEnquiry(SoftDeleteBaseModel):
    """Six-section Writing & Publishing enquiry with uploaded supporting documents (P42)."""

    __tablename__ = "publishing_enquiries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('new', 'in_progress', 'quoted', 'resolved', 'closed')",
            name="valid_publishing_enquiry_status",
        ),
    )

    reference_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    application_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("applications.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    applicant_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    services_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    research_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    additional_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    file_ids_json: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    declaration_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    contact_email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="new", nullable=False, index=True)


class BookRegistration(SoftDeleteBaseModel):
    """Authenticated Book Publication Registration submission (P43)."""

    __tablename__ = "book_registrations"
    __table_args__ = (
        CheckConstraint(
            "format IN ('ebook', 'paperback', 'hardcover', 'audiobook', 'multiformat')",
            name="valid_book_registration_format",
        ),
        CheckConstraint(
            "status IN ('submitted', 'under_review', 'approved', 'rejected', 'completed')",
            name="valid_book_registration_status",
        ),
    )

    reference_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    application_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("applications.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    working_title: Mapped[str] = mapped_column(String(250), nullable=False)
    subtitle: Mapped[str] = mapped_column(String(250), default="", nullable=False)
    genre_subject: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    format: Mapped[str] = mapped_column(String(30), default="paperback", nullable=False)
    estimated_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    language: Mapped[str] = mapped_column(String(60), default="English", nullable=False)
    co_authors: Mapped[str] = mapped_column(Text, default="", nullable=False)
    authors_json: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list, nullable=False)
    synopsis: Mapped[str] = mapped_column(Text, default="", nullable=False)
    package_slug: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    proposal_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    payment_proof_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    attachment_ids_json: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    contact_email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="submitted", nullable=False, index=True)


class Book(SoftDeleteBaseModel):
    """Published book catalog entry with manual ISBN/DOI and purchase links (P53)."""

    __tablename__ = "books"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'published')",
            name="valid_book_status",
        ),
    )

    slug: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="General", nullable=False, index=True)
    isbn: Mapped[str] = mapped_column(String(40), default="", nullable=False, index=True)
    doi: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    publisher: Mapped[str] = mapped_column(String(180), default="Curevita Research", nullable=False)
    publication_year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    format: Mapped[str] = mapped_column(String(60), default="Paperback / eBook", nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cover_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    purchase_links_json: Mapped[list[dict[str, str]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    price_display: Mapped[str] = mapped_column(String(60), default="", nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="published", nullable=False, index=True)

    author_links: Mapped[list["BookAuthor"]] = relationship(
        back_populates="book",
        cascade="all, delete-orphan",
        order_by="BookAuthor.author_order",
    )


class BookAuthor(Base):
    """Association table linking published Books to Authors in display order."""

    __tablename__ = "book_authors"

    book_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("books.id", ondelete="CASCADE"),
        primary_key=True,
    )
    author_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("authors.id", ondelete="CASCADE"),
        primary_key=True,
    )
    author_order: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    book: Mapped[Book] = relationship(back_populates="author_links")
    author: Mapped[Author] = relationship()
