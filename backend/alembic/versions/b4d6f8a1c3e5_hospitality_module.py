"""Hospitality module: dining areas and tables, kitchen and bar stations, menu settings, choices (modifiers), open orders, their
items, the payments that turned them into sales, and table reservations

Revision ID: b4d6f8a1c3e5
Revises: a9c3e5f7b1d2

Adds ten tables (hospitality_*), the "hospitality" feature flag (off by default: plans and the industry module rules turn it
on) and the hospitality:create/read/update/delete/approve permissions, granted to the built-in Admin, Owner/CEO and Operations
Manager roles. A paid bill is an ordinary sale, so nothing is added to accounting. No existing record is changed.
Rollback: `alembic downgrade a9c3e5f7b1d2` drops the tables, the flag and the permissions.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b4d6f8a1c3e5"
down_revision: str | None = "a9c3e5f7b1d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
ACTIONS = ("create", "read", "update", "delete", "approve")
ROLES = ("Admin", "Owner/CEO", "Operations Manager")
TABLES = ("hospitality_payments", "hospitality_order_items", "hospitality_orders", "hospitality_modifier_options",
          "hospitality_modifier_groups", "hospitality_menu_items", "hospitality_stations", "hospitality_tables", "hospitality_areas")


def _stamps() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    ]


def _base() -> list:
    return [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        *_stamps(),
    ]


def _fk(table: str, ondelete: str = "SET NULL", nullable: bool = True):
    return sa.ForeignKey(f"{table}.id", ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        "hospitality_areas", *_base(),
        sa.Column("branch_id", UUID, _fk("branches", "CASCADE"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("tenant_id", "branch_id", "name", name="uq_hospitality_areas_name"),
    )
    op.create_table(
        "hospitality_tables", *_base(),
        sa.Column("branch_id", UUID, _fk("branches", "CASCADE"), nullable=False),
        sa.Column("area_id", UUID, _fk("hospitality_areas"), nullable=True),
        sa.Column("name", sa.String(30), nullable=False),
        sa.Column("seats", sa.Integer, nullable=False, server_default="4"),
        sa.Column("shape", sa.String(10), nullable=False, server_default="square"),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("hold", sa.String(15), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("tenant_id", "branch_id", "name", name="uq_hospitality_tables_name"),
    )
    op.create_table(
        "hospitality_stations", *_base(),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False, server_default="kitchen"),
        sa.Column("category_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("late_after_minutes", sa.Integer, nullable=False, server_default="15"),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("tenant_id", "name", name="uq_hospitality_stations_name"),
    )
    op.create_table(
        "hospitality_menu_items", *_base(),
        sa.Column("product_id", UUID, _fk("inventory_products", "CASCADE"), nullable=False),
        sa.Column("station_id", UUID, _fk("hospitality_stations"), nullable=True),
        sa.Column("available", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("tenant_id", "product_id", name="uq_hospitality_menu_items_product"),
    )
    op.create_table(
        "hospitality_modifier_groups", *_base(),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("min_choices", sa.Integer, nullable=False, server_default="0"),
        sa.Column("max_choices", sa.Integer, nullable=False, server_default="1"),
        sa.Column("product_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("category_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("tenant_id", "name", name="uq_hospitality_modifier_groups_name"),
    )
    op.create_table(
        "hospitality_modifier_options",
        sa.Column("id", UUID, primary_key=True), *_stamps(),
        sa.Column("group_id", UUID, _fk("hospitality_modifier_groups", "CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("price", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("product_id", UUID, _fk("inventory_products"), nullable=True),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "hospitality_orders", *_base(),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("branch_id", UUID, _fk("branches", "RESTRICT"), nullable=False),
        sa.Column("channel", sa.String(10), nullable=False, server_default="dine_in"),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("table_id", UUID, _fk("hospitality_tables"), nullable=True),
        sa.Column("name", sa.String(80), nullable=True),
        sa.Column("guests", sa.Integer, nullable=True),
        sa.Column("waiter_id", UUID, _fk("users"), nullable=True),
        sa.Column("customer_id", UUID, _fk("sales_customers"), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("opened_by", UUID, _fk("users"), nullable=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("bill_printed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.String(300), nullable=True),
        sa.UniqueConstraint("tenant_id", "number", name="uq_hospitality_orders_number"),
    )
    op.create_index("uq_hospitality_orders_open_table", "hospitality_orders", ["table_id"], unique=True,
                    postgresql_where=sa.text("status = 'open' AND table_id IS NOT NULL"))
    op.create_index("ix_hospitality_orders_branch_status", "hospitality_orders", ["tenant_id", "branch_id", "status"])
    op.create_table(
        "hospitality_order_items", *_base(),
        sa.Column("order_id", UUID, _fk("hospitality_orders", "CASCADE"), nullable=False, index=True),
        sa.Column("line_no", sa.Integer, nullable=False, server_default="0"),
        sa.Column("product_id", UUID, _fk("inventory_products"), nullable=True),
        sa.Column("variant_id", UUID, _fk("inventory_product_variants"), nullable=True),
        sa.Column("packaging_id", UUID, _fk("inventory_product_packaging"), nullable=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("size_name", sa.String(60), nullable=True),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("modifiers", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("notes", sa.String(300), nullable=True),
        sa.Column("station_id", UUID, _fk("hospitality_stations"), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="new"),
        sa.Column("paid_quantity", sa.Numeric(12, 3), nullable=False, server_default="0"),
        sa.Column("added_by", UUID, _fk("users"), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("served_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", UUID, _fk("users"), nullable=True),
        sa.Column("cancel_reason", sa.String(300), nullable=True),
    )
    op.create_index("ix_hospitality_order_items_station", "hospitality_order_items", ["tenant_id", "station_id", "status"])
    op.create_table(
        "hospitality_payments", *_base(),
        sa.Column("order_id", UUID, _fk("hospitality_orders", "CASCADE"), nullable=False, index=True),
        sa.Column("sales_order_id", UUID, _fk("sales_orders", "RESTRICT"), nullable=True),
        sa.Column("request_key", sa.String(80), nullable=False),
        sa.Column("lines", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("total", sa.Numeric(14, 2), nullable=False),
        sa.Column("paid_by", UUID, _fk("users"), nullable=True),
        sa.UniqueConstraint("tenant_id", "request_key", name="uq_hospitality_payments_key"),
    )
    op.create_table(
        "hospitality_reservations", *_base(),
        sa.Column("branch_id", UUID, _fk("branches", "CASCADE"), nullable=False),
        sa.Column("table_id", UUID, _fk("hospitality_tables"), nullable=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("guests", sa.Integer, nullable=False, server_default="2"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_minutes", sa.Integer, nullable=False, server_default="90"),
        sa.Column("status", sa.String(10), nullable=False, server_default="booked"),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("order_id", UUID, _fk("hospitality_orders"), nullable=True),
        sa.Column("created_by", UUID, _fk("users"), nullable=True),
    )
    op.create_index("ix_hospitality_reservations_branch_time", "hospitality_reservations", ["tenant_id", "branch_id", "starts_at"])

    op.execute(sa.text("""
        INSERT INTO feature_flags (id, key, name, module, description, default_enabled, is_active)
        SELECT gen_random_uuid(), 'hospitality', 'Restaurant & Bar', 'hospitality',
               'Run tables, bar tabs and takeaway orders: send them to the kitchen and bar, and bill them in one tap', false, true
        WHERE NOT EXISTS (SELECT 1 FROM feature_flags WHERE key = 'hospitality')
    """))
    for action in ACTIONS:
        op.execute(sa.text("""
            INSERT INTO permissions (id, name, resource, action, description, created_at, updated_at)
            SELECT gen_random_uuid(), CAST(:n AS varchar), 'hospitality', CAST(:a AS varchar), CAST(:d AS varchar), now(), now()
            WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE name = CAST(:n AS varchar))
        """).bindparams(n=f"hospitality:{action}", a=action, d=f"Can {action} restaurant and bar orders"))
    op.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
        WHERE p.resource = 'hospitality' AND r.name = ANY(:roles)
          AND NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id)
    """).bindparams(sa.bindparam("roles", value=list(ROLES), type_=sa.ARRAY(sa.String))))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE resource = 'hospitality')"))
    op.execute(sa.text("DELETE FROM permissions WHERE resource = 'hospitality'"))
    op.execute(sa.text("DELETE FROM feature_flags WHERE key = 'hospitality'"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_hospitality_reservations_branch_time"))
    op.execute(sa.text("DROP TABLE IF EXISTS hospitality_reservations"))
    op.drop_index("ix_hospitality_order_items_station", table_name="hospitality_order_items")
    op.drop_index("ix_hospitality_orders_branch_status", table_name="hospitality_orders")
    op.drop_index("uq_hospitality_orders_open_table", table_name="hospitality_orders")
    for table in TABLES:
        op.drop_table(table)
