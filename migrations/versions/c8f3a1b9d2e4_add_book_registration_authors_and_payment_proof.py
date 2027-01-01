"""add_book_registration_authors_and_payment_proof

Revision ID: c8f3a1b9d2e4
Revises: b2c4d6e8f0a1
Create Date: 2026-12-31 12:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c8f3a1b9d2e4"
down_revision: str | None = "b2c4d6e8f0a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("book_registrations", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("authors_json", sa.JSON(), nullable=False, server_default="[]")
        )
        batch_op.add_column(sa.Column("proposal_file_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("payment_proof_file_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            batch_op.f("fk_book_registrations_proposal_file_id_files"),
            "files",
            ["proposal_file_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            batch_op.f("fk_book_registrations_payment_proof_file_id_files"),
            "files",
            ["payment_proof_file_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("book_registrations", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("fk_book_registrations_payment_proof_file_id_files"),
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            batch_op.f("fk_book_registrations_proposal_file_id_files"),
            type_="foreignkey",
        )
        batch_op.drop_column("payment_proof_file_id")
        batch_op.drop_column("proposal_file_id")
        batch_op.drop_column("authors_json")
