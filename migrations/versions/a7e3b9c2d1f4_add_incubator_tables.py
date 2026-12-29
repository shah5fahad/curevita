"""add_incubator_tables

Revision ID: a7e3b9c2d1f4
Revises: 9c4d2e1f8a3b
Create Date: 2026-12-24 18:32:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7e3b9c2d1f4"
down_revision: str | None = "9c4d2e1f8a3b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "startups",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("slug", sa.String(length=180), nullable=False),
        sa.Column("name", sa.String(length=220), nullable=False),
        sa.Column("vertical", sa.String(length=80), nullable=False),
        sa.Column("stage", sa.String(length=30), nullable=False, server_default="pre_incubation"),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("website_url", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="applied"),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "stage IN ('pre_incubation', 'core_incubation', 'scale_up')",
            name=op.f("ck_startups_valid_startup_stage"),
        ),
        sa.CheckConstraint(
            "status IN ('applied', 'active', 'graduated', 'rejected')",
            name=op.f("ck_startups_valid_startup_status"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_startups_user_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_startups")),
        sa.UniqueConstraint("slug", name=op.f("uq_startups_slug")),
    )
    with op.batch_alter_table("startups", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_startups_slug"), ["slug"], unique=True)
        batch_op.create_index(batch_op.f("ix_startups_vertical"), ["vertical"], unique=False)
        batch_op.create_index(batch_op.f("ix_startups_stage"), ["stage"], unique=False)
        batch_op.create_index(batch_op.f("ix_startups_user_id"), ["user_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_startups_status"), ["status"], unique=False)
        batch_op.create_index(batch_op.f("ix_startups_is_public"), ["is_public"], unique=False)

    op.create_table(
        "founders",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("startup_id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("role_title", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("email", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("linkedin_url", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("bio", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["startup_id"],
            ["startups.id"],
            name=op.f("fk_founders_startup_id_startups"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_founders")),
    )
    with op.batch_alter_table("founders", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_founders_startup_id"), ["startup_id"], unique=False)

    op.create_table(
        "incubator_projects",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("startup_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "ip_status",
            sa.String(length=120),
            nullable=False,
            server_default="Pending Assessment",
        ),
        sa.Column("funding_info", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "commercialization_stage",
            sa.String(length=120),
            nullable=False,
            server_default="Concept / Lab Validation",
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="submitted"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('submitted', 'active', 'completed', 'on_hold')",
            name=op.f("ck_incubator_projects_valid_incubator_project_status"),
        ),
        sa.ForeignKeyConstraint(
            ["startup_id"],
            ["startups.id"],
            name=op.f("fk_incubator_projects_startup_id_startups"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incubator_projects")),
    )
    with op.batch_alter_table("incubator_projects", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_incubator_projects_startup_id"), ["startup_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_incubator_projects_status"), ["status"], unique=False)

    op.create_table(
        "mentors",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("expertise", sa.String(length=220), nullable=False, server_default=""),
        sa.Column("vertical", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("affiliation", sa.String(length=220), nullable=False, server_default=""),
        sa.Column("bio", sa.Text(), nullable=False, server_default=""),
        sa.Column("photo_file_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["photo_file_id"],
            ["files.id"],
            name=op.f("fk_mentors_photo_file_id_files"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mentors")),
    )
    with op.batch_alter_table("mentors", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_mentors_vertical"), ["vertical"], unique=False)
        batch_op.create_index(batch_op.f("ix_mentors_is_active"), ["is_active"], unique=False)

    op.create_table(
        "mentor_assignments",
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("mentor_id", sa.Integer(), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["mentor_id"],
            ["mentors.id"],
            name=op.f("fk_mentor_assignments_mentor_id_mentors"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["incubator_projects.id"],
            name=op.f("fk_mentor_assignments_project_id_incubator_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("project_id", "mentor_id", name=op.f("pk_mentor_assignments")),
    )

    op.create_table(
        "milestones",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("progress_pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "progress_pct >= 0 AND progress_pct <= 100",
            name=op.f("ck_milestones_valid_milestone_progress_pct"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'in_progress', 'completed')",
            name=op.f("ck_milestones_valid_milestone_status"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["incubator_projects.id"],
            name=op.f("fk_milestones_project_id_incubator_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_milestones")),
    )
    with op.batch_alter_table("milestones", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_milestones_project_id"), ["project_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_milestones_status"), ["status"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("milestones", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_milestones_status"))
        batch_op.drop_index(batch_op.f("ix_milestones_project_id"))
    op.drop_table("milestones")
    op.drop_table("mentor_assignments")
    with op.batch_alter_table("mentors", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_mentors_is_active"))
        batch_op.drop_index(batch_op.f("ix_mentors_vertical"))
    op.drop_table("mentors")
    with op.batch_alter_table("incubator_projects", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_incubator_projects_status"))
        batch_op.drop_index(batch_op.f("ix_incubator_projects_startup_id"))
    op.drop_table("incubator_projects")
    with op.batch_alter_table("founders", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_founders_startup_id"))
    op.drop_table("founders")
    with op.batch_alter_table("startups", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_startups_is_public"))
        batch_op.drop_index(batch_op.f("ix_startups_status"))
        batch_op.drop_index(batch_op.f("ix_startups_user_id"))
        batch_op.drop_index(batch_op.f("ix_startups_stage"))
        batch_op.drop_index(batch_op.f("ix_startups_vertical"))
        batch_op.drop_index(batch_op.f("ix_startups_slug"))
    op.drop_table("startups")
