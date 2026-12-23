import uuid
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

# Refill: the customer brings the container. New container: the business supplies it (its materials list says which).
SALE_OPTION_KINDS = ("refill", "exchange", "new_container")


class ManufacturingSaleOption(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One way of selling a manufactured product (e.g. 20 L water as a Refill or with a New container): its own price, and the
    packaging and consumables taken from stock with each unit sold. The product itself (its stock, cost and tax) stays one product."""

    __tablename__ = "manufacturing_sale_options"

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="refill")
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    materials = relationship("ManufacturingSaleOptionMaterial", lazy="selectin", cascade="all, delete-orphan",
                             order_by="ManufacturingSaleOptionMaterial.created_at")

    __table_args__ = (Index("ix_mfg_sale_options_product", "tenant_id", "product_id"),)


class ManufacturingSaleOptionMaterial(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A material (a cap, a seal, a new jerrycan) taken from the sale's warehouse for each unit sold with this option, or, when
    ``comes_back``, received into it (the customer's empty bottle handed in for a full one in an exchange)."""

    __tablename__ = "manufacturing_sale_option_materials"

    option_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("manufacturing_sale_options.id", ondelete="CASCADE"), nullable=False,
                                                 index=True)
    material_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="RESTRICT"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=1)
    comes_back: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
