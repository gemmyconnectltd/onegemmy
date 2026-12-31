import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin


class Product(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "inventory_products"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(100))
    barcode: Mapped[str | None] = mapped_column(String(100))
    subcategory: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(500))
    price: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    # Wholesale channel: its own price (None = not sold at wholesale) and the least quantity sold at it. Same stock as retail.
    wholesale_price: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    wholesale_min_qty: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    cost: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    stock: Mapped[float] = mapped_column(Numeric(14, 3), default=0)
    min_stock: Mapped[float] = mapped_column(Numeric(14, 3), default=0)
    is_active: Mapped[bool] = mapped_column(default=True)
    # Pesaa Shop: offered in the business's online shop (default yes), and shown among its featured products.
    sell_online: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    featured_online: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # What the item is for. Only finished goods and services are sold; raw materials, packaging and returnable assets are not.
    item_type: Mapped[str] = mapped_column(String(20), nullable=False, default="finished_good", server_default="finished_good")
    has_variants: Mapped[bool] = mapped_column(Boolean, default=False)
    tracks_serials: Mapped[bool] = mapped_column(Boolean, default=False)
    # Pharmacies: stock comes in only with a batch number and expiry date (service/lots.py).
    tracks_expiry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    sale_by_weight: Mapped[bool] = mapped_column(Boolean, default=False)
    conversion_factor: Mapped[float] = mapped_column(Numeric(14, 3), default=1)
    promo_price: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    promo_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # VAT: NULL = not reviewed yet (priced as standard-rated, as before classification existed).
    vat_treatment: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tax_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    vat_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)  # why a product is zero-rated, exempt or out of scope
    vat_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    vat_reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_categories.id", ondelete="SET NULL"), nullable=True
    )
    brand_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_brands.id", ondelete="SET NULL"), nullable=True
    )
    unit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_units.id", ondelete="SET NULL"), nullable=True
    )
    sale_unit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_units.id", ondelete="SET NULL"), nullable=True
    )
    purchase_unit_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_units.id", ondelete="SET NULL"), nullable=True
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_suppliers.id", ondelete="SET NULL"), nullable=True
    )

    category = relationship("Category", back_populates="products", lazy="joined")
    brand = relationship("Brand", back_populates="products", lazy="joined")
    unit = relationship("Unit", foreign_keys=[unit_id], back_populates="products", lazy="joined")
    sale_unit = relationship("Unit", foreign_keys=[sale_unit_id], lazy="joined")
    purchase_unit = relationship("Unit", foreign_keys=[purchase_unit_id], lazy="joined")
    supplier = relationship("Supplier", back_populates="products", lazy="joined")
    variants = relationship("ProductVariant", back_populates="product", lazy="selectin", cascade="all, delete-orphan")
    # Active packages (Carton = 6 pieces), largest first: read-only here, managed in service/packaging.py.
    packages = relationship("ProductPackaging", primaryjoin="and_(ProductPackaging.product_id == Product.id, ProductPackaging.is_active.is_(True))",
                            order_by="ProductPackaging.units_per_package.desc()", lazy="selectin", viewonly=True)
    # Serials can run to thousands per product and no product response includes them; the serial endpoints query them.
    serials = relationship("ProductSerial", back_populates="product", lazy="select", cascade="all, delete-orphan")

    __table_args__ = (Index("ix_inventory_products_tenant_category_name", "tenant_id", "category_id", "name", "id"),)
