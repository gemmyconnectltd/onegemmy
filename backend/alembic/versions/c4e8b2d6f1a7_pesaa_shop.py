"""Pesaa Shop: shop settings, customer accounts and addresses, login codes, shop order details; 'sell online' and 'featured' on products

Revision ID: c4e8b2d6f1a7
Revises: b7d3f9a1c2e4

Additive only: five new tables and two product columns (every existing product stays sellable online and not featured). No existing
row is changed. Rollback: `alembic downgrade b7d3f9a1c2e4` drops them.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision: str = "c4e8b2d6f1a7"
down_revision: str | None = "b7d3f9a1c2e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _times() -> list[sa.Column]:
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def upgrade() -> None:
    op.add_column("inventory_products", sa.Column("sell_online", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("inventory_products", sa.Column("featured_online", sa.Boolean(), nullable=False, server_default=sa.false()))

    op.create_table(
        "shop_settings",
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("is_visible", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("banner_title", sa.String(120), nullable=True),
        sa.Column("banner_text", sa.String(300), nullable=True),
        sa.Column("contact_phone", sa.String(50), nullable=True),
        sa.Column("contact_email", sa.String(255), nullable=True),
        sa.Column("contact_address", sa.String(500), nullable=True),
        sa.Column("delivery_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("delivery_fee", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("delivery_note", sa.String(300), nullable=True),
        sa.Column("pickup_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("pickup_branch_id", UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("pickup_note", sa.String(300), nullable=True),
        sa.Column("policies", sa.Text(), nullable=True),
        sa.Column("updated_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_times(),
    )

    op.create_table(
        "shop_customer_accounts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_id", UUID(as_uuid=True), sa.ForeignKey("sales_customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(30), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("password_hash", sa.String(255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        *_times(),
        sa.UniqueConstraint("tenant_id", "phone", name="uq_shop_customer_phone"),
    )
    op.create_index("uq_shop_customer_email", "shop_customer_accounts", ["tenant_id", sa.text("lower(email)")], unique=True,
                    postgresql_where=sa.text("email IS NOT NULL"))

    op.create_table(
        "shop_customer_addresses",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", UUID(as_uuid=True), sa.ForeignKey("shop_customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("label", sa.String(60), nullable=True),
        sa.Column("address", sa.String(300), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("instructions", sa.String(500), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        *_times(),
    )

    op.create_table(
        "shop_login_codes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("phone", sa.String(30), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_shop_login_codes_tenant_phone", "shop_login_codes", ["tenant_id", "phone"])

    op.create_table(
        "shop_orders",
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("sales_orders.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", UUID(as_uuid=True), sa.ForeignKey("shop_customer_accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("contact_name", sa.String(120), nullable=False),
        sa.Column("contact_phone", sa.String(30), nullable=False),
        sa.Column("contact_email", sa.String(255), nullable=True),
        sa.Column("address", sa.String(300), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("instructions", sa.String(500), nullable=True),
        sa.Column("pickup_branch_id", UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("delivery_fee", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_shop_orders_tenant_account", "shop_orders", ["tenant_id", "account_id"])


def downgrade() -> None:
    op.drop_index("ix_shop_orders_tenant_account", table_name="shop_orders")
    op.drop_table("shop_orders")
    op.drop_index("ix_shop_login_codes_tenant_phone", table_name="shop_login_codes")
    op.drop_table("shop_login_codes")
    op.drop_table("shop_customer_addresses")
    op.drop_index("uq_shop_customer_email", table_name="shop_customer_accounts")
    op.drop_table("shop_customer_accounts")
    op.drop_table("shop_settings")
    op.drop_column("inventory_products", "featured_online")
    op.drop_column("inventory_products", "sell_online")
