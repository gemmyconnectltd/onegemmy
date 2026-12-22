import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import UUIDPKMixin


class OrderItem(UUIDPKMixin, Base):
    __tablename__ = "sales_order_items"

    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True
    )
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_product_variants.id", ondelete="SET NULL"), nullable=True
    )
    requested_serial_ids: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(100), nullable=True)
    variant_attributes: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(12, 3), nullable=False, default=1)
    discount: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    line_total: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    # Snapshotted from product/variant cost when the sale completes, so a later cost edit
    # doesn't retroactively change this line's historical COGS.
    cost_at_sale: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    # The batch the seller picked by hand (None: released batches first-expiry-first-out). What was actually used is in batch allocations.
    requested_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # Tax snapshot, frozen when the line is priced. NULL on documents created before line-level VAT existed.
    tax_treatment: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tax_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    tax_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4), nullable=True)
    taxable_base: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # The approved VAT rule version that set this line's rate (Tax Management); None for lines priced before rule versions.
    tax_rule_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # Sold by the package (e.g. 1 Carton of 6): `quantity` stays in base units (6) for stock, cost and returns; these keep what was
    # sold, as sold, so a later packaging or price edit never changes this line. NULL: sold in the base unit.
    packaging_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    unit_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    units_per_package: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    package_quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    package_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    # The selling price this line was charged at (inventory_prices row) and where it came from: branch, default, derived
    # (base units × package size) or manual (typed by someone allowed to). None on lines from before prices were recorded.
    price_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    price_source: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # Sold with a manufacturing sale option (Refill / New container): which one, as it was at the sale. materials_cost_at_sale is the
    # per-unit cost of the option's materials (part of cost_at_sale, credited to Raw Materials 1210); sale_option_materials keeps
    # what each unit took ({"made_at_sale": bool, "materials": [{"product_id", "name", "quantity", "unit_cost"}]}).
    sale_option_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    sale_option_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sale_option_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    sale_option_materials: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    materials_cost_at_sale: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    order = relationship("Order", back_populates="items")
    product = relationship("Product", foreign_keys=[product_id], lazy="joined")
    variant = relationship("ProductVariant", foreign_keys=[variant_id], lazy="joined")
    return_items = relationship("ReturnItem", back_populates="order_item", lazy="selectin")

    __table_args__ = (
        Index("ix_sales_order_items_order_id", "order_id"),
        Index("ix_sales_order_items_product_id", "product_id"),
        Index("ix_sales_order_items_variant_id", "variant_id"),
    )
