"""Selling prices table (inventory_prices) with its audit trail, pricing:override, and the price source on sale lines.

Every price that exists today becomes a row with the same amount in minor units (no price changes): product, variant and
package defaults, and each branch's own loose prices (branch_id set). The legacy rule is kept: with a package size the
product's own wholesale price belongs to its package, not to the loose unit. Safe to rerun (ON CONFLICT DO NOTHING).

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
"""
import uuid

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None

SOURCES = [
    # (select producing tenant_id, product_id, variant_id, packaging_id, branch_id, mode, value, wholesale_min_qty)
    "SELECT p.tenant_id, p.id, NULL::uuid, NULL::uuid, NULL::uuid, 'retail', p.price, NULL::numeric FROM inventory_products p WHERE p.price IS NOT NULL",
    ("SELECT p.tenant_id, p.id, NULL::uuid, NULL::uuid, NULL::uuid, 'wholesale', p.wholesale_price, p.wholesale_min_qty FROM inventory_products p "
    "WHERE p.wholesale_price IS NOT NULL AND coalesce(p.conversion_factor, 1) = 1"),
    ("SELECT p.tenant_id, v.product_id, v.id, NULL::uuid, NULL::uuid, 'retail', v.price, NULL::numeric FROM inventory_product_variants v "
    "JOIN inventory_products p ON p.id = v.product_id WHERE v.price IS NOT NULL"),
    ("SELECT p.tenant_id, v.product_id, v.id, NULL::uuid, NULL::uuid, 'wholesale', v.wholesale_price, v.wholesale_min_qty FROM inventory_product_variants v "
    "JOIN inventory_products p ON p.id = v.product_id WHERE v.wholesale_price IS NOT NULL AND coalesce(p.conversion_factor, 1) = 1"),
    "SELECT k.tenant_id, k.product_id, NULL::uuid, k.id, NULL::uuid, 'retail', k.retail_price, NULL::numeric FROM inventory_product_packaging k WHERE k.retail_price IS NOT NULL",
    "SELECT k.tenant_id, k.product_id, NULL::uuid, k.id, NULL::uuid, 'wholesale', k.wholesale_price, k.wholesale_min_qty FROM inventory_product_packaging k WHERE k.wholesale_price IS NOT NULL",
    "SELECT s.tenant_id, s.product_id, NULL::uuid, NULL::uuid, s.branch_id, 'retail', s.price, NULL::numeric FROM inventory_product_branch_settings s WHERE s.price IS NOT NULL",
    ("SELECT s.tenant_id, s.product_id, NULL::uuid, NULL::uuid, s.branch_id, 'wholesale', s.wholesale_price, p.wholesale_min_qty FROM inventory_product_branch_settings s "
    "JOIN inventory_products p ON p.id = s.product_id WHERE s.wholesale_price IS NOT NULL AND coalesce(p.conversion_factor, 1) = 1"),
    "SELECT s.tenant_id, s.product_id, s.variant_id, NULL::uuid, s.branch_id, 'retail', s.price, NULL::numeric FROM inventory_variant_branch_settings s WHERE s.price IS NOT NULL",
    ("SELECT s.tenant_id, s.product_id, s.variant_id, NULL::uuid, s.branch_id, 'wholesale', s.wholesale_price, NULL::numeric FROM inventory_variant_branch_settings s "
    "JOIN inventory_products p ON p.id = s.product_id WHERE s.wholesale_price IS NOT NULL AND coalesce(p.conversion_factor, 1) = 1"),
]


def backfill(bind, tenant_ids=None) -> None:
    """Every existing price as a row: the same amounts, in each business's minor units. Rows already there are kept (so it can
    run again). Also used by the test that proves effective prices are unchanged."""
    from app.modules.inventory.service.prices import places_for
    tenants = bind.execute(sa.text("SELECT id, currency FROM tenants")).all()
    for tenant_id, currency in tenants:
        if tenant_ids is not None and tenant_id not in tenant_ids:
            continue
        scale = 10 ** places_for(currency)
        for source in SOURCES:
            bind.execute(sa.text(
                "INSERT INTO inventory_prices (id, tenant_id, product_id, variant_id, packaging_id, branch_id, mode, amount, wholesale_min_qty) "
                "SELECT gen_random_uuid(), s.* FROM (SELECT tenant_id, product_id, variant_id, packaging_id, branch_id, mode, "
                "round(value * :scale)::bigint AS amount, CASE WHEN mode = 'wholesale' THEN minimum END "
                f"FROM ({source}) AS x(tenant_id, product_id, variant_id, packaging_id, branch_id, mode, value, minimum) WHERE x.tenant_id = :t) s "
                "WHERE s.amount > 0 ON CONFLICT ON CONSTRAINT uq_inventory_price_key DO NOTHING"), {"scale": scale, "t": tenant_id})


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "inventory_prices" not in tables:
        op.create_table(
            "inventory_prices",
            sa.Column("id", UUID(as_uuid=True), primary_key=True),
            sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("product_id", UUID(as_uuid=True), sa.ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False),
            sa.Column("variant_id", UUID(as_uuid=True), sa.ForeignKey("inventory_product_variants.id", ondelete="CASCADE")),
            sa.Column("packaging_id", UUID(as_uuid=True), sa.ForeignKey("inventory_product_packaging.id", ondelete="CASCADE")),
            sa.Column("branch_id", UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="CASCADE")),
            sa.Column("mode", sa.String(10), nullable=False),
            sa.Column("amount", sa.BigInteger(), nullable=False),
            sa.Column("wholesale_min_qty", sa.Numeric(14, 3)),
            sa.Column("valid_from", sa.DateTime(timezone=True)),
            sa.Column("valid_to", sa.DateTime(timezone=True)),
            sa.Column("updated_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.CheckConstraint("mode IN ('retail', 'wholesale')", name="ck_inventory_prices_mode"),
            sa.CheckConstraint("amount > 0", name="ck_inventory_prices_amount"),
        )
        op.execute("ALTER TABLE inventory_prices ADD CONSTRAINT uq_inventory_price_key "
                   "UNIQUE NULLS NOT DISTINCT (product_id, variant_id, packaging_id, branch_id, mode)")
        op.create_index("ix_inventory_prices_tenant_product", "inventory_prices", ["tenant_id", "product_id"])
        op.create_index("ix_inventory_prices_tenant_branch", "inventory_prices", ["tenant_id", "branch_id"])
    if "inventory_price_changes" not in tables:
        op.create_table(
            "inventory_price_changes",
            sa.Column("id", UUID(as_uuid=True), primary_key=True),
            sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("product_id", UUID(as_uuid=True), nullable=False),
            sa.Column("variant_id", UUID(as_uuid=True)),
            sa.Column("packaging_id", UUID(as_uuid=True)),
            sa.Column("branch_id", UUID(as_uuid=True)),
            sa.Column("mode", sa.String(10), nullable=False),
            sa.Column("old_amount", sa.BigInteger()),
            sa.Column("new_amount", sa.BigInteger()),
            sa.Column("changed_by", UUID(as_uuid=True)),
            sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_inventory_price_changes_tenant_product", "inventory_price_changes", ["tenant_id", "product_id", "changed_at"])

    backfill(bind)

    # Sale lines remember which price they were sold at and where it came from.
    cols = {c["name"] for c in sa.inspect(bind).get_columns("sales_order_items")}
    if "price_id" not in cols:
        op.add_column("sales_order_items", sa.Column("price_id", UUID(as_uuid=True), nullable=True))
    if "price_source" not in cols:
        op.add_column("sales_order_items", sa.Column("price_source", sa.String(10), nullable=True))

    # pricing:override = sell at a price typed by hand. Granted to the roles that already decide prices.
    perm = bind.execute(sa.text("SELECT id FROM permissions WHERE name = 'pricing:override'")).scalar()
    if perm is None:
        perm = uuid.uuid4()
        bind.execute(sa.text("INSERT INTO permissions (id, name, resource, action, description) VALUES (:id, 'pricing:override', 'pricing', 'override', "
                             "'Can override pricing')"), {"id": perm})
    bind.execute(sa.text("INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, :p FROM roles r "
                         "WHERE r.name IN ('Admin', 'Owner/CEO', 'General Manager', 'Branch Manager') ON CONFLICT DO NOTHING"), {"p": perm})


def downgrade() -> None:
    op.drop_column("sales_order_items", "price_source")
    op.drop_column("sales_order_items", "price_id")
    op.drop_table("inventory_price_changes")
    op.drop_table("inventory_prices")
