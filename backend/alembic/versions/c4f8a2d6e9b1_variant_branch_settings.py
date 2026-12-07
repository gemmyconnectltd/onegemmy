"""Variants get branch prices and availability: inventory_variant_branch_settings

Revision ID: c4f8a2d6e9b1
Revises: b8e2d4f6a1c3

One row per variant and branch, only while that branch differs from the variant's own price or does not sell it (the same
"store only differences" rule as inventory_product_branch_settings). No existing data changes: every variant keeps selling
at its own price in every branch until someone sets a branch price or switches it off there.
Rollback: `alembic downgrade b8e2d4f6a1c3` drops the table (variant branch prices and availability are lost; products are untouched).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "c4f8a2d6e9b1"
down_revision: str | None = "b8e2d4f6a1c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "inventory_variant_branch_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("variant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inventory_product_variants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("price", sa.Numeric(12, 2), nullable=True),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "variant_id", "branch_id", name="uq_variant_branch_setting"),
    )
    op.create_index("ix_variant_branch_settings_tenant_branch", "inventory_variant_branch_settings", ["tenant_id", "branch_id"])
    op.create_index("ix_inventory_variant_branch_settings_tenant_id", "inventory_variant_branch_settings", ["tenant_id"])
    op.create_index("ix_inventory_variant_branch_settings_product_id", "inventory_variant_branch_settings", ["product_id"])


def downgrade() -> None:
    op.drop_table("inventory_variant_branch_settings")
