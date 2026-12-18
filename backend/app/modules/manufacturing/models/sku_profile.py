import uuid
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

# How the container a SKU ships in is owned/returned. Never inferred from a product's name or volume.
CONTAINER_MODELS = (
    "non_returnable",
    "returnable",
    "company_owned",
    "franchise_owned",
    "customer_owned",
)
MAKE_MODES = ("ahead", "at_sale")


class ManufacturingSkuProfile(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """Manufacturing configuration layered on an existing inventory product.

    The product catalogue stays the single catalogue: SKU, name, brand, barcode, tax, prices and stock live on
    ``inventory_products``. This profile only adds the bottling-specific attributes the guide requires, so no
    second catalogue exists.
    """

    __tablename__ = "manufacturing_sku_profiles"

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False
    )
    # Nominal fill volume in millilitres (the comparable unit). 20 L = 20000, 18.9 L = 18900, 19 L = 19000.
    nominal_volume_ml: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    packaging_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    container_model: Mapped[str] = mapped_column(
        String(20), nullable=False, default="non_returnable", server_default="non_returnable"
    )
    is_returnable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    container_asset_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    batch_tracking: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    expiry_policy_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quality_spec_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    default_bom_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_boms.id", ondelete="SET NULL"), nullable=True
    )
    # Sold as a refill too: the product a customer buys when they bring their own container (its own price, recipe, stock
    # and quality release). The till asks "Refill or new container?" for this product. Optional.
    refill_product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True
    )
    # How it is made: "ahead" (production orders, its own stock and quality release) or "at_sale" (made when sold: no stock of its
    # own; the sale takes its approved recipe's materials). A refill is made when the customer brings the container.
    make_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="ahead", server_default="ahead")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    product = relationship("Product", lazy="joined", foreign_keys=[product_id])

    __table_args__ = (
        UniqueConstraint("tenant_id", "product_id", name="uq_manufacturing_sku_tenant_product"),
        Index("ix_manufacturing_sku_tenant_active", "tenant_id", "is_active"),
    )
