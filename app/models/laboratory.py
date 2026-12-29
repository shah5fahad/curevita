"""R&D and Laboratory models: services catalog, enquiries, and quotations (P03, P18–P24)."""

from datetime import date
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel, SoftDeleteBaseModel


class LabService(SoftDeleteBaseModel):
    """Laboratory capability or service catalog item (P18–P23)."""

    __tablename__ = "lab_services"
    __table_args__ = (
        CheckConstraint(
            "category IN ('rd', 'biologics', 'small_molecule', 'drug_discovery', "
            "'advanced_analysis', 'equipment_reagents')",
            name="valid_lab_category",
        ),
    )

    category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    specs_html: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sample_info: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)


class LabEnquiry(SoftDeleteBaseModel):
    """Customer enquiry or quotation request for R&D/Lab services (P24)."""

    __tablename__ = "lab_enquiries"
    __table_args__ = (
        CheckConstraint(
            "request_type IN ('enquiry', 'quotation')",
            name="valid_lab_request_type",
        ),
        CheckConstraint(
            "status IN ('new', 'in_progress', 'quoted', 'resolved', 'closed')",
            name="valid_lab_enquiry_status",
        ),
    )

    reference_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    service_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("lab_services.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    organization: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    mobile: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    request_type: Mapped[str] = mapped_column(String(20), default="enquiry", nullable=False)
    sample_type: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    sample_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    attachment_ids_json: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="new", nullable=False, index=True)

    service: Mapped[LabService | None] = relationship()
    quotations: Mapped[list["Quotation"]] = relationship(
        back_populates="enquiry",
        cascade="all, delete-orphan",
        order_by="Quotation.id.desc()",
    )


class Quotation(BaseModel):
    """Issued price quotation linked to a LabEnquiry (ADM09)."""

    __tablename__ = "quotations"

    enquiry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("lab_enquiries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    quote_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    validity_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    pdf_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    issued_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    enquiry: Mapped[LabEnquiry] = relationship(back_populates="quotations")
