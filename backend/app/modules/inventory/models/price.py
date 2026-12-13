"""Selling prices: one row per price that exists, the most specific one wins (sales/service/unit_price.py resolves them).

A row is keyed by product, optional variant, optional package, optional branch and mode (retail / wholesale). Branch rows are
overrides: a branch stores only the prices that differ, everything else falls back to the business default (branch_id NULL).
Amounts are whole minor units of the business's base currency (RWF francs, USD cents); nothing is ever divided.

The default rows and the branch rows for loose units mirror the product, variant, package and branch-setting columns (kept in
step by inventory/service/prices.py on every flush), so screens that read those columns stay right. Branch prices for a package
exist only here. Every change of an amount writes an InventoryPriceChange (who, when, branch, old, new).
"""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

PRICE_MODES = ("retail", "wholesale")


class InventoryPrice(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "inventory_prices"
    __table_args__ = (
        UniqueConstraint("product_id", "variant_id", "packaging_id", "branch_id", "mode", name="uq_inventory_price_key",
                         postgresql_nulls_not_distinct=True),
        Index("ix_inventory_prices_tenant_product", "tenant_id", "product_id"),
        Index("ix_inventory_prices_tenant_branch", "tenant_id", "branch_id"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_product_variants.id", ondelete="CASCADE"))
    packaging_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_product_packaging.id", ondelete="CASCADE"))
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"))
    mode: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)  # minor units of the base currency
    wholesale_min_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))  # in the row's selling unit (packages for a package row)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class InventoryPriceChange(UUIDPKMixin, TenantScopedMixin, Base):
    """The audit trail of every price: who changed which amount, where, from what to what. Never edited."""
    __tablename__ = "inventory_price_changes"
    __table_args__ = (Index("ix_inventory_price_changes_tenant_product", "tenant_id", "product_id", "changed_at"),)

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    packaging_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    mode: Mapped[str] = mapped_column(String(10), nullable=False)
    old_amount: Mapped[int | None] = mapped_column(BigInteger)
    new_amount: Mapped[int | None] = mapped_column(BigInteger)  # None: the price was removed (falls back to the default)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
