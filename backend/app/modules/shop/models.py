"""Pesaa Shop tables (migration c4e8b2d6f1a7). Products, prices, stock, customers and orders stay in their own modules; these only hold
what the online shop adds: its settings, customer logins and saved addresses, phone login codes, and how an order is to be delivered."""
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
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)


class ShopSettings(TimestampMixin, Base):
    """One row per business, made the first time its settings are saved (absent = the defaults below)."""
    __tablename__ = "shop_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    is_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    description: Mapped[str | None] = mapped_column(Text)
    banner_title: Mapped[str | None] = mapped_column(String(120))
    banner_text: Mapped[str | None] = mapped_column(String(300))
    contact_phone: Mapped[str | None] = mapped_column(String(50))
    contact_email: Mapped[str | None] = mapped_column(String(255))
    contact_address: Mapped[str | None] = mapped_column(String(500))
    delivery_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    delivery_note: Mapped[str | None] = mapped_column(String(300))
    pickup_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    pickup_branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"))
    pickup_note: Mapped[str | None] = mapped_column(String(300))
    policies: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ShopCustomerAccount(UUIDPKMixin, TimestampMixin, Base):
    """A customer's login to one business's shop (never a staff user). Linked to that business's Customer record."""
    __tablename__ = "shop_customer_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "phone", name="uq_shop_customer_phone"),
        Index("uq_shop_customer_email", "tenant_id", func.lower(text("email")), unique=True, postgresql_where=text("email IS NOT NULL")),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_customers.id", ondelete="SET NULL"))
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ShopCustomerAddress(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "shop_customer_addresses"

    tenant_id: Mapped[uuid.UUID] = _tenant()
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("shop_customer_accounts.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    label: Mapped[str | None] = mapped_column(String(60))
    address: Mapped[str] = mapped_column(String(300), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    instructions: Mapped[str | None] = mapped_column(String(500))
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class ShopLoginCode(UUIDPKMixin, Base):
    """A one-time code sent to a phone (only its hash is kept); valid for 10 minutes and 5 tries."""
    __tablename__ = "shop_login_codes"
    __table_args__ = (Index("ix_shop_login_codes_tenant_phone", "tenant_id", "phone"),)

    tenant_id: Mapped[uuid.UUID] = _tenant()
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ShopOrder(Base):
    """How a shop order is to reach the customer, and who placed it. The order itself is an ordinary sales order."""
    __tablename__ = "shop_orders"
    __table_args__ = (Index("ix_shop_orders_tenant_account", "tenant_id", "account_id"),)

    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_orders.id", ondelete="CASCADE"), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = _tenant()
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("shop_customer_accounts.id", ondelete="SET NULL"))
    method: Mapped[str] = mapped_column(String(10), nullable=False)  # delivery | pickup
    contact_name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(30), nullable=False)
    contact_email: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(String(300))
    city: Mapped[str | None] = mapped_column(String(100))
    instructions: Mapped[str | None] = mapped_column(String(500))
    pickup_branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"))
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
