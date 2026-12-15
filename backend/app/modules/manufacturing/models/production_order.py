import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin


class ProductionOrder(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "manufacturing_production_orders"

    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    order_number: Mapped[str] = mapped_column(String(50), nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True
    )
    product_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The approved BOM version the components were loaded from (kept even if that BOM is later archived).
    bom_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("manufacturing_boms.id", ondelete="SET NULL"), nullable=True)
    bom_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bom_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shift: Mapped[str | None] = mapped_column(String(30), nullable=True)
    line_equipment: Mapped[str | None] = mapped_column(String(120), nullable=True)
    planned_litres: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    water_allocation_litres: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    operator_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    supervisor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # Who did each step of draft → submitted → approved → in_progress → completed → reconciled → closed (or cancelled).
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reconciled_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Actuals captured at completion, reconciled against the plan.
    good_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rejected_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_water_litres: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    downtime_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    variance_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reconciliation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    material_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # Newer workflows (each used only once the business switches it on in Manufacturing › Settings).
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="standard", server_default="standard")  # standard | rework
    rework_of_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="SET NULL"), nullable=True)
    work_centre_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("manufacturing_work_centres.id", ondelete="SET NULL"), nullable=True)
    planned_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    planned_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    crew_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Output so far, over every run (partial production); the legacy single completion fills good_qty / rejected_qty as before.
    produced_good_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    produced_rejected_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    cancelled_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    completion_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    estimated_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    labour_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    machine_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    overhead_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    byproduct_credit: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    total_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="normal", server_default="normal")  # low | normal | high | urgent
    responsible_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # A warehouse of the order's branch to take materials from and put output in; empty = the branch's own warehouse, as always.
    production_warehouse_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_warehouses.id", ondelete="SET NULL"), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pause_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    product = relationship("Product", lazy="joined")
    items = relationship(
        "ProductionItem", back_populates="production_order", lazy="selectin", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_production_tenant_branch_completed", "tenant_id", "branch_id", "completed_at"),
        Index("ix_manufacturing_orders_tenant_status", "tenant_id", "status"),
        UniqueConstraint("tenant_id", "order_number", name="uq_manufacturing_orders_tenant_number"),
    )
