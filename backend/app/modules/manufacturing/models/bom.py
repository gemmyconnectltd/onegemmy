import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

# A BOM version is agreed or not; only Approved versions may be chosen for a production order.
BOM_STATUSES = ("Draft", "Approved", "Archived")


class BillOfMaterial(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A reusable, version-controlled recipe: the components a finished product is built from.

    Distinct from a `ProductionOrder`'s own `items`, which are a one-off snapshot for that specific work order and
    don't feed back into this. Successive versions of the same product's BOM share a product and differ by `version`;
    only an approved version is effective for production.
    """

    __tablename__ = "manufacturing_boms"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Draft", server_default="Draft")
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True
    )
    product_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    product = relationship("Product", lazy="joined")
    items = relationship(
        "BillOfMaterialItem", back_populates="bom", lazy="selectin", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_manufacturing_boms_tenant_product", "tenant_id", "product_id"),
        Index("ix_manufacturing_boms_tenant_status", "tenant_id", "status"),
        Index("uq_manufacturing_boms_tenant_product_version", "tenant_id", "product_id", "version", unique=True),
    )


class BillOfMaterialItem(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "manufacturing_bom_items"

    bom_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_boms.id", ondelete="CASCADE"), nullable=False
    )
    component_product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True
    )
    component_product_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    quantity_required: Mapped[int] = mapped_column(Integer, default=1)
    unit_of_measure: Mapped[str | None] = mapped_column(String(20), nullable=True)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)

    component_product = relationship("Product", lazy="joined")
    bom = relationship("BillOfMaterial", back_populates="items")

    __table_args__ = (
        Index("ix_manufacturing_bom_items_bom_id", "bom_id"),
        Index("ix_manufacturing_bom_items_component_id", "component_product_id"),
    )
