"""Application Framework models: configurable forms, fields, submissions, docs & history."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BaseModel, IDMixin, SoftDeleteBaseModel, utcnow


class ApplicationForm(BaseModel):
    """Configurable dynamic form definition used across modules."""

    __tablename__ = "application_forms"

    form_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    module: Mapped[str] = mapped_column(String(60), default="general", nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    requires_login: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Informational fee fields only — no payment gateway.
    fee_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    fee_currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    fee_note: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    fields: Mapped[list["FormField"]] = relationship(
        back_populates="form",
        cascade="all, delete-orphan",
        order_by="FormField.sort_order, FormField.id",
    )


class FormField(BaseModel):
    """Configurable field belonging to an ApplicationForm."""

    __tablename__ = "form_fields"
    __table_args__ = (
        UniqueConstraint("form_id", "field_key", name="uq_form_field_key"),
        CheckConstraint(
            "field_type IN ('text', 'textarea', 'email', 'select', 'radio', "
            "'checkbox', 'number', 'date', 'file')",
            name="valid_form_field_type",
        ),
    )

    form_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("application_forms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    section_key: Mapped[str] = mapped_column(String(60), default="general", nullable=False)
    section_title: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    field_key: Mapped[str] = mapped_column(String(80), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    field_type: Mapped[str] = mapped_column(String(20), default="text", nullable=False)
    is_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    options_json: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list, nullable=False)
    validation_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    form: Mapped[ApplicationForm] = relationship(back_populates="fields")


class Application(SoftDeleteBaseModel):
    """Unified submission record tracked by the Application Framework."""

    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'submitted', 'under_review', 'approved', "
            "'rejected', 'needs_changes', 'completed', 'withdrawn')",
            name="valid_application_status",
        ),
    )

    reference_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    form_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("application_forms.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    entity_type: Mapped[str] = mapped_column(String(60), default="", nullable=False, index=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(24), default="submitted", nullable=False, index=True)
    answers_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    referral_code: Mapped[str] = mapped_column(String(60), default="", nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_note: Mapped[str] = mapped_column(Text, default="", nullable=False)

    form: Mapped[ApplicationForm] = relationship()
    documents: Mapped[list["ApplicationDocument"]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
    )
    history: Mapped[list["ApplicationStatusHistory"]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="ApplicationStatusHistory.created_at, ApplicationStatusHistory.id",
    )


class ApplicationDocument(BaseModel):
    """Uploaded document attached to a unified Application with verification status."""

    __tablename__ = "application_documents"

    application_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    field_key: Mapped[str] = mapped_column(String(80), default="attachment", nullable=False)
    file_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verified_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_note: Mapped[str] = mapped_column(String(255), default="", nullable=False)

    application: Mapped[Application] = relationship(back_populates="documents")


class ApplicationStatusHistory(Base, IDMixin):
    """Append-only status transition timeline for an Application."""

    __tablename__ = "application_status_history"

    application_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[str] = mapped_column(String(24), default="", nullable=False)
    to_status: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        nullable=False,
        index=True,
    )

    application: Mapped[Application] = relationship(back_populates="history")
