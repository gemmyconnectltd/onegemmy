import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Index, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import DocumentCurrencyMixin, TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin


class Return(UUIDPKMixin, TenantScopedMixin, TimestampMixin, DocumentCurrencyMixin, Base):
    __tablename__ = "sales_returns"

    return_number: Mapped[str] = mapped_column(String(50), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    refund_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    # A return reverses a historical sale, so it carries the ORIGINAL order's currency and frozen
    # rate (never today's); this is the refund's base-currency value at that rate.
    base_refund_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # Pharmacy: the insurer's part of refund_amount. It comes off the claim and is never paid out to the customer.
    insurance_refund_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Pending")
    return_date: Mapped[date] = mapped_column(Date, nullable=False)
    # credit_note: the value stays as credit on the customer's account. cash / bank / mobile: it is also paid out from that account.
    refund_method: Mapped[str] = mapped_column(String(20), nullable=False, default="credit_note", server_default="credit_note")

    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sales_orders.id", ondelete="SET NULL"), nullable=True
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sales_customers.id", ondelete="SET NULL"), nullable=True
    )
    # Who recorded the return and who approved it: segregation of duties keeps them different people.
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    processed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    order = relationship("Order", back_populates="returns", lazy="joined")
    customer = relationship("Customer", back_populates="returns", lazy="joined")
    processor = relationship("User", foreign_keys=[processed_by], lazy="joined")
    items = relationship("ReturnItem", back_populates="return_", lazy="selectin", cascade="all, delete-orphan")

    __table_args__ = (
        Index("uq_sales_returns_tenant_number", "tenant_id", "return_number", unique=True),
        Index("ix_sales_returns_tenant_id", "tenant_id"),
        Index("ix_sales_returns_order_id", "order_id"),
        Index("ix_sales_returns_tenant_status", "tenant_id", "status"),
    )
