"""Stock locations get a kind: warehouse, store or storage. Existing ones stay warehouses, so sales keep taking stock where they do today.

Revision ID: d4f8b2a6c1e3
Revises: c3e7a9d1f5b2
"""
import sqlalchemy as sa

from alembic import op

revision = "d4f8b2a6c1e3"
down_revision = "c3e7a9d1f5b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inventory_warehouses", sa.Column("kind", sa.String(20), nullable=False, server_default="warehouse"))
    op.create_check_constraint("ck_inventory_warehouses_kind", "inventory_warehouses", "kind IN ('warehouse', 'store', 'storage')")


def downgrade() -> None:
    op.drop_constraint("ck_inventory_warehouses_kind", "inventory_warehouses", type_="check")
    op.drop_column("inventory_warehouses", "kind")
