"""add_earn_affiliate_tables

Revision ID: b2c4d6e8f0a1
Revises: a7e3b9c2d1f4
Create Date: 2026-12-24 18:47:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b2c4d6e8f0a1"
down_revision: str | None = "a7e3b9c2d1f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "affiliates",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("program_type", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("approved_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "program_type IN ('faculty', 'research_scholars', 'student_ambassador', "
            "'campus_mobilizer', 'content_creator')",
            name=op.f("ck_affiliates_valid_affiliate_program_type"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'suspended')",
            name=op.f("ck_affiliates_valid_affiliate_status"),
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"],
            ["users.id"],
            name=op.f("fk_affiliates_approved_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_affiliates_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_affiliates")),
        sa.UniqueConstraint("user_id", "program_type", name="uq_affiliates_user_program"),
    )
    with op.batch_alter_table("affiliates", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_affiliates_user_id"), ["user_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_affiliates_program_type"), ["program_type"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_affiliates_status"), ["status"], unique=False)

    op.create_table(
        "referral_codes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("affiliate_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column(
            "commission_pct", sa.Numeric(precision=5, scale=2), nullable=False, server_default="10"
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "commission_pct >= 0 AND commission_pct <= 100",
            name=op.f("ck_referral_codes_valid_commission_pct"),
        ),
        sa.ForeignKeyConstraint(
            ["affiliate_id"],
            ["affiliates.id"],
            name=op.f("fk_referral_codes_affiliate_id_affiliates"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_referral_codes")),
        sa.UniqueConstraint("code", name=op.f("uq_referral_codes_code")),
    )
    with op.batch_alter_table("referral_codes", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_referral_codes_affiliate_id"), ["affiliate_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_referral_codes_code"), ["code"], unique=True)
        batch_op.create_index(
            batch_op.f("ix_referral_codes_is_active"), ["is_active"], unique=False
        )

    op.create_table(
        "payout_requests",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("affiliate_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=10), nullable=False, server_default="INR"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("reference_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("processed_by", sa.Integer(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payout_requests_valid_payout_amount")),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'paid', 'rejected')",
            name=op.f("ck_payout_requests_valid_payout_status"),
        ),
        sa.ForeignKeyConstraint(
            ["affiliate_id"],
            ["affiliates.id"],
            name=op.f("fk_payout_requests_affiliate_id_affiliates"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["processed_by"],
            ["users.id"],
            name=op.f("fk_payout_requests_processed_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payout_requests")),
    )
    with op.batch_alter_table("payout_requests", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_payout_requests_affiliate_id"), ["affiliate_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_payout_requests_status"), ["status"], unique=False)

    op.create_table(
        "referrals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("referral_code_id", sa.Integer(), nullable=False),
        sa.Column("referred_user_id", sa.Integer(), nullable=True),
        sa.Column(
            "entity_type", sa.String(length=40), nullable=False, server_default="payment_record"
        ),
        sa.Column("entity_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payment_record_id", sa.Integer(), nullable=True),
        sa.Column("attributed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["payment_record_id"],
            ["payment_records.id"],
            name=op.f("fk_referrals_payment_record_id_payment_records"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["referral_code_id"],
            ["referral_codes.id"],
            name=op.f("fk_referrals_referral_code_id_referral_codes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["referred_user_id"],
            ["users.id"],
            name=op.f("fk_referrals_referred_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_referrals")),
    )
    with op.batch_alter_table("referrals", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_referrals_referral_code_id"), ["referral_code_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_referrals_referred_user_id"), ["referred_user_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_referrals_payment_record_id"), ["payment_record_id"], unique=False
        )

    op.create_table(
        "commissions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("referral_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=10), nullable=False, server_default="INR"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="accrued"),
        sa.Column("payout_request_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('accrued', 'approved', 'paid', 'void')",
            name=op.f("ck_commissions_valid_commission_status"),
        ),
        sa.ForeignKeyConstraint(
            ["payout_request_id"],
            ["payout_requests.id"],
            name=op.f("fk_commissions_payout_request_id_payout_requests"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["referral_id"],
            ["referrals.id"],
            name=op.f("fk_commissions_referral_id_referrals"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_commissions")),
        sa.UniqueConstraint("referral_id", name=op.f("uq_commissions_referral_id")),
    )
    with op.batch_alter_table("commissions", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_commissions_referral_id"), ["referral_id"], unique=True
        )
        batch_op.create_index(batch_op.f("ix_commissions_status"), ["status"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_commissions_payout_request_id"), ["payout_request_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("commissions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_commissions_payout_request_id"))
        batch_op.drop_index(batch_op.f("ix_commissions_status"))
        batch_op.drop_index(batch_op.f("ix_commissions_referral_id"))
    op.drop_table("commissions")

    with op.batch_alter_table("referrals", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_referrals_payment_record_id"))
        batch_op.drop_index(batch_op.f("ix_referrals_referred_user_id"))
        batch_op.drop_index(batch_op.f("ix_referrals_referral_code_id"))
    op.drop_table("referrals")

    with op.batch_alter_table("payout_requests", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_payout_requests_status"))
        batch_op.drop_index(batch_op.f("ix_payout_requests_affiliate_id"))
    op.drop_table("payout_requests")

    with op.batch_alter_table("referral_codes", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_referral_codes_is_active"))
        batch_op.drop_index(batch_op.f("ix_referral_codes_code"))
        batch_op.drop_index(batch_op.f("ix_referral_codes_affiliate_id"))
    op.drop_table("referral_codes")

    with op.batch_alter_table("affiliates", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_affiliates_status"))
        batch_op.drop_index(batch_op.f("ix_affiliates_program_type"))
        batch_op.drop_index(batch_op.f("ix_affiliates_user_id"))
    op.drop_table("affiliates")
