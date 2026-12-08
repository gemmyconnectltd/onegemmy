"""Wholesale channel: wholesale price and minimum quantity on products and variants, and the channel on each sale

Revision ID: f9c3a7e1b5d2
Revises: e8b2c5d7f3a6

Nothing changes for existing data: no product has a wholesale price until one is set, and every existing sale is "retail".
Rollback: `alembic downgrade e8b2c5d7f3a6` drops the new columns.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f9c3a7e1b5d2"
down_revision: str | None = "e8b2c5d7f3a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table in ("inventory_products", "inventory_product_variants"):
        op.add_column(table, sa.Column("wholesale_price", sa.Numeric(12, 2), nullable=True))
        op.add_column(table, sa.Column("wholesale_min_qty", sa.Numeric(14, 3), nullable=True))
    op.add_column("sales_orders", sa.Column("sales_channel", sa.String(12), nullable=False, server_default="retail"))


def downgrade() -> None:
    op.drop_column("sales_orders", "sales_channel")
    for table in ("inventory_product_variants", "inventory_products"):
        op.drop_column(table, "wholesale_min_qty")
        op.drop_column(table, "wholesale_price")
