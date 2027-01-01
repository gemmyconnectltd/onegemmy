"""A patient's insurance card can be replaced: the old one is kept for its past sales, and the new one may have the same number

Revision ID: c6e2a8f4d1b9
Revises: a3d9e1f7c5b2
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c6e2a8f4d1b9"
down_revision: str | None = "a3d9e1f7c5b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KEY = ["tenant_id", "provider_id", "member_number"]


def upgrade() -> None:
    op.add_column("insurance_cards", sa.Column("replaced_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint("uq_insurance_cards_member", "insurance_cards", type_="unique")
    op.create_index("uq_insurance_cards_member", "insurance_cards", KEY, unique=True, postgresql_where=sa.text("replaced_at IS NULL"))


def downgrade() -> None:
    # Without replacements a number can be on one card only: the replaced ones that share theirs are told apart, never deleted.
    op.drop_index("uq_insurance_cards_member", table_name="insurance_cards")
    op.execute("UPDATE insurance_cards SET member_number = left(member_number, 66) || ' (old ' || left(id::text, 7) || ')' WHERE replaced_at IS NOT NULL")
    op.create_unique_constraint("uq_insurance_cards_member", "insurance_cards", KEY)
    op.drop_column("insurance_cards", "replaced_at")
