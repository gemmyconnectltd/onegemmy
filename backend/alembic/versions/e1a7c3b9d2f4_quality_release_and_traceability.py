"""Water manufacturing UAT (P0/P1): quality release gate, batch traceability, work-order lifecycle, item types, segregation of duties

Revision ID: e1a7c3b9d2f4
Revises: d8f2a6c4e1b7

1. inventory_batches gains a status (pending_inspection | released | quarantined | rejected | rework), its source (purchase,
   production, legacy, return, adjustment), held/rejected quantities, branch, work order, parent batch, shift, operator and producer.
   unit_cost keeps 4 decimals (a production unit cost is rarely a round figure). Every existing batch is `released`.
2. New tables: inventory_batch_events (the batch ledger), manufacturing_quality_checks, inventory_batch_allocations (which batch a
   sale line / return / material issue used) and manufacturing_reservations (components held by an approved work order).
3. Work orders get the lifecycle fields (BOM version, shift, line, litres, operator, supervisor, who/when per step, actuals). Old
   statuses map onto the new lowercase lifecycle: Draft/Scheduled → draft, In Progress → in_progress, Completed → closed (their stock
   was already posted the old way), Cancelled → cancelled. Work-order lines get the BOM per-unit quantity, a variance flag, damaged
   quantity and issued cost.
4. inventory_products.item_type (finished_good by default, so every existing product keeps selling as before).
5. tenants.sod_policy (segregation-of-duties rules; empty = defaults).
6. Existing finished-goods stock of every batch-tracked SKU becomes a released legacy batch holding exactly that stock, so batch-level
   selling starts equal to the books and nothing on the shelf stops being sellable.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision: str = "e1a7c3b9d2f4"
down_revision: str | None = "d8f2a6c4e1b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = UUID(as_uuid=True)


def _fk_user(name: str) -> sa.Column:
    return sa.Column(name, _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


def upgrade() -> None:
    # 1. Batches
    op.alter_column("inventory_batches", "unit_cost", type_=sa.Numeric(14, 4))
    op.add_column("inventory_batches", sa.Column("status", sa.String(20), nullable=False, server_default="released"))
    op.add_column("inventory_batches", sa.Column("source", sa.String(20), nullable=False, server_default="purchase"))
    op.add_column("inventory_batches", sa.Column("qty_on_hold", sa.Numeric(14, 3), nullable=False, server_default="0"))
    op.add_column("inventory_batches", sa.Column("qty_rejected", sa.Numeric(14, 3), nullable=False, server_default="0"))
    op.add_column("inventory_batches", sa.Column("branch_id", _UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True))
    op.add_column("inventory_batches", sa.Column("production_order_id", _UUID,
                                                 sa.ForeignKey("manufacturing_production_orders.id", ondelete="SET NULL"), nullable=True))
    op.add_column("inventory_batches", sa.Column("parent_batch_id", _UUID, sa.ForeignKey("inventory_batches.id", ondelete="SET NULL"), nullable=True))
    op.add_column("inventory_batches", sa.Column("shift", sa.String(30), nullable=True))
    op.add_column("inventory_batches", _fk_user("operator_id"))
    op.add_column("inventory_batches", _fk_user("produced_by"))
    op.create_index("ix_inventory_batches_tenant_status", "inventory_batches", ["tenant_id", "status"])
    op.create_index("ix_inventory_batches_production_order", "inventory_batches", ["production_order_id"])

    # 2. New tables
    op.create_table(
        "inventory_batch_events",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("batch_id", _UUID, sa.ForeignKey("inventory_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("from_status", sa.String(20)), sa.Column("to_status", sa.String(20)),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False, server_default="0"),
        sa.Column("available_before", sa.Numeric(14, 3), nullable=False, server_default="0"),
        sa.Column("available_after", sa.Numeric(14, 3), nullable=False, server_default="0"),
        sa.Column("hold_before", sa.Numeric(14, 3), nullable=False, server_default="0"),
        sa.Column("hold_after", sa.Numeric(14, 3), nullable=False, server_default="0"),
        sa.Column("branch_id", _UUID, sa.ForeignKey("branches.id", ondelete="SET NULL")),
        sa.Column("reason", sa.Text), sa.Column("reference_type", sa.String(30)), sa.Column("reference_id", _UUID),
        _fk_user("user_id"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_batch_events_batch", "inventory_batch_events", ["batch_id", "created_at"])
    op.create_index("ix_batch_events_tenant", "inventory_batch_events", ["tenant_id", "created_at"])
    # The batch ledger is history: append-only, like the stock ledger.
    op.execute("""
        CREATE OR REPLACE FUNCTION inventory_batch_events_no_change() RETURNS trigger AS $$
        BEGIN RAISE EXCEPTION 'inventory_batch_events is append-only'; END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER inventory_batch_events_no_change BEFORE UPDATE OR DELETE ON inventory_batch_events
        FOR EACH ROW WHEN (pg_trigger_depth() = 0) EXECUTE FUNCTION inventory_batch_events_no_change()
    """)

    op.create_table(
        "manufacturing_quality_checks",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("batch_id", _UUID, sa.ForeignKey("inventory_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(150), nullable=False), sa.Column("method", sa.String(255)),
        sa.Column("result_value", sa.String(100)), sa.Column("unit", sa.String(30)), sa.Column("acceptable_range", sa.String(255)),
        sa.Column("sample_id", sa.String(100)), sa.Column("attachment_url", sa.String(500)),
        sa.Column("result", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("required", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        _fk_user("recorded_by"), _fk_user("reviewer_id"), sa.Column("notes", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_quality_checks_batch", "manufacturing_quality_checks", ["batch_id"])
    op.create_index("ix_quality_checks_tenant", "manufacturing_quality_checks", ["tenant_id", "result"])

    op.create_table(
        "inventory_batch_allocations",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("batch_id", _UUID, sa.ForeignKey("inventory_batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit_cost", sa.Numeric(14, 4), nullable=False, server_default="0"),
        sa.Column("order_item_id", _UUID, sa.ForeignKey("sales_order_items.id", ondelete="SET NULL")),
        sa.Column("order_id", _UUID), sa.Column("customer_id", _UUID),
        sa.Column("return_item_id", _UUID, sa.ForeignKey("sales_return_items.id", ondelete="SET NULL")),
        sa.Column("production_order_id", _UUID, sa.ForeignKey("manufacturing_production_orders.id", ondelete="SET NULL")),
        sa.Column("manual", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("reversed_qty", sa.Numeric(14, 3), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_batch_alloc_batch", "inventory_batch_allocations", ["batch_id"])
    op.create_index("ix_batch_alloc_item", "inventory_batch_allocations", ["order_item_id"])
    op.create_index("ix_batch_alloc_order", "inventory_batch_allocations", ["tenant_id", "order_id"])
    op.create_index("ix_batch_alloc_wo", "inventory_batch_allocations", ["production_order_id"])

    op.create_table(
        "manufacturing_reservations",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("production_order_id", _UUID, sa.ForeignKey("manufacturing_production_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", _UUID, sa.ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_reservations_product_active", "manufacturing_reservations", ["tenant_id", "product_id", "status"])
    op.create_index("ix_reservations_wo", "manufacturing_reservations", ["production_order_id"])

    # 3. Work orders
    wo = "manufacturing_production_orders"
    op.add_column(wo, sa.Column("bom_id", _UUID, sa.ForeignKey("manufacturing_boms.id", ondelete="SET NULL")))
    op.add_column(wo, sa.Column("bom_name", sa.String(255)))
    op.add_column(wo, sa.Column("bom_version", sa.Integer))
    op.add_column(wo, sa.Column("shift", sa.String(30)))
    op.add_column(wo, sa.Column("line_equipment", sa.String(120)))
    op.add_column(wo, sa.Column("planned_litres", sa.Numeric(14, 3)))
    op.add_column(wo, sa.Column("water_allocation_litres", sa.Numeric(14, 3)))
    for name in ("operator_id", "supervisor_id", "created_by", "approved_by", "completed_by", "reconciled_by"):
        op.add_column(wo, _fk_user(name))
    for name in ("submitted_at", "approved_at", "started_at", "reconciled_at", "closed_at", "cancelled_at"):
        op.add_column(wo, sa.Column(name, sa.DateTime(timezone=True)))
    op.add_column(wo, sa.Column("cancel_reason", sa.Text))
    op.add_column(wo, sa.Column("good_qty", sa.Integer))
    op.add_column(wo, sa.Column("rejected_qty", sa.Integer))
    op.add_column(wo, sa.Column("actual_water_litres", sa.Numeric(14, 3)))
    op.add_column(wo, sa.Column("downtime_minutes", sa.Integer))
    op.add_column(wo, sa.Column("variance_reason", sa.Text))
    op.add_column(wo, sa.Column("reconciliation", sa.JSON))
    op.add_column(wo, sa.Column("material_cost", sa.Numeric(14, 2)))
    op.execute(f"""UPDATE {wo} SET status = CASE status
        WHEN 'Draft' THEN 'draft' WHEN 'Scheduled' THEN 'draft' WHEN 'In Progress' THEN 'in_progress'
        WHEN 'Completed' THEN 'closed' WHEN 'Cancelled' THEN 'cancelled' ELSE lower(replace(status, ' ', '_')) END""")
    op.execute(f"UPDATE {wo} SET closed_at = completed_at WHERE status = 'closed'")
    items = "manufacturing_production_items"
    op.add_column(items, sa.Column("bom_qty_per_unit", sa.Integer))
    op.add_column(items, sa.Column("is_variance", sa.Boolean, nullable=False, server_default="false"))
    op.add_column(items, sa.Column("damaged_qty", sa.Integer, nullable=False, server_default="0"))
    op.add_column(items, sa.Column("issued_cost", sa.Numeric(14, 2)))

    # 4. Item types, 5. segregation of duties
    op.add_column("inventory_products", sa.Column("item_type", sa.String(20), nullable=False, server_default="finished_good"))
    op.add_column("tenants", sa.Column("sod_policy", sa.dialects.postgresql.JSONB, nullable=False, server_default="{}"))
    op.add_column("sales_order_items", sa.Column("requested_batch_id", _UUID, nullable=True))
    op.add_column("sales_returns", sa.Column("created_by", _UUID, nullable=True))
    op.add_column("manufacturing_boms", _fk_user("created_by"))
    op.add_column("sales_returns", sa.Column("approved_by", _UUID, nullable=True))
    op.execute("UPDATE sales_returns SET created_by = processed_by")

    # 6. Existing stock of batch-tracked SKUs becomes one released legacy batch each (event recorded for the trail).
    op.execute("""
        WITH legacy AS (
            INSERT INTO inventory_batches (id, tenant_id, product_id, batch_number, quantity, quantity_remaining, unit_cost, status, source,
                                           manufactured_date, notes, received_at, created_at, updated_at)
            SELECT gen_random_uuid(), p.tenant_id, p.id,
                   left('LEGACY-' || coalesce(nullif(p.sku, ''), left(p.id::text, 8)) || '-' || to_char(now(), 'YYYYMMDD'), 100),
                   p.stock, p.stock, coalesce(p.cost, 0), 'released', 'legacy', current_date,
                   'Stock on hand when quality release was introduced', now(), now(), now()
            FROM inventory_products p
            JOIN manufacturing_sku_profiles s ON s.product_id = p.id AND s.tenant_id = p.tenant_id
            WHERE s.batch_tracking AND p.stock > 0 AND NOT p.has_variants
            ON CONFLICT DO NOTHING
            RETURNING id, tenant_id, quantity
        )
        INSERT INTO inventory_batch_events (id, tenant_id, batch_id, kind, to_status, quantity, available_before, available_after, reason, created_at)
        SELECT gen_random_uuid(), tenant_id, id, 'legacy', 'released', quantity, 0, quantity, 'Existing stock carried into batch tracking', now()
        FROM legacy
    """)


def downgrade() -> None:
    op.execute("DELETE FROM inventory_batches WHERE source = 'legacy'")
    op.drop_column("manufacturing_boms", "created_by")
    op.drop_column("sales_returns", "approved_by")
    op.drop_column("sales_returns", "created_by")
    op.drop_column("sales_order_items", "requested_batch_id")
    op.drop_column("tenants", "sod_policy")
    op.drop_column("inventory_products", "item_type")
    for name in ("issued_cost", "damaged_qty", "is_variance", "bom_qty_per_unit"):
        op.drop_column("manufacturing_production_items", name)
    wo = "manufacturing_production_orders"
    op.execute(f"""UPDATE {wo} SET status = CASE status WHEN 'draft' THEN 'Draft' WHEN 'in_progress' THEN 'In Progress'
        WHEN 'cancelled' THEN 'Cancelled' WHEN 'submitted' THEN 'Scheduled' WHEN 'approved' THEN 'Scheduled' ELSE 'Completed' END""")
    for name in ("material_cost", "reconciliation", "variance_reason", "downtime_minutes", "actual_water_litres", "rejected_qty", "good_qty",
                 "cancel_reason", "cancelled_at", "closed_at", "reconciled_at", "started_at", "approved_at", "submitted_at", "reconciled_by",
                 "completed_by", "approved_by", "created_by", "supervisor_id", "operator_id", "water_allocation_litres", "planned_litres",
                 "line_equipment", "shift", "bom_version", "bom_name", "bom_id"):
        op.drop_column(wo, name)
    op.drop_table("manufacturing_reservations")
    op.drop_table("inventory_batch_allocations")
    op.drop_table("manufacturing_quality_checks")
    op.execute("DROP TRIGGER IF EXISTS inventory_batch_events_no_change ON inventory_batch_events")
    op.execute("DROP FUNCTION IF EXISTS inventory_batch_events_no_change()")
    op.drop_table("inventory_batch_events")
    op.drop_index("ix_inventory_batches_production_order", table_name="inventory_batches")
    op.drop_index("ix_inventory_batches_tenant_status", table_name="inventory_batches")
    for name in ("produced_by", "operator_id", "shift", "parent_batch_id", "production_order_id", "branch_id", "qty_rejected", "qty_on_hold", "source", "status"):
        op.drop_column("inventory_batches", name)
    op.alter_column("inventory_batches", "unit_cost", type_=sa.Numeric(12, 2))
