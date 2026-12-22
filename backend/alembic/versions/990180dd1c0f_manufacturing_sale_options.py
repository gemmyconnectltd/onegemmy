"""Manufacturing sale options: one manufactured product sold several ways (Refill, New container), each with its own price and the
packaging taken at the sale. Additive only: two new tables and five nullable columns on sale lines. Nothing existing is changed.

Revision ID: 990180dd1c0f
Revises: e6f7a8b9c0d1
"""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "990180dd1c0f"
down_revision = "e6f7a8b9c0d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "manufacturing_sale_options",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("product_id", UUID(as_uuid=True), sa.ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_mfg_sale_options_product", "manufacturing_sale_options", ["tenant_id", "product_id"])
    op.create_table(
        "manufacturing_sale_option_materials",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("option_id", UUID(as_uuid=True), sa.ForeignKey("manufacturing_sale_options.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("material_id", UUID(as_uuid=True), sa.ForeignKey("inventory_products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.add_column("sales_order_items", sa.Column("sale_option_id", UUID(as_uuid=True), nullable=True))
    op.add_column("sales_order_items", sa.Column("sale_option_name", sa.String(120), nullable=True))
    op.add_column("sales_order_items", sa.Column("sale_option_kind", sa.String(20), nullable=True))
    op.add_column("sales_order_items", sa.Column("sale_option_materials", sa.JSON(), nullable=True))
    op.add_column("sales_order_items", sa.Column("materials_cost_at_sale", sa.Numeric(12, 2), nullable=True))


def downgrade() -> None:
    for column in ("materials_cost_at_sale", "sale_option_materials", "sale_option_kind", "sale_option_name", "sale_option_id"):
        op.drop_column("sales_order_items", column)
    op.drop_table("manufacturing_sale_option_materials")
    op.drop_index("ix_mfg_sale_options_product", table_name="manufacturing_sale_options")
    op.drop_table("manufacturing_sale_options")
