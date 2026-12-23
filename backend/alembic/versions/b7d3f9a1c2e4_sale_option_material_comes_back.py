"""A sale option's material may come back from the customer (an exchange: the empty bottle handed in for a full one)

Revision ID: b7d3f9a1c2e4
Revises: a1c4e7f20b93

Additive: one column, false for every existing material, so existing options and past sales are unchanged. Rollback:
`alembic downgrade a1c4e7f20b93` drops the column.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b7d3f9a1c2e4"
down_revision: str | None = "a1c4e7f20b93"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("manufacturing_sale_option_materials",
                  sa.Column("comes_back", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("manufacturing_sale_option_materials", "comes_back")
