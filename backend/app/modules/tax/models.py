"""Tax Management: rules, profile, the tax ledger and tax operations (periods, payments, returns, adjustments, reconciliation).

One business = one legal entity (its tenant), with any number of tax registrations under it. Branches are reporting dimensions,
never separate taxpayers.

- Platform level (no tenant): jurisdictions and rule templates, kept by Pesaa in the admin portal. A business copies a template
  into its own rules; Pesaa never reads a business's tax records through them.
- Business level: tax codes with effective-dated rule versions. A version that is approved and has been in force is never
  edited: a new rate is a new version from a date, so every posted calculation keeps the version it used.
- The tax ledger is written from posted journals (ledger.py): every entry points at its journal, entries are never updated or
  deleted, and a reversed journal gets linked reversing entries.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

# The kinds of tax the module knows. Anything else a jurisdiction needs is "other" with its own codes.
TAX_TYPES = ("vat", "withholding", "paye", "rssb_employee", "rssb_employer", "excise", "corporate_income", "other")
TAX_TYPE_LABELS = {"vat": "VAT", "withholding": "Withholding tax", "paye": "PAYE", "rssb_employee": "RSSB (employee)",
                   "rssb_employer": "RSSB (employer)", "excise": "Excise duty", "corporate_income": "Corporate income tax", "other": "Other"}
# Rules for these types are statutory: they never calculate or post until a reviewed version is approved.
STATUTORY_TYPES = frozenset({"withholding", "paye", "rssb_employee", "rssb_employer", "excise", "corporate_income", "other"})
# percentage: rate % of the base · brackets: progressive bands ({"upto": amount|null, "rate": %}) · fixed: a fixed amount per unit
METHODS = ("percentage", "brackets", "fixed")
# draft → pending_review → approved; retired = replaced or withdrawn (kept for history)
RULE_STATUSES = ("draft", "pending_review", "approved", "retired")


# ── Platform templates (Pesaa) ──────────────────────────────────────────────────────────────────────────────────────────────

class TaxJurisdiction(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "tax_jurisdictions"
    code: Mapped[str] = mapped_column(String(10), nullable=False, unique=True)  # "RW"
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    authority: Mapped[str | None] = mapped_column(String(160))  # "Rwanda Revenue Authority"
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    notes: Mapped[str | None] = mapped_column(Text)


class TaxRuleTemplate(UUIDPKMixin, TimestampMixin, Base):
    """A rule Pesaa offers every business in a jurisdiction. pending_review until a qualified professional has checked it
    (review_reference says who and when); businesses still approve their own copy."""
    __tablename__ = "tax_rule_templates"
    __table_args__ = (UniqueConstraint("jurisdiction_id", "code", "effective_from", name="uq_tax_rule_templates_code_from"),)
    jurisdiction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tax_jurisdictions.id", ondelete="CASCADE"), nullable=False, index=True)
    tax_type: Mapped[str] = mapped_column(String(30), nullable=False)
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    treatment: Mapped[str | None] = mapped_column(String(20))  # VAT: standard | zero_rated | exempt | out_of_scope
    method: Mapped[str] = mapped_column(String(12), nullable=False, default="percentage")
    rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    brackets: Mapped[list | None] = mapped_column(JSONB)
    recoverable: Mapped[bool | None] = mapped_column(Boolean)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending_review")
    review_reference: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(Text)  # where the figure comes from (law, notice)
    notes: Mapped[str | None] = mapped_column(Text)


# ── Business configuration ─────────────────────────────────────────────────────────────────────────────────────────────────

class TaxProfile(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """The business's tax identity. VAT registration, VAT number, registration date and pricing mode stay on the tenant
    (where sales already read them); this holds the rest."""
    __tablename__ = "tax_profiles"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_tax_profiles_tenant"),)
    legal_name: Mapped[str | None] = mapped_column(String(255))
    tin: Mapped[str | None] = mapped_column(String(50))
    jurisdiction_code: Mapped[str] = mapped_column(String(10), nullable=False, default="RW", server_default="RW")
    contact_name: Mapped[str | None] = mapped_column(String(160))
    contact_email: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str | None] = mapped_column(String(50))
    # Settings: {"approvals": {"payments": bool, "adjustments": bool}, "notify_days_before": int}
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")


class TaxRegistration(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One registration with the authority (VAT, PAYE, withholding…) and its filing calendar."""
    __tablename__ = "tax_registrations"
    tax_type: Mapped[str] = mapped_column(String(30), nullable=False)
    registration_number: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")  # active | suspended | deregistered
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    # Filing calendar: monthly | quarterly | annual; days after the period ends that the return and the payment are due.
    filing_frequency: Mapped[str | None] = mapped_column(String(12))
    filing_due_days: Mapped[int | None] = mapped_column(Integer)
    payment_due_days: Mapped[int | None] = mapped_column(Integer)
    authority: Mapped[str | None] = mapped_column(String(160))
    notes: Mapped[str | None] = mapped_column(Text)


class TaxCode(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "tax_codes"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_tax_codes_tenant_code"),)
    tax_type: Mapped[str] = mapped_column(String(30), nullable=False)
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    treatment: Mapped[str | None] = mapped_column(String(20))  # VAT treatment the code stands for
    recoverable: Mapped[bool | None] = mapped_column(Boolean)  # input tax default
    applies_to: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")  # sales | purchases | expenses | payroll
    jurisdiction_code: Mapped[str] = mapped_column(String(10), nullable=False, default="RW", server_default="RW")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    description: Mapped[str | None] = mapped_column(Text)
    template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_rule_templates.id", ondelete="SET NULL"))


class TaxRuleVersion(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "tax_rule_versions"
    __table_args__ = (UniqueConstraint("tax_code_id", "version", name="uq_tax_rule_versions_code_version"),
                      Index("ix_tax_rule_versions_lookup", "tenant_id", "tax_code_id", "status", "effective_from"))
    tax_code_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tax_codes.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[str] = mapped_column(String(12), nullable=False, default="percentage")
    rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    brackets: Mapped[list | None] = mapped_column(JSONB)
    pricing: Mapped[str | None] = mapped_column(String(10))  # inclusive | exclusive (None = the business's pricing mode)
    compound: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")  # charged on base + earlier taxes
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    review_reference: Mapped[str | None] = mapped_column(Text)  # who reviewed it (required to approve a statutory rule)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TaxAccountMapping(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "tax_account_mappings"
    __table_args__ = (UniqueConstraint("tenant_id", "purpose", name="uq_tax_account_mappings_purpose"),)
    purpose: Mapped[str] = mapped_column(String(30), nullable=False)  # see accounts.PURPOSES
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounting_accounts.id", ondelete="RESTRICT"), nullable=False)


# ── The tax ledger ─────────────────────────────────────────────────────────────────────────────────────────────────────────

class TaxLedgerEntry(UUIDPKMixin, TenantScopedMixin, Base):
    """One tax event. Amounts are signed in the business's base currency: a return, credit note or reversal is negative.
    direction: output (owed to the authority: output VAT, withholding held, PAYE, RSSB, excise) | input (claimable: input VAT,
    tax withheld from us)."""
    __tablename__ = "tax_ledger_entries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "journal_id", "line_key", name="uq_tax_ledger_journal_line"),
        Index("ix_tax_ledger_tenant_date", "tenant_id", "transaction_date"),
        Index("ix_tax_ledger_tenant_type_period", "tenant_id", "tax_type", "period"),
        Index("ix_tax_ledger_tenant_branch", "tenant_id", "branch_id", "transaction_date"),
        Index("ix_tax_ledger_source", "tenant_id", "source_type", "source_id"),
    )
    entry_no: Mapped[int] = mapped_column(Integer, nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"))
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)  # sale | sale_return | purchase | purchase_return | expense | payroll | adjustment | reversal | journal
    source_module: Mapped[str] = mapped_column(String(20), nullable=False)  # sales | purchases | expenses | payroll | tax | accounting
    source_type: Mapped[str | None] = mapped_column(String(20))
    source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    source_line_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    source_reference: Mapped[str | None] = mapped_column(String(80))
    line_key: Mapped[str] = mapped_column(String(80), nullable=False)
    tax_type: Mapped[str] = mapped_column(String(30), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    treatment: Mapped[str | None] = mapped_column(String(20))
    tax_code: Mapped[str | None] = mapped_column(String(30))
    tax_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    rule_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_rule_versions.id", ondelete="SET NULL"))
    taxable_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0)
    recoverable: Mapped[bool | None] = mapped_column(Boolean)
    journal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounting_transactions.id", ondelete="RESTRICT"), nullable=False)
    journal_reference: Mapped[str | None] = mapped_column(String(50))
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    period: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM of transaction_date
    reversal_of_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_ledger_entries.id", ondelete="SET NULL"))
    description: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="posted", server_default="posted")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TaxLedgerSource(Base):
    """Which posted journals the ledger has already read (so a journal with no tax is not read again, and none twice)."""
    __tablename__ = "tax_ledger_sources"
    journal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounting_transactions.id", ondelete="CASCADE"), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    entries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    voided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")  # its void was mirrored
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ── Operations ─────────────────────────────────────────────────────────────────────────────────────────────────────────────

class TaxPeriod(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One obligation: a tax type over a period, with its deadlines. Amounts come from the ledger, approved adjustments and
    payments; status: open | under_review | filed | partially_paid | paid | closed."""
    __tablename__ = "tax_periods"
    __table_args__ = (UniqueConstraint("tenant_id", "tax_type", "start_date", name="uq_tax_periods_type_start"),)
    tax_type: Mapped[str] = mapped_column(String(30), nullable=False)
    frequency: Mapped[str] = mapped_column(String(12), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    filing_due: Mapped[date | None] = mapped_column(Date)
    payment_due: Mapped[date | None] = mapped_column(Date)
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(Text)


class TaxPaymentRecord(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """Money paid to the authority. Posting debits the tax liability and credits the bank or cash account through the
    ordinary journal engine; a reversal posts a reversing journal. status: pending (waiting for approval) | posted | reversed |
    rejected | legacy (moved from the old accounting tax payments, never posted to the ledger)."""
    __tablename__ = "tax_payments"
    __table_args__ = (UniqueConstraint("tenant_id", "client_reference", name="uq_tax_payments_client_ref"),
                      Index("ix_tax_payments_tenant_date", "tenant_id", "payment_date"))
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    client_reference: Mapped[str] = mapped_column(String(60), nullable=False)
    tax_type: Mapped[str] = mapped_column(String(30), nullable=False)
    authority: Mapped[str | None] = mapped_column(String(160))
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False)
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounting_accounts.id", ondelete="RESTRICT"))
    payment_reference: Mapped[str | None] = mapped_column(String(80))  # the bank or authority's reference
    document_url: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    journal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounting_transactions.id", ondelete="RESTRICT"))
    reversal_journal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounting_transactions.id", ondelete="RESTRICT"))
    reversal_reason: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    legacy_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TaxPaymentAllocation(UUIDPKMixin, TenantScopedMixin, Base):
    __tablename__ = "tax_payment_allocations"
    __table_args__ = (UniqueConstraint("payment_id", "period_id", name="uq_tax_payment_allocations"),)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tax_payments.id", ondelete="CASCADE"), nullable=False, index=True)
    period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tax_periods.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)


class TaxAdjustment(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A correction, declaration or opening balance. Never edits the original transaction: once approved it posts its own
    journal (tax account against the chosen contra account), and the ledger records it as an adjustment linked to it.
    amount > 0 raises what is owed (output) / claimed (input); < 0 lowers it."""
    __tablename__ = "tax_adjustments"
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    adjustment_type: Mapped[str] = mapped_column(String(30), nullable=False)  # correction | declaration | opening_balance | bad_debt_relief | other
    tax_type: Mapped[str] = mapped_column(String(30), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False, default="output")
    period_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_periods.id", ondelete="SET NULL"))
    adjustment_date: Mapped[date] = mapped_column(Date, nullable=False)
    taxable_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    contra_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounting_accounts.id", ondelete="RESTRICT"))
    original_reference: Mapped[str | None] = mapped_column(String(80))
    ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_ledger_entries.id", ondelete="SET NULL"))
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_url: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")  # pending | approved | rejected
    journal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounting_transactions.id", ondelete="RESTRICT"))
    decision_note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TaxReturn(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A return prepared and filed by the business itself (Pesaa never submits to the authority).
    draft → under_review → approved → filed → paid → closed. Figures are frozen when sent for review."""
    __tablename__ = "tax_returns"
    __table_args__ = (UniqueConstraint("tenant_id", "period_id", name="uq_tax_returns_period"),)
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tax_periods.id", ondelete="RESTRICT"), nullable=False)
    return_type: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(14), nullable=False, default="draft")
    taxable_sales: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0)
    output_tax: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0)
    input_tax: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0)
    adjustments: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0)
    net_tax: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0)
    submission_reference: Mapped[str | None] = mapped_column(String(100))
    filed_at: Mapped[date | None] = mapped_column(Date)
    document_url: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    prepared_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    history: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")


class TaxReturnLine(UUIDPKMixin, Base):
    __tablename__ = "tax_return_lines"
    __table_args__ = (UniqueConstraint("return_id", "box", name="uq_tax_return_lines_box"),)
    return_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tax_returns.id", ondelete="CASCADE"), nullable=False, index=True)
    box: Mapped[str] = mapped_column(String(30), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class TaxReconciliation(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One reconciliation run: what was compared, every difference found, and how each was resolved (kept for history)."""
    __tablename__ = "tax_reconciliations"
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="open")  # open | resolved
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    findings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # [{key, kind, severity, title, detail, amount, link, resolution}]
    run_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
