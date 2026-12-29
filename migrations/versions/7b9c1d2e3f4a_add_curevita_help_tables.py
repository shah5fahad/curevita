"""add_curevita_help_tables

Revision ID: 7b9c1d2e3f4a
Revises: 36647fd0363f
Create Date: 2026-12-24 17:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7b9c1d2e3f4a"
down_revision: str | None = "36647fd0363f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "opportunities",
        sa.Column("opportunity_type", sa.String(length=30), nullable=False),
        sa.Column("slug", sa.String(length=180), nullable=False),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("organization", sa.String(length=200), nullable=False),
        sa.Column("location", sa.String(length=150), nullable=False),
        sa.Column("closing_date", sa.Date(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("details_html", sa.Text(), nullable=False),
        sa.Column("apply_url", sa.String(length=500), nullable=False),
        sa.Column("is_featured", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "opportunity_type IN ('job', 'research', 'fellowship', 'internship', "
            "'walk_in', 'phd_admission')",
            name=op.f("ck_opportunities_valid_opportunity_type"),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'expired')",
            name=op.f("ck_opportunities_valid_opportunity_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_opportunities")),
        sa.UniqueConstraint("slug", name=op.f("uq_opportunities_slug")),
    )
    op.create_index(op.f("ix_opportunities_closing_date"), "opportunities", ["closing_date"])
    op.create_index(
        op.f("ix_opportunities_opportunity_type"), "opportunities", ["opportunity_type"]
    )
    op.create_index(op.f("ix_opportunities_slug"), "opportunities", ["slug"], unique=True)
    op.create_index(op.f("ix_opportunities_status"), "opportunities", ["status"])
    op.create_index(op.f("ix_opportunities_deleted_at"), "opportunities", ["deleted_at"])

    op.create_table(
        "institutions",
        sa.Column("slug", sa.String(length=180), nullable=False),
        sa.Column("name", sa.String(length=220), nullable=False),
        sa.Column("institution_type", sa.String(length=60), nullable=False),
        sa.Column("state", sa.String(length=100), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("website_url", sa.String(length=500), nullable=False),
        sa.Column("contact_email", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("logo_file_id", sa.Integer(), nullable=True),
        sa.Column("submitted_by", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name=op.f("ck_institutions_valid_institution_status"),
        ),
        sa.ForeignKeyConstraint(
            ["logo_file_id"],
            ["files.id"],
            name=op.f("fk_institutions_logo_file_id_files"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["submitted_by"],
            ["users.id"],
            name=op.f("fk_institutions_submitted_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_institutions")),
        sa.UniqueConstraint("slug", name=op.f("uq_institutions_slug")),
    )
    op.create_index(op.f("ix_institutions_institution_type"), "institutions", ["institution_type"])
    op.create_index(op.f("ix_institutions_slug"), "institutions", ["slug"], unique=True)
    op.create_index(op.f("ix_institutions_state"), "institutions", ["state"])
    op.create_index(op.f("ix_institutions_status"), "institutions", ["status"])
    op.create_index(op.f("ix_institutions_submitted_by"), "institutions", ["submitted_by"])
    op.create_index(op.f("ix_institutions_deleted_at"), "institutions", ["deleted_at"])

    op.create_table(
        "membership_plans",
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("tagline", sa.String(length=255), nullable=False),
        sa.Column("price_amount", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("currency", sa.String(length=10), nullable=False),
        sa.Column("duration_text", sa.String(length=80), nullable=False),
        sa.Column("benefits_json", sa.JSON(), nullable=False),
        sa.Column("is_featured", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_membership_plans")),
        sa.UniqueConstraint("slug", name=op.f("uq_membership_plans_slug")),
    )
    op.create_index(op.f("ix_membership_plans_is_active"), "membership_plans", ["is_active"])
    op.create_index(op.f("ix_membership_plans_slug"), "membership_plans", ["slug"], unique=True)

    op.create_table(
        "advertisement_enquiries",
        sa.Column("reference_no", sa.String(length=40), nullable=False),
        sa.Column("organization", sa.String(length=200), nullable=False),
        sa.Column("contact_name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=30), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('new', 'in_progress', 'quoted', 'resolved', 'closed')",
            name=op.f("ck_advertisement_enquiries_valid_ad_enquiry_status"),
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["membership_plans.id"],
            name=op.f("fk_advertisement_enquiries_plan_id_membership_plans"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_advertisement_enquiries")),
        sa.UniqueConstraint("reference_no", name=op.f("uq_advertisement_enquiries_reference_no")),
    )
    op.create_index(op.f("ix_advertisement_enquiries_email"), "advertisement_enquiries", ["email"])
    op.create_index(
        op.f("ix_advertisement_enquiries_plan_id"), "advertisement_enquiries", ["plan_id"]
    )
    op.create_index(
        op.f("ix_advertisement_enquiries_reference_no"),
        "advertisement_enquiries",
        ["reference_no"],
        unique=True,
    )
    op.create_index(
        op.f("ix_advertisement_enquiries_status"), "advertisement_enquiries", ["status"]
    )


def downgrade() -> None:
    op.drop_table("advertisement_enquiries")
    op.drop_table("membership_plans")
    op.drop_table("institutions")
    op.drop_table("opportunities")
