import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Numeric, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

# Where a batch stands. Only `released` quantity is available stock; everything else is held and cannot be sold, transferred or issued.
BATCH_STATUSES = ("pending_inspection", "released", "quarantined", "rejected", "rework")
BATCH_SOURCES = ("purchase", "production", "legacy", "return", "adjustment")


_NONE = "'00000000-0000-0000-0000-000000000000'::uuid"


class InventoryBatch(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A batch/lot of a product: received from a supplier, produced by a work order, or returned by a customer.

    `quantity_remaining` is the batch's *available* (released) quantity still in stock: it is the part of `Product.stock` that this
    batch holds. `qty_on_hold` is produced or returned quantity waiting for a quality decision (pending inspection, quarantine,
    rework); it is never part of `Product.stock`, so nothing can sell it. `qty_rejected` was scrapped."""
    __tablename__ = "inventory_batches"

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False
    )
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_product_variants.id", ondelete="SET NULL"), nullable=True
    )
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True
    )

    batch_number: Mapped[str] = mapped_column(String(100), nullable=False)
    # A supplier's batch in a pharmacy: its number may repeat per product and branch (service/lots.py). Other batch numbers are unique.
    is_lot: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_remaining: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    unit_cost: Mapped[float] = mapped_column(Numeric(14, 4), default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="released", server_default="released")
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="purchase", server_default="purchase")
    qty_on_hold: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False, default=0, server_default="0")
    qty_rejected: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False, default=0, server_default="0")
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    production_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_production_orders.id", ondelete="SET NULL"), nullable=True
    )
    # A returned or reworked batch points at the batch it came from, so a recall follows it.
    parent_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="SET NULL"), nullable=True)
    shift: Mapped[str | None] = mapped_column(String(30), nullable=True)
    operator_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # Who completed the work order that produced it: segregation of duties stops that person releasing it.
    produced_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    manufactured_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_suppliers.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # A medicine batch in quarantine (service/lot_control.py): why, what it was worth when it left stock, and the disposal waiting for
    # a manager's approval, if one was asked for.
    hold_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)
    hold_value: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    disposal_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    disposal_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    disposal_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disposal_requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL", name="fk_inventory_batches_disposal_requested_by"), nullable=True)

    product = relationship("Product", foreign_keys=[product_id], lazy="joined")
    variant = relationship("ProductVariant", foreign_keys=[variant_id], lazy="joined")
    supplier = relationship("Supplier", foreign_keys=[supplier_id], lazy="joined")

    __table_args__ = (
        Index("uq_inventory_batches_tenant_number", "tenant_id", "batch_number", unique=True, postgresql_where=text("NOT is_lot")),
        Index("uq_inventory_batches_lot", "tenant_id", "product_id", text(f"coalesce(variant_id, {_NONE})"), text(f"coalesce(branch_id, {_NONE})"),
              text("lower(batch_number)"), unique=True, postgresql_where=text("is_lot")),
        Index("ix_inventory_batches_tenant_product", "tenant_id", "product_id"),
        Index("ix_inventory_batches_expiry", "tenant_id", "expiry_date"),
        Index("ix_inventory_batches_tenant_status", "tenant_id", "status"),
        Index("ix_inventory_batches_production_order", "production_order_id"),
    )
