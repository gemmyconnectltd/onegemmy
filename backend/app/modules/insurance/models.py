"""Insurance: insurers a pharmacy (or clinic) bills, patients' insurance cards, the claims made at the till and what insurers pay.

At checkout the insurer's share is a payment of method "insurance" on the sale (posted to 1110 Insurance Receivable instead of
cash), so the patient owes only the co-pay. A claim follows that share until the insurer pays it; a rejected part is moved back to
the patient's balance."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

CLAIM_STATUSES = ("Pending", "Submitted", "Approved", "PartlyPaid", "Paid", "Rejected", "Cancelled")
OPEN_STATUSES = ("Pending", "Submitted", "Approved", "PartlyPaid")


class InsuranceProvider(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "insurance_providers"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_insurance_providers_name"),)

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    coverage_percent: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=100)  # share the insurer pays by default
    maximum_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)  # the most it pays for one sale
    contact_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    payment_terms_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)  # a claim is overdue after this many days
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(150), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class InsurancePlan(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One of an insurer's products, with its own share and limit. Optional: an insurer without plans uses its own share."""

    __tablename__ = "insurance_plans"
    __table_args__ = (
        UniqueConstraint("tenant_id", "provider_id", "name", name="uq_insurance_plans_name"),
        CheckConstraint("coverage_percent BETWEEN 0 AND 100", name="ck_insurance_plans_percent"),
        CheckConstraint("maximum_amount >= 0", name="ck_insurance_plans_maximum"),
    )

    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_providers.id", ondelete="RESTRICT"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    coverage_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    maximum_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    provider: Mapped[InsuranceProvider] = relationship(lazy="joined")


class InsuranceRule(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """Another share for one product, one category or everything, under one plan or (plan_id empty) all of the insurer's cards."""

    __tablename__ = "insurance_rules"
    __table_args__ = (
        Index("ix_insurance_rules_provider", "tenant_id", "provider_id"),
        CheckConstraint("product_id IS NULL OR category_id IS NULL", name="ck_insurance_rules_one_scope"),
        CheckConstraint("coverage_percent BETWEEN 0 AND 100", name="ck_insurance_rules_percent"),
        CheckConstraint("maximum_amount >= 0", name="ck_insurance_rules_maximum"),
    )

    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_providers.id", ondelete="CASCADE"), nullable=False)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_plans.id", ondelete="CASCADE"), nullable=True, index=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=True, index=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_categories.id", ondelete="CASCADE"), nullable=True, index=True)
    coverage_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    maximum_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)  # the most the insurer pays for one item line
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class InsuranceCard(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A patient's membership with an insurer, under one of its plans when it has any. Coverage on the card overrides the plan's and
    the insurer's default."""

    __tablename__ = "insurance_cards"
    __table_args__ = (
        Index("uq_insurance_cards_member", "tenant_id", "provider_id", "member_number", unique=True, postgresql_where=text("replaced_at IS NULL")),
        Index("ix_insurance_cards_customer", "tenant_id", "customer_id"),
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_customers.id", ondelete="CASCADE"), nullable=False)
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_providers.id", ondelete="RESTRICT"), nullable=False)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_plans.id", ondelete="RESTRICT"), nullable=True, index=True)
    member_number: Mapped[str] = mapped_column(String(80), nullable=False)
    insurance_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    holder_name: Mapped[str | None] = mapped_column(String(150), nullable=True)  # the principal member when the patient is a dependant
    relationship_to_holder: Mapped[str] = mapped_column(String(20), nullable=False, default="self")
    coverage_percent: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))  # offered first
    replaced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # a newer card took its place; kept for its sales
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    provider: Mapped[InsuranceProvider] = relationship(lazy="joined")
    plan: Mapped[InsurancePlan | None] = relationship(lazy="joined")


class InsuranceClaim(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "insurance_claims"
    __table_args__ = (
        UniqueConstraint("tenant_id", "reference", name="uq_insurance_claims_reference"),
        UniqueConstraint("order_id", name="uq_insurance_claims_order"),
        Index("ix_insurance_claims_provider_status", "tenant_id", "provider_id", "status"),
    )

    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(15), nullable=False, default="Pending")
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_providers.id", ondelete="RESTRICT"), nullable=False)
    card_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_cards.id", ondelete="SET NULL"), nullable=True)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_plans.id", ondelete="SET NULL"), nullable=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_customers.id", ondelete="SET NULL"), nullable=True)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False)
    # The sale's "insurance" payment that carries the insurer's share (replaced when a part is rejected).
    order_payment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_order_payments.id", ondelete="SET NULL"), nullable=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    member_number: Mapped[str] = mapped_column(String(80), nullable=False)
    coverage_percent: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)  # the insurer's overall share of the sale
    # sale_total, claimed_amount and copay_amount are what stands now: goods returned later are taken off them, and the insurer's part
    # of those goods is kept in returned_amount.
    sale_total: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    claimed_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)  # the insurer's share at the till
    copay_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    approved_amount: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    rejected_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    paid_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    returned_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    claim_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    insurer_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)  # the insurer's own claim number
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    provider: Mapped[InsuranceProvider] = relationship(lazy="joined")
    plan: Mapped[InsurancePlan | None] = relationship(lazy="joined")
    items: Mapped[list[InsuranceClaimItem]] = relationship(lazy="selectin", cascade="all, delete-orphan")


class InsuranceClaimItem(UUIDPKMixin, Base):
    """What the insurer and the patient pay for one line of the sale. Claims made before lines were kept have none."""

    __tablename__ = "insurance_claim_items"

    claim_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_claims.id", ondelete="CASCADE"), nullable=False, index=True)
    # A corrected sale replaces its lines: the claim keeps its own copy of what was sold.
    order_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sales_order_items.id", ondelete="SET NULL"), nullable=True, index=True)
    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    coverage_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    insurer_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    patient_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)


class InsuranceRemittance(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """Money an insurer paid, spread over one or more of its claims. Posted: Debit the account it landed in, Credit 1110."""

    __tablename__ = "insurance_remittances"

    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_providers.id", ondelete="RESTRICT"), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(20), nullable=False)
    payment_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    accounting_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accounting_transactions.id", ondelete="SET NULL"), nullable=True)
    # An undone payment stays in the history: its claims are owed again and its journal is reversed.
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    lines: Mapped[list[InsuranceRemittanceLine]] = relationship(lazy="selectin", cascade="all, delete-orphan")


class InsuranceRemittanceLine(UUIDPKMixin, Base):
    __tablename__ = "insurance_remittance_lines"

    remittance_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_remittances.id", ondelete="CASCADE"), nullable=False, index=True)
    claim_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("insurance_claims.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
