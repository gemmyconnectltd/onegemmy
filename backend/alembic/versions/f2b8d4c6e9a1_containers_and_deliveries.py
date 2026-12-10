"""Water manufacturing UAT (P1): returnable container ledger and delivery with proof of delivery

Revision ID: f2b8d4c6e9a1
Revises: e1a7c3b9d2f4

1. sales_container_ledger: one row per container event per customer (opening, supplied, empty returned → inspected and graded,
   approved adjustments, deposits received and refunded). Append-only, like the other ledgers.
2. sales_deliveries / sales_delivery_lines: pick/load (SKU, batch, quantity, containers), dispatch, proof of delivery or an authorised
   exception, empties and payment collected, close.
3. Stock transfer lines record the quantity received and the reason for any difference.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision: str = "f2b8d4c6e9a1"
down_revision: str | None = "e1a7c3b9d2f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = UUID(as_uuid=True)


def _user(name: str) -> sa.Column:
    return sa.Column(name, _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


def upgrade() -> None:
    op.create_table(
        "sales_container_ledger",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("branch_id", _UUID, sa.ForeignKey("branches.id", ondelete="SET NULL")),
        sa.Column("customer_id", _UUID, sa.ForeignKey("sales_customers.id", ondelete="SET NULL")),
        sa.Column("product_id", _UUID, sa.ForeignKey("inventory_products.id", ondelete="SET NULL")),
        sa.Column("asset_type", sa.String(60), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False, server_default="0"),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("status", sa.String(20), nullable=False, server_default="approved"),
        sa.Column("grade", sa.String(10)),
        sa.Column("order_id", _UUID), sa.Column("delivery_id", _UUID),
        sa.Column("reason", sa.Text), sa.Column("payment_method", sa.String(20)), sa.Column("transaction_id", _UUID),
        _user("created_by"), _user("decided_by"), sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_container_ledger_customer", "sales_container_ledger", ["tenant_id", "customer_id", "asset_type"])
    op.create_index("ix_container_ledger_status", "sales_container_ledger", ["tenant_id", "kind", "status"])

    op.create_table(
        "sales_deliveries",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("delivery_number", sa.String(30), nullable=False),
        sa.Column("branch_id", _UUID, sa.ForeignKey("branches.id", ondelete="SET NULL")),
        sa.Column("order_id", _UUID, sa.ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("customer_id", _UUID),
        sa.Column("status", sa.String(20), nullable=False, server_default="planned"),
        sa.Column("vehicle", sa.String(60)), _user("driver_id"), sa.Column("route", sa.String(120)), sa.Column("delivery_note", sa.String(60)),
        sa.Column("loaded_at", sa.DateTime(timezone=True)), sa.Column("dispatched_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("pod_received_by", sa.String(120)), sa.Column("pod_signature_url", sa.String(500)), sa.Column("pod_photo_url", sa.String(500)),
        sa.Column("exception_type", sa.String(10)), sa.Column("exception_reason", sa.Text), _user("exception_by"), _user("exception_approved_by"),
        sa.Column("empties_collected", sa.Integer, nullable=False, server_default="0"),
        sa.Column("payment_collected", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("closed_at", sa.DateTime(timezone=True)), _user("created_by"), sa.Column("notes", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "delivery_number", name="uq_deliveries_tenant_number"),
    )
    op.create_index("ix_deliveries_tenant_status", "sales_deliveries", ["tenant_id", "status"])
    op.create_index("ix_deliveries_driver", "sales_deliveries", ["tenant_id", "driver_id"])
    op.create_table(
        "sales_delivery_lines",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("delivery_id", _UUID, sa.ForeignKey("sales_deliveries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_item_id", _UUID, sa.ForeignKey("sales_order_items.id", ondelete="SET NULL")),
        sa.Column("product_id", _UUID, sa.ForeignKey("inventory_products.id", ondelete="SET NULL")),
        sa.Column("product_name", sa.String(255), nullable=False),
        sa.Column("batch_id", _UUID, sa.ForeignKey("inventory_batches.id", ondelete="SET NULL")),
        sa.Column("batch_number", sa.String(100)),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("delivered_qty", sa.Numeric(14, 3)),
        sa.Column("containers", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_index("ix_delivery_lines_delivery", "sales_delivery_lines", ["delivery_id"])
    # 3. Transfers: sent vs received per line, and why they differ.
    op.add_column("inventory_stock_transfer_items", sa.Column("received_qty", sa.Numeric(14, 3), nullable=True))
    op.add_column("inventory_stock_transfer_items", sa.Column("discrepancy_reason", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("inventory_stock_transfer_items", "discrepancy_reason")
    op.drop_column("inventory_stock_transfer_items", "received_qty")
    op.drop_table("sales_delivery_lines")
    op.drop_table("sales_deliveries")
    op.drop_table("sales_container_ledger")
