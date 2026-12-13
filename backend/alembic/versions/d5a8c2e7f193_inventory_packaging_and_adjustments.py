"""Inventory: several packages per product with their own prices, selling and buying by the package, stock adjustment documents

Revision ID: d5a8c2e7f193
Revises: c3d7e1f9a4b2

- inventory_product_packaging: each product's packages (Carton = 6 pieces, Bundle = 30 kg), barcode and exact package prices.
  Every product that already had a package size (purchase unit + conversion factor) gets it as its first, default package, with
  the wholesale price and minimum it had (they were already per package). Nothing else about the product changes.
- sales_order_items / purchase_items: what a line was sold or bought in (package, size, package quantity, package price), as a
  snapshot. Existing lines stay NULL (they were in the base unit, or in the purchase unit recorded by stock_factor).
- inventory_stock_adjustments: adjustment documents with reason, evidence and approval.
Rollback: `alembic downgrade c3d7e1f9a4b2` (drops the new tables and columns; product package sizes stay on the product).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = 'd5a8c2e7f193'
down_revision: str | None = 'c3d7e1f9a4b2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "inventory_product_packaging",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", UUID, sa.ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("unit_id", UUID, sa.ForeignKey("inventory_units.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("units_per_package", sa.Numeric(14, 3), nullable=False),
        sa.Column("barcode", sa.String(100), nullable=True),
        sa.Column("retail_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("wholesale_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("wholesale_min_qty", sa.Numeric(14, 3), nullable=True),
        sa.Column("is_purchase_default", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("can_sell", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("can_purchase", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("units_per_package > 0", name="ck_inventory_product_packaging_size"),
    )
    op.create_index("ix_inventory_product_packaging_tenant_id", "inventory_product_packaging", ["tenant_id"])
    op.create_index("ix_inventory_product_packaging_product", "inventory_product_packaging", ["product_id"])
    op.execute("CREATE UNIQUE INDEX uq_inventory_product_packaging_name ON inventory_product_packaging (product_id, lower(btrim(name))) WHERE is_active")
    op.execute("CREATE UNIQUE INDEX uq_inventory_product_packaging_barcode ON inventory_product_packaging (tenant_id, barcode) "
               "WHERE is_active AND barcode IS NOT NULL")

    op.create_table(
        "inventory_stock_adjustments",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.String(30), nullable=False),
        sa.Column("product_id", UUID, sa.ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("variant_id", UUID, sa.ForeignKey("inventory_product_variants.id", ondelete="CASCADE"), nullable=True),
        sa.Column("product_name", sa.String(255), nullable=False),
        sa.Column("warehouse_id", UUID, sa.ForeignKey("inventory_warehouses.id", ondelete="SET NULL"), nullable=True),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("packaging_id", UUID, sa.ForeignKey("inventory_product_packaging.id", ondelete="SET NULL"), nullable=True),
        sa.Column("unit_name", sa.String(100), nullable=True),
        sa.Column("units_per_package", sa.Numeric(14, 3), nullable=True),
        sa.Column("package_quantity", sa.Numeric(14, 3), nullable=True),
        sa.Column("reason", sa.String(30), nullable=False),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column("attachment_url", sa.String(500), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("stock_before", sa.Numeric(14, 3), nullable=True),
        sa.Column("stock_after", sa.Numeric(14, 3), nullable=True),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=True),
        sa.Column("value", sa.Numeric(14, 2), nullable=True),
        sa.Column("approval_request_id", UUID, nullable=True),
        sa.Column("requested_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("requested_by_name", sa.String(255), nullable=True),
        sa.Column("decided_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_by_name", sa.String(255), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text, nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_inventory_stock_adjustments_quantity"),
        sa.CheckConstraint("direction IN ('increase', 'decrease')", name="ck_inventory_stock_adjustments_direction"),
    )
    op.create_index("ix_inventory_stock_adjustments_tenant_id", "inventory_stock_adjustments", ["tenant_id"])
    op.create_index("uq_inventory_stock_adjustments_number", "inventory_stock_adjustments", ["tenant_id", "number"], unique=True)
    op.create_index("ix_inventory_stock_adjustments_tenant_status", "inventory_stock_adjustments", ["tenant_id", "status", "created_at"])
    op.create_index("ix_inventory_stock_adjustments_product", "inventory_stock_adjustments", ["product_id"])

    for column in (sa.Column("packaging_id", UUID, nullable=True), sa.Column("unit_name", sa.String(100), nullable=True),
                   sa.Column("units_per_package", sa.Numeric(14, 3), nullable=True), sa.Column("package_quantity", sa.Numeric(12, 3), nullable=True),
                   sa.Column("package_price", sa.Numeric(12, 2), nullable=True)):
        op.add_column("sales_order_items", column)
    op.add_column("purchase_items", sa.Column("packaging_id", UUID, nullable=True))
    op.add_column("purchase_items", sa.Column("unit_name", sa.String(100), nullable=True))

    # Each product's existing package size becomes its first package (default for purchases), keeping its wholesale terms.
    op.execute("""
        INSERT INTO inventory_product_packaging (id, tenant_id, product_id, unit_id, name, units_per_package, wholesale_price,
                                                 wholesale_min_qty, is_purchase_default, sort_order)
        SELECT gen_random_uuid(), p.tenant_id, p.id, p.purchase_unit_id, COALESCE(NULLIF(btrim(u.name), ''), 'Package'), p.conversion_factor,
               p.wholesale_price, p.wholesale_min_qty, true, 1
        FROM inventory_products p LEFT JOIN inventory_units u ON u.id = p.purchase_unit_id
        WHERE p.conversion_factor IS NOT NULL AND p.conversion_factor > 0 AND p.conversion_factor <> 1
    """)


def downgrade() -> None:
    op.drop_column("purchase_items", "unit_name")
    op.drop_column("purchase_items", "packaging_id")
    for name in ("package_price", "package_quantity", "units_per_package", "unit_name", "packaging_id"):
        op.drop_column("sales_order_items", name)
    op.drop_table("inventory_stock_adjustments")
    op.drop_table("inventory_product_packaging")
