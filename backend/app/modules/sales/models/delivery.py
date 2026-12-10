"""Delivery and proof of delivery.

order → pick/load (SKU, batch, quantity, containers) → dispatch (vehicle, driver, route, delivery note) → delivered with proof (quantities,
signature or photo) or an exception (short, refused, damaged, failed — with a reason, authorised by someone else) → empties and payment
collected → closed. A delivery can't be closed without proof of delivery or an authorised exception. Drivers see only their own deliveries.
"""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

DELIVERY_STATUSES = ("planned", "loaded", "dispatched", "delivered", "exception", "closed", "cancelled")
EXCEPTION_TYPES = ("short", "refused", "damaged", "failed")


class Delivery(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "sales_deliveries"

    delivery_number: Mapped[str] = mapped_column(String(30), nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="planned", server_default="planned")
    vehicle: Mapped[str | None] = mapped_column(String(60), nullable=True)
    driver_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    route: Mapped[str | None] = mapped_column(String(120), nullable=True)
    delivery_note: Mapped[str | None] = mapped_column(String(60), nullable=True)
    loaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pod_received_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pod_signature_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pod_photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    exception_type: Mapped[str | None] = mapped_column(String(10), nullable=True)
    exception_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    exception_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    exception_approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    empties_collected: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    payment_collected: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    lines = relationship("DeliveryLine", back_populates="delivery", lazy="selectin", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("tenant_id", "delivery_number", name="uq_deliveries_tenant_number"),
        Index("ix_deliveries_tenant_status", "tenant_id", "status"),
        Index("ix_deliveries_driver", "tenant_id", "driver_id"),
    )


class DeliveryLine(UUIDPKMixin, Base):
    __tablename__ = "sales_delivery_lines"

    delivery_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_deliveries.id", ondelete="CASCADE"), nullable=False)
    order_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_order_items.id", ondelete="SET NULL"), nullable=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True)
    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_batches.id", ondelete="SET NULL"), nullable=True)
    batch_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    delivered_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    containers: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    delivery = relationship("Delivery", back_populates="lines")

    __table_args__ = (Index("ix_delivery_lines_delivery", "delivery_id"),)
