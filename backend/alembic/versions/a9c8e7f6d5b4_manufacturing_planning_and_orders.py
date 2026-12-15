"""manufacturing: production plans, order priority/owner/warehouse/pause, recipe specifications, inspection stages

Revision ID: a9c8e7f6d5b4
Revises: f1b2c3d4e5f6
Create Date: 2026-12-15

Additive only. Existing work orders get priority "normal" and no responsible person, warehouse or pause (they keep using their branch's
warehouse, as before); existing quality checks are finished-goods inspections; existing recipes have no instructions or specifications.
"""
import sqlalchemy as sa
from alembic import op

revision = "a9c8e7f6d5b4"
down_revision = "f1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("manufacturing_production_orders", sa.Column("priority", sa.String(10), nullable=False, server_default="normal"))
    op.add_column("manufacturing_production_orders", sa.Column("responsible_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("manufacturing_production_orders", sa.Column("production_warehouse_id", sa.UUID(),
                                                               sa.ForeignKey("inventory_warehouses.id", ondelete="SET NULL"), nullable=True))
    op.add_column("manufacturing_production_orders", sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("manufacturing_production_orders", sa.Column("pause_reason", sa.Text(), nullable=True))
    op.add_column("manufacturing_production_orders", sa.Column("plan_id", sa.UUID(), nullable=True))
    op.add_column("manufacturing_boms", sa.Column("instructions", sa.Text(), nullable=True))
    op.add_column("manufacturing_boms", sa.Column("quality_specs", sa.Text(), nullable=True))
    op.add_column("manufacturing_quality_checks", sa.Column("stage", sa.String(20), nullable=False, server_default="finished"))

    op.create_table(
        "manufacturing_plans",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.UUID(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reference", sa.String(30), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),  # draft | approved | generated | cancelled
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("uq_mfg_plans_reference", "manufacturing_plans", ["tenant_id", "reference"], unique=True)
    op.create_table(
        "manufacturing_plan_lines",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("plan_id", sa.UUID(), sa.ForeignKey("manufacturing_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.UUID(), sa.ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_name", sa.String(255), nullable=True),
        sa.Column("bom_id", sa.UUID(), sa.ForeignKey("manufacturing_boms.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("work_centre_id", sa.UUID(), sa.ForeignKey("manufacturing_work_centres.id", ondelete="SET NULL"), nullable=True),
        sa.Column("priority", sa.String(10), nullable=False, server_default="normal"),
        sa.Column("source", sa.String(20), nullable=True),  # sales | reorder | manual
        sa.Column("production_order_id", sa.UUID(), sa.ForeignKey("manufacturing_production_orders.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_mfg_plan_line_quantity"),
    )
    op.create_index("ix_mfg_plan_lines_plan", "manufacturing_plan_lines", ["plan_id"])


def downgrade() -> None:
    op.drop_table("manufacturing_plan_lines")
    op.drop_table("manufacturing_plans")
    op.drop_column("manufacturing_quality_checks", "stage")
    op.drop_column("manufacturing_boms", "quality_specs")
    op.drop_column("manufacturing_boms", "instructions")
    for column in ("plan_id", "pause_reason", "paused_at", "production_warehouse_id", "responsible_id", "priority"):
        op.drop_column("manufacturing_production_orders", column)
