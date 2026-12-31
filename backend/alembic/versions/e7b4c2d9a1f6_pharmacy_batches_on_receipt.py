"""Pharmacies receive medicine by batch: products can track expiry, and a supplier's batch number may repeat per product and branch

Revision ID: e7b4c2d9a1f6
Revises: d2e8a4c6f1b3
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e7b4c2d9a1f6"
down_revision: str | None = "d2e8a4c6f1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NONE = "'00000000-0000-0000-0000-000000000000'::uuid"


def upgrade() -> None:
    op.add_column("inventory_products", sa.Column("tracks_expiry", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("inventory_batches", sa.Column("is_lot", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    # Every medicine a pharmacy already sells tracks expiry from now on; it can be switched off per product.
    op.execute("""UPDATE inventory_products p SET tracks_expiry = true FROM tenants t
                  WHERE t.id = p.tenant_id AND t.industry = 'Pharmacy' AND p.item_type = 'finished_good' AND NOT p.tracks_serials""")
    op.drop_index("uq_inventory_batches_tenant_number", table_name="inventory_batches")
    op.create_index("uq_inventory_batches_tenant_number", "inventory_batches", ["tenant_id", "batch_number"], unique=True,
                    postgresql_where=sa.text("NOT is_lot"))
    op.execute(f"""CREATE UNIQUE INDEX uq_inventory_batches_lot ON inventory_batches
                   (tenant_id, product_id, coalesce(variant_id, {NONE}), coalesce(branch_id, {NONE}), lower(batch_number)) WHERE is_lot""")


def downgrade() -> None:
    # Fails, changing nothing, if two lots share a number by then: those rows can't exist under the old rule.
    op.drop_index("uq_inventory_batches_lot", table_name="inventory_batches")
    op.drop_index("uq_inventory_batches_tenant_number", table_name="inventory_batches")
    op.create_index("uq_inventory_batches_tenant_number", "inventory_batches", ["tenant_id", "batch_number"], unique=True)
    op.drop_column("inventory_batches", "is_lot")
    op.drop_column("inventory_products", "tracks_expiry")
