import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    column,
    func,
    select,
    table,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship

from app.core.database import Base
from app.core.models import DocumentCurrencyMixin, TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin


class Order(UUIDPKMixin, TenantScopedMixin, TimestampMixin, DocumentCurrencyMixin, Base):
    __tablename__ = "sales_orders"

    credit_granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # retail | wholesale: which price list the sale was charged at (one shared stock either way).
    sales_channel: Mapped[str] = mapped_column(String(12), nullable=False, default="retail", server_default="retail")

    order_number: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Pending")
    subtotal: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    discount: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    tax: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    total: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    # Base-currency (tenant accounting currency) value of the four amounts above at this order's
    # frozen exchange_rate. subtotal/discount/tax/total/amount_paid are in `currency_code`.
    base_subtotal: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    base_discount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    base_tax: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    base_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    ordered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    client_order_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Archived sales are hidden from the default Sales History but stay in the books and every report; nothing is deleted.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    archive_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # POS payment capture — how the customer paid, what they handed over in
    # cash, and the change given back. Null for non-POS orders and for any
    # order placed before this was tracked.
    payment_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    amount_tendered: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    change_due: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)

    # Credit sales / partial payments. `amount_paid` is a running total, the
    # only place it is ever written is inside the same DB transaction as an
    # OrderPayment insert (see sales/service/order_payment.py) — so it can
    # never drift from SUM(payments). Payment status (Unpaid/PartiallyPaid/
    # Paid) and overdue-ness are deliberately NOT stored columns: they're
    # derived from amount_paid/total/due_date wherever they're needed
    # (OrderRead, repository filters), so there is exactly one source of
    # truth and no cached status that can go stale. `due_date` is only
    # meaningful once there's an outstanding balance; null otherwise.
    amount_paid: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Credit extended when the sale was completed (unpaid balance, base currency, frozen then). Payments that
    # reduce amount_paid later never change it, so "credit granted today" can be summed reliably for the
    # per-customer daily limit. Null on orders that predate the limit or had no credit.
    credit_base: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # A credit sale over the daily limit is saved as "Awaiting Approval" with nothing posted (no stock, ledger
    # or VAT entries) and the cash the cashier took recorded here; approving completes it with this amount.
    requested_paid: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Why the sale is waiting: "credit" (over the customer's limit) or "policy" (the business approves every sale first).
    held_reason: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # A sale saved before it is completed (open, or held for approval) is a sales order numbered SO-0001…; when it is completed
    # it takes the next INV- number and keeps its SO- number here, printed on the invoice as "Order ref.".
    sales_order_number: Mapped[str | None] = mapped_column(String(50), nullable=True)

    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sales_customers.id", ondelete="SET NULL"), nullable=True
    )
    deal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sales_deals.id", ondelete="SET NULL"), nullable=True
    )
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # The person responsible for the sale. Distinct from created_by (who keyed it in), approved_by and the payment's received_by.
    salesperson_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Pharmacy: the insurance membership this sale is charged to. None (most sales): the customer pays 100%.
    insurance_coverage_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pharmacy_insurance_patient_coverages.id", ondelete="RESTRICT"), nullable=True
    )
    customer = relationship("Customer", back_populates="orders", lazy="select")
    salesperson = relationship("User", foreign_keys=[salesperson_id], lazy="select")
    deal = relationship("Deal", back_populates="orders", lazy="select")
    branch = relationship("Branch", foreign_keys=[branch_id], lazy="select")
    creator = relationship("User", foreign_keys=[created_by], lazy="select")

    items = relationship("OrderItem", back_populates="order", lazy="selectin", cascade="all, delete-orphan")
    returns = relationship("Return", back_populates="order", lazy="selectin")
    payments = relationship(
        "OrderPayment", back_populates="order", lazy="selectin",
        order_by="OrderPayment.paid_at.desc()", cascade="all, delete-orphan",
    )

    applied_discounts = relationship("AppliedDiscount", lazy="selectin", viewonly=True,
        primaryjoin="and_(Order.id == AppliedDiscount.order_id, Order.tenant_id == AppliedDiscount.tenant_id)")

    __table_args__ = (
        Index("ix_orders_tenant_customer_credit", "tenant_id", "customer_id", "credit_granted_at"),
        Index("ix_orders_tenant_salesperson_ordered", "tenant_id", "salesperson_id", "ordered_at"),
        Index("ix_orders_tenant_branch_ordered", "tenant_id", "branch_id", "ordered_at"),
        Index("uq_sales_orders_tenant_number", "tenant_id", "order_number", unique=True),
        Index("uq_sales_orders_tenant_client", "tenant_id", "client_order_id", unique=True),
        Index("ix_sales_orders_tenant_id", "tenant_id"),
        Index("ix_sales_orders_customer_id", "customer_id"),
        Index("ix_sales_orders_tenant_status", "tenant_id", "status"),
        # Platform-wide analytics (super-admin dashboard): period range scans
        # across all tenants.
        Index("ix_sales_orders_ordered_at", "ordered_at"),
        Index("ix_sales_orders_insurance_coverage", "insurance_coverage_id", postgresql_where="insurance_coverage_id IS NOT NULL"),
    )


_tenants = table("tenants", column("id"), column("timezone"))
_business_tz = func.coalesce(select(_tenants.c.timezone).where(_tenants.c.id == Order.tenant_id).correlate_except(_tenants).scalar_subquery(), "UTC")
# Backdated: the sale's business day (ordered_at in the business's time zone) is earlier than the day it was recorded (created_at).
# Computed in SQL, never stored, so it can't drift and needs no backfill; lists can filter on it.
Order.backdated = column_property(func.coalesce(
    func.date(func.timezone(_business_tz, Order.ordered_at)) < func.date(func.timezone(_business_tz, Order.created_at)), False))
