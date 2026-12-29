"""Technology Business Incubator (CBAT-TBI) models (P16, P98–P106, ADM20)."""

from datetime import UTC, date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BaseModel, SoftDeleteBaseModel


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Startup(SoftDeleteBaseModel):
    """Incubated or applicant startup record (P98, P104)."""

    __tablename__ = "startups"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('pre_incubation', 'core_incubation', 'scale_up')",
            name="valid_startup_stage",
        ),
        CheckConstraint(
            "status IN ('applied', 'active', 'graduated', 'rejected')",
            name="valid_startup_status",
        ),
    )

    slug: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(220), nullable=False)
    vertical: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    stage: Mapped[str] = mapped_column(
        String(30), default="pre_incubation", nullable=False, index=True
    )
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    website_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(20), default="applied", nullable=False, index=True)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    founders: Mapped[list["Founder"]] = relationship(
        back_populates="startup", cascade="all, delete-orphan"
    )
    projects: Mapped[list["IncubatorProject"]] = relationship(
        back_populates="startup", cascade="all, delete-orphan"
    )


class Founder(BaseModel):
    """Founder profile linked to an incubator startup (P104)."""

    __tablename__ = "founders"

    startup_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("startups.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    role_title: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    linkedin_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    bio: Mapped[str] = mapped_column(Text, default="", nullable=False)

    startup: Mapped[Startup] = relationship(back_populates="founders")


class IncubatorProject(SoftDeleteBaseModel):
    """Innovation project with IP, funding, and commercialization tracking (P105–P106)."""

    __tablename__ = "incubator_projects"
    __table_args__ = (
        CheckConstraint(
            "status IN ('submitted', 'active', 'completed', 'on_hold')",
            name="valid_incubator_project_status",
        ),
    )

    startup_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("startups.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ip_status: Mapped[str] = mapped_column(
        String(120), default="Pending Assessment", nullable=False
    )
    funding_info: Mapped[str] = mapped_column(Text, default="", nullable=False)
    commercialization_stage: Mapped[str] = mapped_column(
        String(120), default="Concept / Lab Validation", nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), default="submitted", nullable=False, index=True)

    startup: Mapped[Startup] = relationship(back_populates="projects")
    milestones: Mapped[list["Milestone"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    mentor_assignments: Mapped[list["MentorAssignment"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Mentor(BaseModel):
    """Incubator mentor / advisory expert (P103, ADM20)."""

    __tablename__ = "mentors"

    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    expertise: Mapped[str] = mapped_column(String(220), default="", nullable=False)
    vertical: Mapped[str] = mapped_column(String(80), default="", nullable=False, index=True)
    affiliation: Mapped[str] = mapped_column(String(220), default="", nullable=False)
    bio: Mapped[str] = mapped_column(Text, default="", nullable=False)
    photo_file_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("files.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    assignments: Mapped[list["MentorAssignment"]] = relationship(
        back_populates="mentor", cascade="all, delete-orphan"
    )


class MentorAssignment(Base):
    """Many-to-many assignment linking mentors to incubator projects."""

    __tablename__ = "mentor_assignments"

    project_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incubator_projects.id", ondelete="CASCADE"),
        primary_key=True,
    )
    mentor_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("mentors.id", ondelete="CASCADE"),
        primary_key=True,
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    project: Mapped[IncubatorProject] = relationship(back_populates="mentor_assignments")
    mentor: Mapped[Mentor] = relationship(back_populates="assignments")


class Milestone(BaseModel):
    """Deliverable milestone for an incubator project (P106, ADM20)."""

    __tablename__ = "milestones"
    __table_args__ = (
        CheckConstraint(
            "progress_pct >= 0 AND progress_pct <= 100",
            name="valid_milestone_progress_pct",
        ),
        CheckConstraint(
            "status IN ('pending', 'in_progress', 'completed')",
            name="valid_milestone_status",
        ),
    )

    project_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incubator_projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    project: Mapped[IncubatorProject] = relationship(back_populates="milestones")
