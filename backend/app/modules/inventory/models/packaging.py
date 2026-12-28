import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin


class ProductPackaging(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One way a product is packed, e.g. Carton = 6 pieces or Bundle = 30 kg. Stock is always kept in the product's base unit
    (`Product.unit_id`); a package only says how many base units it holds, and may carry its own barcode and exact prices.

    A package already used on a sale, purchase or adjustment keeps its size and unit forever (those lines hold their own snapshot
    too): to change the size, archive it and add a new one."""
    __tablename__ = "inventory_product_packaging"

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False)
    unit_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_units.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    units_per_package: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Exact prices for one whole package. None: the package is priced as its base units (retail) or not sold at wholesale.
    retail_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    wholesale_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    wholesale_min_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)  # in packages
    # The package purchase orders receive by default (kept in step with Product.purchase_unit_id / conversion_factor).
    is_purchase_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    can_sell: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    can_purchase: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    unit = relationship("Unit", lazy="joined")

    __table_args__ = (
        Index("ix_inventory_product_packaging_product", "product_id"),
        Index("uq_inventory_product_packaging_name", "product_id", func.lower(func.btrim(name)), unique=True, postgresql_where=text("is_active")),
        Index("uq_inventory_product_packaging_barcode", "tenant_id", "barcode", unique=True, postgresql_where=text("is_active AND barcode IS NOT NULL")),
    )


ADJUSTMENT_REASONS = ("damaged", "expired", "lost", "theft", "found", "count_correction", "opening_stock", "internal_use", "sample", "spillage", "preparation_waste", "returned_food", "other")
ADJUSTMENT_STATUSES = ("pending", "posted", "rejected", "cancelled")


class StockAdjustment(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A stock adjustment document: a reasoned increase or decrease of one item in one place. Stock moves only when it is posted
    (straight away, or once approved in Approvals where the business requires it); posting writes the stock movement and the journal."""
    __tablename__ = "inventory_stock_adjustments"

    number: Mapped[str] = mapped_column(String(30), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_product_variants.id", ondelete="CASCADE"), nullable=True)
    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_warehouses.id", ondelete="SET NULL"), nullable=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)  # increase | decrease
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)  # base units, always positive
    # What was entered, kept as entered: e.g. 2 Cartons of 6.
    packaging_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_product_packaging.id", ondelete="SET NULL"), nullable=True)
    unit_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    units_per_package: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    package_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    reason: Mapped[str] = mapped_column(String(30), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    attachment_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    stock_before: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)  # set when posted
    stock_after: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    requested_by_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    warehouse = relationship("Warehouse", lazy="joined")

    __table_args__ = (
        Index("uq_inventory_stock_adjustments_number", "tenant_id", "number", unique=True),
        Index("ix_inventory_stock_adjustments_tenant_status", "tenant_id", "status", "created_at"),
        Index("ix_inventory_stock_adjustments_product", "product_id"),
    )
