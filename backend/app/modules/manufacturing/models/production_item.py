import uuid
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Index, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin


class ProductionItem(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "manufacturing_production_items"

    production_order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_production_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True
    )
    product_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    wastage_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=0, server_default="0")
    # Total quantity for the whole order (not per unit). From the BOM: bom_qty_per_unit × planned units.
    quantity_required: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=1)
    bom_qty_per_unit: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    # A row added or changed by hand away from the BOM: kept as a recorded variance.
    is_variance: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    damaged_qty: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0, server_default="0")
    issued_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # Issued to the order (material issuance), consumed by its runs (actual consumption) and returned unused.
    issued_qty: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0, server_default="0")
    actual_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    returned_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0, server_default="0")
    unit_of_measure: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_optional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # The recipe's expected wastage for this line (BOM wastage %); a planned wastage that matches it is not a variance.
    expected_wastage: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0, server_default="0")

    product = relationship("Product", lazy="joined")
    production_order = relationship("ProductionOrder", back_populates="items")

    __table_args__ = (
        Index("ix_manufacturing_items_order_id", "production_order_id"),
        Index("ix_manufacturing_items_product_id", "product_id"),
    )
