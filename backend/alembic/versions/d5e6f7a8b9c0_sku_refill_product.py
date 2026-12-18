"""A product sold full in a container may also be sold as a refill into the customer's own container: the refill is its own
product (own price, recipe, stock and quality release) and product details point to it. Optional; empty for every existing row.

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "d5e6f7a8b9c0"
down_revision = "c4d5e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("manufacturing_sku_profiles", sa.Column("refill_product_id", UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_manufacturing_sku_refill_product", "manufacturing_sku_profiles", "inventory_products",
                          ["refill_product_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_manufacturing_sku_refill_product", "manufacturing_sku_profiles", type_="foreignkey")
    op.drop_column("manufacturing_sku_profiles", "refill_product_id")
