"""Manufacturing resources: SKU profiles, versioned BOMs, supply sources, meters, readings, material intake
and usage balance (for any resource: water, electricity, gas, fuel, raw materials)

Revision ID: b7d1e4c9a2f3
Revises: f9c3a7e1b5d2

Additive only. BOMs gain a version/effective-date/approval lifecycle: existing BOMs become
version 1, Approved and effective from their creation date, so nothing that worked before stops
working. New tables carry the resource and intake master data and registers. No operational values
(dosages, limits, capacities, BOM quantities, prices) are seeded here — those are configured by
the business. Rollback drops the new tables and BOM columns and restores the old name constraint.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b7d1e4c9a2f3"
down_revision: str | None = "f9c3a7e1b5d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def _user(name: str) -> sa.Column:
    return sa.Column(name, UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


def _tenant() -> sa.Column:
    return sa.Column(
        "tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    # ── BOM versioning ───────────────────────────────────────────────────────
    op.add_column("manufacturing_boms", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("manufacturing_boms", sa.Column("status", sa.String(20), nullable=False, server_default="Draft"))
    op.add_column("manufacturing_boms", sa.Column("effective_from", sa.Date(), nullable=True))
    op.add_column("manufacturing_boms", sa.Column("effective_to", sa.Date(), nullable=True))
    op.add_column("manufacturing_boms", sa.Column("approved_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("manufacturing_boms", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("manufacturing_bom_items", sa.Column("unit_of_measure", sa.String(20), nullable=True))
    op.add_column("manufacturing_bom_items", sa.Column("unit_cost", sa.Numeric(12, 4), nullable=True))

    # Existing BOMs were directly usable, so keep them effective.
    op.execute("""
        UPDATE manufacturing_boms b SET version = sub.rn
        FROM (
            SELECT id, row_number() OVER (PARTITION BY tenant_id, product_id ORDER BY created_at, id) AS rn
            FROM manufacturing_boms
        ) sub
        WHERE b.id = sub.id
    """)
    op.execute("UPDATE manufacturing_boms SET status = 'Approved', effective_from = created_at::date")
    op.drop_constraint("uq_manufacturing_boms_tenant_product_name", "manufacturing_boms", type_="unique")
    op.create_index(
        "uq_manufacturing_boms_tenant_product_version", "manufacturing_boms",
        ["tenant_id", "product_id", "version"], unique=True,
    )
    op.create_index("ix_manufacturing_boms_tenant_status", "manufacturing_boms", ["tenant_id", "status"])

    # ── Water sources ────────────────────────────────────────────────────────
    op.create_table(
        "manufacturing_supply_sources",
        sa.Column("id", UUID, primary_key=True),
        _tenant(),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("resource", sa.String(20), nullable=False, server_default="water"),
        sa.Column("source_type", sa.String(30), nullable=False, server_default="utility"),
        sa.Column("requires_permit", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("source_ref", sa.String(100), nullable=True),
        sa.Column("supplier_owner", sa.String(255), nullable=True),
        sa.Column("permit_reference", sa.String(150), nullable=True),
        sa.Column("approved_use", sa.String(255), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="inactive"),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        _user("verified_by"),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        *_stamps(),
        sa.UniqueConstraint("tenant_id", "name", name="uq_manufacturing_supply_sources_tenant_name"),
    )
    op.create_index(
        "ix_manufacturing_supply_sources_tenant_branch", "manufacturing_supply_sources",
        ["tenant_id", "branch_id", "status"],
    )

    # ── Meters ───────────────────────────────────────────────────────────────
    op.create_table(
        "manufacturing_meters",
        sa.Column("id", UUID, primary_key=True),
        _tenant(),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_id", UUID, sa.ForeignKey("manufacturing_supply_sources.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("meter_ref", sa.String(100), nullable=False),
        sa.Column("serial_number", sa.String(100), nullable=True),
        sa.Column("unit", sa.String(10), nullable=False, server_default="m3"),
        sa.Column("opening_reading", sa.Numeric(18, 3), nullable=False, server_default="0"),
        sa.Column("calibration_date", sa.Date(), nullable=True),
        sa.Column("calibration_due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("replaces_meter_id", UUID, sa.ForeignKey("manufacturing_meters.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        *_stamps(),
        sa.UniqueConstraint("tenant_id", "source_id", "meter_ref", name="uq_manufacturing_meters_tenant_source_ref"),
    )
    op.create_index(
        "ix_manufacturing_meters_tenant_branch", "manufacturing_meters",
        ["tenant_id", "branch_id", "status"],
    )

    # ── Meter readings ───────────────────────────────────────────────────────
    op.create_table(
        "manufacturing_meter_readings",
        sa.Column("id", UUID, primary_key=True),
        _tenant(),
        sa.Column("meter_id", UUID, sa.ForeignKey("manufacturing_meters.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reading_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reading_type", sa.String(20), nullable=False, server_default="normal"),
        sa.Column("previous_reading", sa.Numeric(18, 3), nullable=False),
        sa.Column("current_reading", sa.Numeric(18, 3), nullable=False),
        sa.Column("consumption", sa.Numeric(18, 3), nullable=False),
        sa.Column("consumption_base", sa.Numeric(18, 3), nullable=False),
        sa.Column("unit", sa.String(10), nullable=False, server_default="m3"),
        _user("operator_id"),
        sa.Column("evidence_url", sa.String(500), nullable=True),
        _user("reviewed_by"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        *_stamps(),
        sa.UniqueConstraint("tenant_id", "meter_id", "reading_at", name="uq_manufacturing_readings_meter_time"),
    )
    op.create_index(
        "ix_manufacturing_readings_tenant_meter_time", "manufacturing_meter_readings",
        ["tenant_id", "meter_id", "reading_at"],
    )
    op.create_index(
        "ix_manufacturing_readings_tenant_status", "manufacturing_meter_readings",
        ["tenant_id", "status"],
    )

    # ── Water intake ─────────────────────────────────────────────────────────
    op.create_table(
        "manufacturing_material_intakes",
        sa.Column("id", UUID, primary_key=True),
        _tenant(),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_id", UUID, sa.ForeignKey("manufacturing_supply_sources.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("meter_id", UUID, sa.ForeignKey("manufacturing_meters.id", ondelete="SET NULL"), nullable=True),
        sa.Column("meter_reading_id", UUID, sa.ForeignKey("manufacturing_meter_readings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("intake_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("product_id", UUID, sa.ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quantity", sa.Numeric(18, 3), nullable=False),
        sa.Column("unit", sa.String(10), nullable=False, server_default="L"),
        sa.Column("quantity_base", sa.Numeric(18, 3), nullable=False),
        sa.Column("storage_ref", sa.String(100), nullable=True),
        sa.Column("storage_capacity", sa.Numeric(18, 3), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="recorded"),
        _user("recorded_by"),
        sa.Column("notes", sa.Text(), nullable=True),
        *_stamps(),
    )
    op.create_index(
        "ix_manufacturing_intakes_tenant_branch_time", "manufacturing_material_intakes",
        ["tenant_id", "branch_id", "intake_at"],
    )
    op.create_index(
        "ix_manufacturing_intakes_tenant_source_time", "manufacturing_material_intakes",
        ["tenant_id", "source_id", "intake_at"],
    )

    # ── Water balance ────────────────────────────────────────────────────────
    op.create_table(
        "manufacturing_usage_entries",
        sa.Column("id", UUID, primary_key=True),
        _tenant(),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("period_date", sa.Date(), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("resource", sa.String(20), nullable=False, server_default="water"),
        sa.Column("quantity_base", sa.Numeric(18, 3), nullable=False),
        sa.Column("source_id", UUID, sa.ForeignKey("manufacturing_supply_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("meter_reading_id", UUID, sa.ForeignKey("manufacturing_meter_readings.id", ondelete="SET NULL"), nullable=True),
        _user("recorded_by"),
        sa.Column("notes", sa.Text(), nullable=True),
        *_stamps(),
    )
    op.create_index(
        "ix_manufacturing_usage_tenant_branch_date", "manufacturing_usage_entries",
        ["tenant_id", "branch_id", "period_date"],
    )
    op.create_index(
        "ix_manufacturing_usage_tenant_category", "manufacturing_usage_entries",
        ["tenant_id", "category"],
    )

    # ── SKU profiles ─────────────────────────────────────────────────────────
    op.create_table(
        "manufacturing_sku_profiles",
        sa.Column("id", UUID, primary_key=True),
        _tenant(),
        sa.Column("product_id", UUID, sa.ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nominal_volume_ml", sa.Numeric(14, 3), nullable=True),
        sa.Column("packaging_type", sa.String(60), nullable=True),
        sa.Column("container_model", sa.String(20), nullable=False, server_default="non_returnable"),
        sa.Column("is_returnable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("container_asset_type", sa.String(60), nullable=True),
        sa.Column("batch_tracking", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("expiry_policy_days", sa.Integer(), nullable=True),
        sa.Column("quality_spec_ref", sa.String(255), nullable=True),
        sa.Column("default_bom_id", UUID, sa.ForeignKey("manufacturing_boms.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_stamps(),
        sa.UniqueConstraint("tenant_id", "product_id", name="uq_manufacturing_sku_tenant_product"),
    )
    op.create_index(
        "ix_manufacturing_sku_tenant_active", "manufacturing_sku_profiles",
        ["tenant_id", "is_active"],
    )


def downgrade() -> None:
    op.drop_index("ix_manufacturing_sku_tenant_active", "manufacturing_sku_profiles")
    op.drop_table("manufacturing_sku_profiles")
    op.drop_index("ix_manufacturing_usage_tenant_category", "manufacturing_usage_entries")
    op.drop_index("ix_manufacturing_usage_tenant_branch_date", "manufacturing_usage_entries")
    op.drop_table("manufacturing_usage_entries")
    op.drop_index("ix_manufacturing_intakes_tenant_source_time", "manufacturing_material_intakes")
    op.drop_index("ix_manufacturing_intakes_tenant_branch_time", "manufacturing_material_intakes")
    op.drop_table("manufacturing_material_intakes")
    op.drop_index("ix_manufacturing_readings_tenant_status", "manufacturing_meter_readings")
    op.drop_index("ix_manufacturing_readings_tenant_meter_time", "manufacturing_meter_readings")
    op.drop_table("manufacturing_meter_readings")
    op.drop_index("ix_manufacturing_meters_tenant_branch", "manufacturing_meters")
    op.drop_table("manufacturing_meters")
    op.drop_index("ix_manufacturing_supply_sources_tenant_branch", "manufacturing_supply_sources")
    op.drop_table("manufacturing_supply_sources")

    op.drop_index("ix_manufacturing_boms_tenant_status", "manufacturing_boms")
    op.drop_index("uq_manufacturing_boms_tenant_product_version", "manufacturing_boms")
    op.create_unique_constraint(
        "uq_manufacturing_boms_tenant_product_name", "manufacturing_boms",
        ["tenant_id", "product_id", "name"],
    )
    op.drop_column("manufacturing_bom_items", "unit_cost")
    op.drop_column("manufacturing_bom_items", "unit_of_measure")
    op.drop_column("manufacturing_boms", "approved_at")
    op.drop_column("manufacturing_boms", "approved_by")
    op.drop_column("manufacturing_boms", "effective_to")
    op.drop_column("manufacturing_boms", "effective_from")
    op.drop_column("manufacturing_boms", "status")
    op.drop_column("manufacturing_boms", "version")
