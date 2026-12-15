"""Quality release, batch traceability and material control for production.

* `BatchEvent` is the batch ledger: every change of a batch's quantities or status (produced on hold, released, held, rejected,
  reworked, sold, returned, issued to a work order), with before/after quantities, who, when, why and the business reference.
* `QualityCheck` is one test or inspection recorded on a batch. Limits are free text the business configures; none are hard-coded.
* `BatchAllocation` says which batch a sale line, a return line or a work order's material issue drew on (genealogy and FEFO).
* `MaterialReservation` holds components for an approved work order so two orders cannot plan on the same packaging.
"""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

CHECK_RESULTS = ("pending", "pass", "fail")


class BatchEvent(UUIDPKMixin, TenantScopedMixin, Base):
    __tablename__ = "inventory_batch_events"

    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # output | release | hold | reject | rework | sale | sale_reversed | return | issue | adjust | legacy
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    available_before: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    available_after: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    hold_before: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    hold_after: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reference_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_batch_events_batch", "batch_id", "created_at"), Index("ix_batch_events_tenant", "tenant_id", "created_at"))


class QualityCheck(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "manufacturing_quality_checks"

    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="CASCADE"), nullable=False)
    stage: Mapped[str] = mapped_column(String(20), nullable=False, default="finished", server_default="finished")  # raw_material | in_process | finished
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    method: Mapped[str | None] = mapped_column(String(255), nullable=True)
    result_value: Mapped[str | None] = mapped_column(String(100), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    acceptable_range: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sample_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    attachment_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    result: Mapped[str] = mapped_column(String(10), nullable=False, default="pending", server_default="pending")  # pending | pass | fail
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (Index("ix_quality_checks_batch", "batch_id"), Index("ix_quality_checks_tenant", "tenant_id", "result"))


class BatchAllocation(UUIDPKMixin, TenantScopedMixin, Base):
    __tablename__ = "inventory_batch_allocations"

    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="RESTRICT"), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # sale | issue | return
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0)
    order_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_order_items.id", ondelete="SET NULL"), nullable=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    return_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_return_items.id", ondelete="SET NULL"), nullable=True)
    production_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_production_orders.id", ondelete="SET NULL"), nullable=True)
    manual: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")  # picked by hand, not FEFO
    reversed_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_batch_alloc_batch", "batch_id"),
        Index("ix_batch_alloc_item", "order_item_id"),
        Index("ix_batch_alloc_order", "tenant_id", "order_id"),
        Index("ix_batch_alloc_wo", "production_order_id"),
    )


class MaterialReservation(UUIDPKMixin, TenantScopedMixin, Base):
    __tablename__ = "manufacturing_reservations"

    production_order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_production_orders.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="active", server_default="active")  # active | consumed | released
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # released automatically after this
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("ix_reservations_product_active", "tenant_id", "product_id", "status"), Index("ix_reservations_wo", "production_order_id"))
