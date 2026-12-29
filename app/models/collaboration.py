"""Collaboration and institutional MoU enquiry model (P12, P84–P90)."""

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import SoftDeleteBaseModel


class CollaborationEnquiry(SoftDeleteBaseModel):
    """Institutional partnership enquiry or MoU request (P90)."""

    __tablename__ = "collaboration_enquiries"
    __table_args__ = (
        CheckConstraint(
            "collaboration_type IN ('academic', 'hospital', 'laboratory', "
            "'industry', 'diagnostic_center', 'mou')",
            name="valid_collab_type",
        ),
        CheckConstraint(
            "status IN ('new', 'in_progress', 'approved', 'resolved', 'closed')",
            name="valid_collab_status",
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
    collaboration_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    institution_name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(150), nullable=False)
    designation: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    mobile: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    city_state: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    tier: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    proposal_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    attachment_ids_json: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="new", nullable=False, index=True)
