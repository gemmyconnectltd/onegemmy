"""Returnable containers: what each customer holds of the business's containers, and the deposits taken for them.

One row per event, never edited: opening balance, full containers supplied, empties returned (they count only once inspected and graded
reusable or damaged; a rejected empty is not the business's container), approved adjustments (lost, damaged by the customer, corrections),
and deposits received or refunded (money held for the customer, a liability, never revenue).

    outstanding = opening + supplied − accepted empties ± approved adjustments
"""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.models import UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

CONTAINER_KINDS = ("opening", "supplied", "empty_returned", "adjustment", "deposit_received", "deposit_refunded")
EMPTY_GRADES = ("reusable", "damaged", "rejected")


class ContainerLedgerEntry(UUIDPKMixin, TenantScopedMixin, Base):
    __tablename__ = "sales_container_ledger"

    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_customers.id", ondelete="SET NULL"), nullable=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True)
    asset_type: Mapped[str] = mapped_column(String(60), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # containers (signed for adjustments)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")  # deposit money
    # pending (an adjustment or refund awaiting approval, an empty awaiting inspection) | approved | inspected | rejected
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="approved", server_default="approved")
    grade: Mapped[str | None] = mapped_column(String(10), nullable=True)  # empties: reusable | damaged | rejected
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    delivery_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    payment_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_container_ledger_customer", "tenant_id", "customer_id", "asset_type"),
        Index("ix_container_ledger_status", "tenant_id", "kind", "status"),
    )
