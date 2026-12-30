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
    Numeric,
    String,
    Text,
    true,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin


class InsuranceProvider(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "pharmacy_insurance_providers"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())

    plans = relationship("InsurancePlan", back_populates="provider", lazy="selectin")

    __table_args__ = (
        Index("uq_pharmacy_insurance_providers_tenant_code", "tenant_id", "code", unique=True),
        Index("ix_pharmacy_insurance_providers_tenant_name", "tenant_id", "name"),
        Index("ix_pharmacy_insurance_providers_tenant_active", "tenant_id", "is_active"),
    )


class InsurancePlan(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "pharmacy_insurance_plans"

    provider_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pharmacy_insurance_providers.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    default_insurer_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    maximum_insurer_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())

    provider = relationship("InsuranceProvider", back_populates="plans", lazy="joined")
    patient_coverages = relationship("InsurancePatientCoverage", back_populates="plan", lazy="select")
    rules = relationship("InsuranceCoverageRule", back_populates="plan", lazy="select")

    __table_args__ = (
        Index("uq_pharmacy_insurance_plans_tenant_code", "tenant_id", "code", unique=True),
        Index("ix_pharmacy_insurance_plans_tenant_provider", "tenant_id", "provider_id"),
        Index("ix_pharmacy_insurance_plans_tenant_active", "tenant_id", "is_active"),
        CheckConstraint(
            "default_insurer_percent >= 0 AND default_insurer_percent <= 100",
            name="ck_pharmacy_insurance_plans_insurer_percent",
        ),
        CheckConstraint(
            "maximum_insurer_amount IS NULL OR maximum_insurer_amount >= 0",
            name="ck_pharmacy_insurance_plans_maximum_amount",
        ),
    )


class InsurancePatientCoverage(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "pharmacy_insurance_patient_coverages"

    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sales_customers.id", ondelete="RESTRICT"), nullable=False
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pharmacy_insurance_plans.id", ondelete="RESTRICT"), nullable=False
    )
    member_number: Mapped[str] = mapped_column(String(100), nullable=False)
    insurance_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    policy_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    relationship_to_member: Mapped[str] = mapped_column(String(30), nullable=False, default="self", server_default="self")
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())

    customer = relationship("Customer", lazy="joined")
    plan = relationship("InsurancePlan", back_populates="patient_coverages", lazy="joined")
    claims = relationship("InsuranceClaim", back_populates="patient_coverage", lazy="select")

    __table_args__ = (
        Index(
            "uq_pharmacy_insurance_patient_coverages_tenant_member",
            "tenant_id",
            "plan_id",
            "member_number",
            unique=True,
        ),
        Index("ix_pharmacy_insurance_patient_coverages_tenant_customer", "tenant_id", "customer_id"),
        Index("ix_pharmacy_insurance_patient_coverages_tenant_active", "tenant_id", "is_active"),
    )


class InsuranceCoverageRule(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "pharmacy_insurance_coverage_rules"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pharmacy_insurance_plans.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=True
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_categories.id", ondelete="CASCADE"), nullable=True
    )
    insurer_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    maximum_insurer_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())

    plan = relationship("InsurancePlan", back_populates="rules", lazy="joined")
    product = relationship("Product", lazy="joined")
    category = relationship("Category", lazy="joined")

    __table_args__ = (
        Index("ix_pharmacy_insurance_rules_tenant_plan", "tenant_id", "plan_id"),
        Index("ix_pharmacy_insurance_rules_tenant_product", "tenant_id", "product_id"),
        Index("ix_pharmacy_insurance_rules_tenant_category", "tenant_id", "category_id"),
        Index("ix_pharmacy_insurance_rules_tenant_active", "tenant_id", "is_active"),
        CheckConstraint(
            "(product_id IS NULL) OR (category_id IS NULL)",
            name="ck_pharmacy_insurance_rules_one_scope",
        ),
        CheckConstraint(
            "insurer_percent >= 0 AND insurer_percent <= 100",
            name="ck_pharmacy_insurance_rules_insurer_percent",
        ),
        CheckConstraint(
            "maximum_insurer_amount IS NULL OR maximum_insurer_amount >= 0",
            name="ck_pharmacy_insurance_rules_maximum_amount",
        ),
    )


class InsuranceClaim(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "pharmacy_insurance_claims"

    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False
    )
    patient_coverage_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pharmacy_insurance_patient_coverages.id", ondelete="RESTRICT"), nullable=False
    )
    claim_number: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(25), nullable=False, default="draft", server_default="draft")
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    eligible_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    insurer_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    patient_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    # insurer_amount is what is claimed now (goods returned later are taken off it and added to returned_amount); approved_amount is
    # what the insurer accepted, once it answered. The insurer's current share is `share`.
    approved_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    returned_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    payment_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payment_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    payment_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accounting_transactions.id", ondelete="SET NULL"), nullable=True
    )
    # The "insurance" payment on the sale: the insurer's share, held on Insurance Receivable until the insurer pays.
    order_payment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sales_order_payments.id", ondelete="SET NULL"), nullable=True
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    order = relationship("Order", lazy="joined")
    patient_coverage = relationship("InsurancePatientCoverage", back_populates="claims", lazy="joined")
    items = relationship("InsuranceClaimItem", back_populates="claim", lazy="selectin", cascade="all, delete-orphan")

    @property
    def share(self) -> Decimal:
        """What the insurer still covers: the approved amount once known, nothing for a rejected or cancelled claim."""
        if self.status in ("rejected", "cancelled"):
            return Decimal(0)
        return Decimal(self.insurer_amount if self.approved_amount is None else self.approved_amount)

    __table_args__ = (
        Index("uq_pharmacy_insurance_claims_tenant_number", "tenant_id", "claim_number", unique=True),
        Index("uq_pharmacy_insurance_claims_tenant_order", "tenant_id", "order_id", unique=True),
        Index("ix_pharmacy_insurance_claims_tenant_status", "tenant_id", "status"),
        Index("ix_pharmacy_insurance_claims_tenant_created", "tenant_id", "created_at"),
    )


class InsuranceClaimItem(UUIDPKMixin, Base):
    __tablename__ = "pharmacy_insurance_claim_items"

    claim_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pharmacy_insurance_claims.id", ondelete="CASCADE"), nullable=False
    )
    order_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sales_order_items.id", ondelete="SET NULL"), nullable=True
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True
    )
    product_name_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    eligible_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    insurer_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    insurer_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    patient_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(25), nullable=False, default="draft", server_default="draft")
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    claim = relationship("InsuranceClaim", back_populates="items")
    order_item = relationship("OrderItem", lazy="joined")
    product = relationship("Product", lazy="joined")

    __table_args__ = (
        Index("ix_pharmacy_insurance_claim_items_claim", "claim_id"),
        Index("ix_pharmacy_insurance_claim_items_order_item", "order_item_id"),
    )
