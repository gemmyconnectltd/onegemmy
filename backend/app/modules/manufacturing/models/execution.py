"""Production execution records for the newer workflows: output runs, material moves, conversion costs, work centres, stages and the
secondary outputs of a recipe. Each row is a fact that happened (or a setting); posted records are never edited, only reversed."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

MOVE_KINDS = ("issue", "return", "consume", "wastage", "damage")
COST_KINDS = ("labour", "machine", "overhead")
COST_BASES = ("per_hour", "per_unit", "per_order", "percent_of_material")
CENTRE_KINDS = ("line", "machine", "workstation", "team")
STAGE_STATUSES = ("pending", "in_progress", "done", "skipped")


def _fk(table: str, *, nullable: bool = True, ondelete: str = "SET NULL"):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


class WorkCentre(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A line, machine, workstation or team work orders are planned on."""
    __tablename__ = "manufacturing_work_centres"

    branch_id: Mapped[uuid.UUID | None] = _fk("branches")
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="line", server_default="line")
    capacity_per_hour: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    max_parallel: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    hours_per_day: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=8, server_default="8")
    working_days: Mapped[str] = mapped_column(String(20), nullable=False, default="1,2,3,4,5,6", server_default="1,2,3,4,5,6")
    cost_rate_per_hour: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class Downtime(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A period a work centre can't produce (maintenance, breakdown, holiday)."""
    __tablename__ = "manufacturing_downtimes"

    work_centre_id: Mapped[uuid.UUID] = _fk("manufacturing_work_centres", nullable=False, ondelete="CASCADE")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="maintenance", server_default="maintenance")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = _fk("users")


class ProductionOutput(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One output run of a work order: its good and rejected units, the batch they went to, and everything it cost."""
    __tablename__ = "manufacturing_outputs"

    production_order_id: Mapped[uuid.UUID] = _fk("manufacturing_production_orders", nullable=False, ondelete="CASCADE")
    run_number: Mapped[int] = mapped_column(Integer, nullable=False)
    good_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    rejected_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    batch_id: Mapped[uuid.UUID | None] = _fk("inventory_batches")
    warehouse_id: Mapped[uuid.UUID | None] = _fk("inventory_warehouses")
    material_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    labour_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    machine_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    overhead_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    byproduct_credit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    total_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0, server_default="0")
    downtime_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_final: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    recorded_by: Mapped[uuid.UUID | None] = _fk("users")


class MaterialMove(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A material issued to, consumed by, wasted, damaged in or returned from a work order (per line, per run)."""
    __tablename__ = "manufacturing_material_moves"

    production_order_id: Mapped[uuid.UUID] = _fk("manufacturing_production_orders", nullable=False, ondelete="CASCADE")
    item_id: Mapped[uuid.UUID | None] = _fk("manufacturing_production_items")
    output_id: Mapped[uuid.UUID | None] = _fk("manufacturing_outputs")
    product_id: Mapped[uuid.UUID | None] = _fk("inventory_products")
    warehouse_id: Mapped[uuid.UUID | None] = _fk("inventory_warehouses")
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    planned_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0, server_default="0")
    cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    # Consumed out of material already issued to the order (work in progress), not straight from stock.
    from_wip: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = _fk("users")


class CostRate(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A labour, machine or overhead rate: per hour, per unit, per order or a percentage of material cost."""
    __tablename__ = "manufacturing_cost_rates"

    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    basis: Mapped[str] = mapped_column(String(20), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    work_centre_id: Mapped[uuid.UUID | None] = _fk("manufacturing_work_centres")
    branch_id: Mapped[uuid.UUID | None] = _fk("branches")
    auto_apply: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class CostEntry(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A conversion cost a run absorbed: hours × rate, units × rate, a flat amount per order or a share of material cost."""
    __tablename__ = "manufacturing_cost_entries"

    production_order_id: Mapped[uuid.UUID] = _fk("manufacturing_production_orders", nullable=False, ondelete="CASCADE")
    output_id: Mapped[uuid.UUID | None] = _fk("manufacturing_outputs")
    rate_id: Mapped[uuid.UUID | None] = _fk("manufacturing_cost_rates")
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    basis: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0, server_default="0")
    rate: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0, server_default="0")
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    created_by: Mapped[uuid.UUID | None] = _fk("users")


class BomOperation(UUIDPKMixin, TimestampMixin, Base):
    """A production stage of a recipe (mixing, baking, cooling, packing), in order, with its standard time."""
    __tablename__ = "manufacturing_bom_operations"

    bom_id: Mapped[uuid.UUID] = _fk("manufacturing_boms", nullable=False, ondelete="CASCADE")
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    work_centre_id: Mapped[uuid.UUID | None] = _fk("manufacturing_work_centres")
    minutes_per_unit: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=0, server_default="0")
    setup_minutes: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0, server_default="0")


class OrderStage(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A stage of one work order and how it went."""
    __tablename__ = "manufacturing_order_stages"

    production_order_id: Mapped[uuid.UUID] = _fk("manufacturing_production_orders", nullable=False, ondelete="CASCADE")
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    work_centre_id: Mapped[uuid.UUID | None] = _fk("manufacturing_work_centres")
    planned_minutes: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending", server_default="pending")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    good_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rejected_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    operator_id: Mapped[uuid.UUID | None] = _fk("users")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class BomOutput(UUIDPKMixin, TimestampMixin, Base):
    """A by-product (valued at its own cost, reducing the main product's cost) or co-product (taking a share of the run's cost)."""
    __tablename__ = "manufacturing_bom_outputs"

    bom_id: Mapped[uuid.UUID] = _fk("manufacturing_boms", nullable=False, ondelete="CASCADE")
    product_id: Mapped[uuid.UUID | None] = _fk("inventory_products")
    product_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    cost_share_percent: Mapped[Decimal | None] = mapped_column(Numeric(7, 4), nullable=True)

    product = relationship("Product", lazy="joined")


class ProductionPlan(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """What to make, when: lines of products, quantities and dates, checked for materials and capacity, then turned into work orders."""
    __tablename__ = "manufacturing_plans"

    branch_id: Mapped[uuid.UUID | None] = _fk("branches")
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="draft", server_default="draft")  # draft | approved | generated | cancelled
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = _fk("users")
    approved_by: Mapped[uuid.UUID | None] = _fk("users")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    lines = relationship("ProductionPlanLine", lazy="selectin", cascade="all, delete-orphan", order_by="ProductionPlanLine.created_at")


class ProductionPlanLine(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "manufacturing_plan_lines"

    plan_id: Mapped[uuid.UUID] = _fk("manufacturing_plans", nullable=False, ondelete="CASCADE")
    product_id: Mapped[uuid.UUID | None] = _fk("inventory_products")
    product_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bom_id: Mapped[uuid.UUID | None] = _fk("manufacturing_boms")
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    work_centre_id: Mapped[uuid.UUID | None] = _fk("manufacturing_work_centres")
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="normal", server_default="normal")
    source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    production_order_id: Mapped[uuid.UUID | None] = _fk("manufacturing_production_orders")
