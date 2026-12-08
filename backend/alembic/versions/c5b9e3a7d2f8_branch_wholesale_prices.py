"""Branch wholesale prices: a branch can sell a product or variant at its own wholesale price

Revision ID: c5b9e3a7d2f8
Revises: a2e6c8f4d1b9

Adds wholesale_price to the product and variant branch settings. Empty everywhere: every branch keeps the product's own
wholesale price until someone sets one. Rollback: `alembic downgrade a2e6c8f4d1b9` drops the two columns.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c5b9e3a7d2f8"
down_revision: str | None = "a2e6c8f4d1b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table in ("inventory_product_branch_settings", "inventory_variant_branch_settings"):
        op.add_column(table, sa.Column("wholesale_price", sa.Numeric(12, 2), nullable=True))


def downgrade() -> None:
    for table in ("inventory_variant_branch_settings", "inventory_product_branch_settings"):
        op.drop_column(table, "wholesale_price")
