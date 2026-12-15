"""manufacturing: runs, material moves, costing, work centres, stages, by-products, rework

Revision ID: f1b2c3d4e5f6
Revises: f0a1b2c3d4e5
Create Date: 2026-12-15

New tables only, plus nullable or defaulted columns on work orders and reservations. Nothing existing is rewritten, and none of it is
used until a business switches the matching workflow on in Manufacturing › Settings (`Tenant.features["manufacturing_settings"]`):
- manufacturing_outputs: each output run of a work order (partial production, several batches), with its costs.
- manufacturing_material_moves: every material issued, consumed, wasted, damaged or returned, per line and run.
- manufacturing_cost_rates / manufacturing_cost_entries: labour, machine and overhead rates and what each run absorbed.
- manufacturing_work_centres / manufacturing_downtimes: lines, machines and teams with capacity, and their maintenance windows.
- manufacturing_bom_operations / manufacturing_order_stages: production stages (routing) and their progress on a work order.
- manufacturing_bom_outputs: by-products and co-products of a recipe.
- work orders: kind (standard | rework), the batch reworked, work centre, planned start/end, crew, cost buckets, cancelled remainder.
- reservations: an optional expiry, and at most one active reservation per order and material.
"""
import sqlalchemy as sa
from alembic import op

revision = "f1b2c3d4e5f6"
down_revision = "f0a1b2c3d4e5"
branch_labels = None
depends_on = None

TS = (sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
      sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))


def _id():
    return sa.Column("id", sa.UUID(), primary_key=True)


def _tenant():
    return sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)


def _ts():
    return [c.copy() for c in TS]


def upgrade() -> None:
    op.create_table(
        "manufacturing_work_centres", _id(), _tenant(),
        sa.Column("branch_id", sa.UUID(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False, server_default="line"),  # line | machine | workstation | team
        sa.Column("capacity_per_hour", sa.Numeric(14, 4), nullable=True),  # units an hour; empty = not planned by capacity
        sa.Column("max_parallel", sa.Integer(), nullable=False, server_default="1"),  # work orders it can run at once
        sa.Column("hours_per_day", sa.Numeric(6, 2), nullable=False, server_default="8"),
        sa.Column("working_days", sa.String(20), nullable=False, server_default="1,2,3,4,5,6"),  # ISO weekdays
        sa.Column("cost_rate_per_hour", sa.Numeric(14, 4), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts(),
    )
    op.create_index("uq_mfg_work_centres_code", "manufacturing_work_centres", ["tenant_id", "code"], unique=True)

    op.create_table(
        "manufacturing_downtimes", _id(), _tenant(),
        sa.Column("work_centre_id", sa.UUID(), sa.ForeignKey("manufacturing_work_centres.id", ondelete="CASCADE"), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False, server_default="maintenance"),  # maintenance | breakdown | holiday
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_ts(),
        sa.CheckConstraint("ends_at > starts_at", name="ck_mfg_downtime_period"),
    )
    op.create_index("ix_mfg_downtimes_centre", "manufacturing_downtimes", ["work_centre_id", "starts_at"])

    op.add_column("manufacturing_production_orders", sa.Column("kind", sa.String(20), nullable=False, server_default="standard"))
    op.add_column("manufacturing_production_orders", sa.Column("rework_of_batch_id", sa.UUID(),
                                                               sa.ForeignKey("inventory_batches.id", ondelete="SET NULL"), nullable=True))
    op.add_column("manufacturing_production_orders", sa.Column("work_centre_id", sa.UUID(),
                                                               sa.ForeignKey("manufacturing_work_centres.id", ondelete="SET NULL"), nullable=True))
    op.add_column("manufacturing_production_orders", sa.Column("planned_start_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("manufacturing_production_orders", sa.Column("planned_end_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("manufacturing_production_orders", sa.Column("crew_size", sa.Integer(), nullable=True))
    op.add_column("manufacturing_production_orders", sa.Column("produced_good_qty", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("manufacturing_production_orders", sa.Column("produced_rejected_qty", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("manufacturing_production_orders", sa.Column("cancelled_qty", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("manufacturing_production_orders", sa.Column("completion_count", sa.Integer(), nullable=False, server_default="0"))
    for column in ("estimated_cost", "labour_cost", "machine_cost", "overhead_cost", "byproduct_credit", "total_cost"):
        op.add_column("manufacturing_production_orders", sa.Column(column, sa.Numeric(14, 2), nullable=True))
    op.create_index("ix_mfg_orders_centre_start", "manufacturing_production_orders", ["work_centre_id", "planned_start_at"])

    op.add_column("manufacturing_reservations", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("manufacturing_reservations", sa.Column("released_at", sa.DateTime(timezone=True), nullable=True))
    # At most one active reservation per order and material. Existing duplicates (none are expected: approval adds one row per material)
    # are merged into the oldest row first so the index can be built.
    op.execute("""
        WITH dup AS (
            SELECT production_order_id, product_id, (array_agg(id ORDER BY created_at, id))[1] AS keep_id, sum(quantity) AS total
            FROM manufacturing_reservations WHERE status = 'active' GROUP BY production_order_id, product_id HAVING count(*) > 1)
        UPDATE manufacturing_reservations r SET quantity = dup.total FROM dup WHERE r.id = dup.keep_id""")
    op.execute("""
        UPDATE manufacturing_reservations r SET status = 'released', released_at = now()
        WHERE r.status = 'active' AND EXISTS (SELECT 1 FROM manufacturing_reservations o WHERE o.status = 'active'
              AND o.production_order_id = r.production_order_id AND o.product_id = r.product_id
              AND (o.created_at, o.id) < (r.created_at, r.id))""")
    op.create_index("uq_mfg_reservation_active", "manufacturing_reservations", ["production_order_id", "product_id"], unique=True,
                    postgresql_where=sa.text("status = 'active'"))

    op.create_table(
        "manufacturing_outputs", _id(), _tenant(),
        sa.Column("production_order_id", sa.UUID(), sa.ForeignKey("manufacturing_production_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_number", sa.Integer(), nullable=False),
        sa.Column("good_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejected_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("batch_id", sa.UUID(), sa.ForeignKey("inventory_batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("warehouse_id", sa.UUID(), sa.ForeignKey("inventory_warehouses.id", ondelete="SET NULL"), nullable=True),
        *[sa.Column(c, sa.Numeric(14, 2), nullable=False, server_default="0")
          for c in ("material_cost", "labour_cost", "machine_cost", "overhead_cost", "byproduct_credit", "total_cost")],
        sa.Column("unit_cost", sa.Numeric(14, 4), nullable=False, server_default="0"),
        sa.Column("downtime_minutes", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_final", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("recorded_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_ts(),
    )
    op.create_index("uq_mfg_outputs_run", "manufacturing_outputs", ["production_order_id", "run_number"], unique=True)
    op.create_index("ix_mfg_outputs_tenant_created", "manufacturing_outputs", ["tenant_id", "created_at"])

    op.create_table(
        "manufacturing_material_moves", _id(), _tenant(),
        sa.Column("production_order_id", sa.UUID(), sa.ForeignKey("manufacturing_production_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_id", sa.UUID(), sa.ForeignKey("manufacturing_production_items.id", ondelete="SET NULL"), nullable=True),
        sa.Column("output_id", sa.UUID(), sa.ForeignKey("manufacturing_outputs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_id", sa.UUID(), sa.ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("warehouse_id", sa.UUID(), sa.ForeignKey("inventory_warehouses.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(12), nullable=False),  # issue | return | consume | wastage | damage
        sa.Column("quantity", sa.Numeric(14, 4), nullable=False),
        sa.Column("planned_quantity", sa.Numeric(14, 4), nullable=True),
        sa.Column("unit_cost", sa.Numeric(14, 4), nullable=False, server_default="0"),
        sa.Column("cost", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("from_wip", sa.Boolean(), nullable=False, server_default=sa.false()),  # consumed out of material already issued
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_ts(),
        sa.CheckConstraint("quantity >= 0", name="ck_mfg_material_move_quantity"),
    )
    op.create_index("ix_mfg_moves_order", "manufacturing_material_moves", ["production_order_id", "kind"])
    op.create_index("ix_mfg_moves_tenant_product", "manufacturing_material_moves", ["tenant_id", "product_id", "created_at"])

    op.create_table(
        "manufacturing_cost_rates", _id(), _tenant(),
        sa.Column("kind", sa.String(10), nullable=False),  # labour | machine | overhead
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("basis", sa.String(20), nullable=False),  # per_hour | per_unit | per_order | percent_of_material
        sa.Column("rate", sa.Numeric(14, 4), nullable=False),
        sa.Column("work_centre_id", sa.UUID(), sa.ForeignKey("manufacturing_work_centres.id", ondelete="SET NULL"), nullable=True),
        sa.Column("branch_id", sa.UUID(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("auto_apply", sa.Boolean(), nullable=False, server_default=sa.false()),  # added to every run without being entered
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts(),
        sa.CheckConstraint("rate >= 0", name="ck_mfg_cost_rate_positive"),
    )
    op.create_index("ix_mfg_cost_rates_tenant", "manufacturing_cost_rates", ["tenant_id", "kind", "is_active"])

    op.create_table(
        "manufacturing_cost_entries", _id(), _tenant(),
        sa.Column("production_order_id", sa.UUID(), sa.ForeignKey("manufacturing_production_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("output_id", sa.UUID(), sa.ForeignKey("manufacturing_outputs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rate_id", sa.UUID(), sa.ForeignKey("manufacturing_cost_rates.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("basis", sa.String(20), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 4), nullable=False, server_default="0"),  # hours, units or 1 order
        sa.Column("rate", sa.Numeric(14, 4), nullable=False, server_default="0"),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("created_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_ts(),
    )
    op.create_index("ix_mfg_cost_entries_order", "manufacturing_cost_entries", ["production_order_id", "kind"])

    op.create_table(
        "manufacturing_bom_operations", _id(),
        sa.Column("bom_id", sa.UUID(), sa.ForeignKey("manufacturing_boms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("work_centre_id", sa.UUID(), sa.ForeignKey("manufacturing_work_centres.id", ondelete="SET NULL"), nullable=True),
        sa.Column("minutes_per_unit", sa.Numeric(12, 4), nullable=False, server_default="0"),
        sa.Column("setup_minutes", sa.Numeric(12, 2), nullable=False, server_default="0"),
        *_ts(),
    )
    op.create_index("ix_mfg_bom_operations_bom", "manufacturing_bom_operations", ["bom_id", "sequence"])

    op.create_table(
        "manufacturing_order_stages", _id(), _tenant(),
        sa.Column("production_order_id", sa.UUID(), sa.ForeignKey("manufacturing_production_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("work_centre_id", sa.UUID(), sa.ForeignKey("manufacturing_work_centres.id", ondelete="SET NULL"), nullable=True),
        sa.Column("planned_minutes", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),  # pending | in_progress | done | skipped
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("good_qty", sa.Integer(), nullable=True),
        sa.Column("rejected_qty", sa.Integer(), nullable=True),
        sa.Column("operator_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        *_ts(),
    )
    op.create_index("uq_mfg_order_stages_seq", "manufacturing_order_stages", ["production_order_id", "sequence"], unique=True)

    op.create_table(
        "manufacturing_bom_outputs", _id(),
        sa.Column("bom_id", sa.UUID(), sa.ForeignKey("manufacturing_boms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.UUID(), sa.ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_name", sa.String(255), nullable=True),
        sa.Column("kind", sa.String(12), nullable=False),  # by_product | co_product
        sa.Column("quantity", sa.Numeric(14, 4), nullable=False),  # per output quantity of the recipe
        sa.Column("cost_share_percent", sa.Numeric(7, 4), nullable=True),  # co-products: their share of the run's cost
        *_ts(),
        sa.CheckConstraint("quantity > 0", name="ck_mfg_bom_output_quantity"),
    )
    op.create_index("ix_mfg_bom_outputs_bom", "manufacturing_bom_outputs", ["bom_id"])


def downgrade() -> None:
    for table in ("manufacturing_bom_outputs", "manufacturing_order_stages", "manufacturing_bom_operations", "manufacturing_cost_entries",
                  "manufacturing_cost_rates", "manufacturing_material_moves", "manufacturing_outputs"):
        op.drop_table(table)
    op.drop_index("uq_mfg_reservation_active", table_name="manufacturing_reservations")
    op.drop_column("manufacturing_reservations", "released_at")
    op.drop_column("manufacturing_reservations", "expires_at")
    op.drop_index("ix_mfg_orders_centre_start", table_name="manufacturing_production_orders")
    for column in ("total_cost", "byproduct_credit", "overhead_cost", "machine_cost", "labour_cost", "estimated_cost", "completion_count",
                   "cancelled_qty", "produced_rejected_qty", "produced_good_qty", "crew_size", "planned_end_at", "planned_start_at",
                   "work_centre_id", "rework_of_batch_id", "kind"):
        op.drop_column("manufacturing_production_orders", column)
    op.drop_table("manufacturing_downtimes")
    op.drop_table("manufacturing_work_centres")
