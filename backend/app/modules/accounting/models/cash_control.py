"""Undeposited funds and cash accountability: a subledger over the cash the till already posts to Cash on Hand.

The ledger stays the money source of truth. A cash sale debits Cash on Hand (1000) as before; nothing here posts revenue or
keeps a second cash balance. These records say *which* collected cash (each cash OrderPayment) has been banked, by which
deposit, and why the rest is still held:

- CashDeposit / CashDepositAllocation: cash taken to the bank or mobile money. Confirming it posts the existing cash
  transfer journal (Dr Bank / Cr Cash on Hand); the allocations tie every franc of it to the sale payments it banks.
- CashRetentionCase / CashCaseEvent: why a collection batch (branch, cashier, business day) still holds cash, who reviews it,
  and an append-only history of every note, decision and deposit.
- CashReconciliation: a physical count compared with the ledger, signed off by finance; differences are never adjusted
  away here.
- CashPolicy: each business's retention rules (thresholds, limits, evidence, aging bands).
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
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

REASONS = ("bank_closed", "security", "operating_cash", "banking_challenge", "other")


def _user_fk(nullable: bool = True):
    return mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=nullable)


class CashPolicy(TimestampMixin, Base):
    __tablename__ = "cash_policies"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    # Cash collected before this day was handled before tracking began and is left out of the register.
    tracking_from: Mapped[date] = mapped_column(Date, nullable=False)
    # Retained cash at or above this amount waits for a manager's review; below it the explanation is recorded as accepted.
    approval_threshold: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    # A branch manager may approve up to this amount; above it only the owner or an administrator (None = no limit).
    manager_limit: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # Days cash may be held: an expected deposit date later than business day + this needs the owner or an administrator.
    max_retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    # Overdue this many days: the case is escalated to the owner and administrators.
    escalate_after_days: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    explanation_min: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    evidence_reasons: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    independent_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Deposits made by people who can't confirm them wait for finance to check them against the bank.
    confirm_deposits: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    aging_bands: Mapped[list] = mapped_column(JSONB, nullable=False, default=lambda: [1, 3, 7, 14])
    # Approving cash held at or above this amount needs a comment (None: a comment is always optional).
    approve_comment_above: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # A till closed with a difference at or above this amount waits for a manager (0: every difference is reviewed).
    till_variance_threshold: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    updated_by: Mapped[uuid.UUID | None] = _user_fk()


class CashDeposit(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "cash_deposits"
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    client_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    deposit_date: Mapped[date] = mapped_column(Date, nullable=False)
    cash_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounting_accounts.id", ondelete="RESTRICT"), nullable=False)
    bank_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounting_accounts.id", ondelete="RESTRICT"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    bank_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # pending (waiting for finance) | confirmed (posted to the ledger) | rejected | reversed
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    slip_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    slip_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    slip_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_by: Mapped[uuid.UUID | None] = _user_fk()
    confirmed_by: Mapped[uuid.UUID | None] = _user_fk()
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounting_transactions.id", ondelete="SET NULL"), nullable=True)
    reversal_transaction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounting_transactions.id", ondelete="SET NULL"), nullable=True)
    decided_reason: Mapped[str | None] = mapped_column(Text, nullable=True)  # why it was rejected or reversed
    # The handover this cash came from, when a deposit banks cash handed over at a till's close (keeps the chain).
    handover_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cash_movements.id", ondelete="SET NULL"), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = _user_fk()
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        Index("uq_cash_deposits_tenant_reference", "tenant_id", "reference", unique=True),
        Index("uq_cash_deposits_tenant_client", "tenant_id", "client_key", unique=True, postgresql_where="client_key IS NOT NULL"),
        Index("ix_cash_deposits_tenant_date", "tenant_id", "deposit_date"),
    )


class CashDepositAllocation(UUIDPKMixin, TenantScopedMixin, Base):
    """How much of one deposit banks one cash payment. A payment is never allocated beyond what it collected: the service
    checks it with the payment row locked, so two deposits can't bank the same cash."""
    __tablename__ = "cash_deposit_allocations"
    deposit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cash_deposits.id", ondelete="CASCADE"), nullable=False)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales_order_payments.id", ondelete="RESTRICT"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    __table_args__ = (
        Index("uq_cash_allocation_deposit_payment", "deposit_id", "payment_id", unique=True),
        Index("ix_cash_allocations_payment", "payment_id"),
    )


class CashRetentionCase(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """Why one collection batch (branch, cashier, business day) still holds cash. The explanation, reason and amounts given
    when it was opened never change; later notes, new expected dates, decisions and deposits are CashCaseEvents."""
    __tablename__ = "cash_retention_cases"
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    client_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    cashier_id: Mapped[uuid.UUID | None] = _user_fk()
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    collected: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    retained: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)  # held when the case was opened
    reason: Mapped[str] = mapped_column(String(20), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    expected_date: Mapped[date] = mapped_column(Date, nullable=False)  # the current expected deposit date (history in events)
    reviewer_id: Mapped[uuid.UUID | None] = _user_fk()
    prepared_by: Mapped[uuid.UUID | None] = _user_fk()
    # The cash this case explains: the batch's collections in (covers_from, covers_until]. Cash collected later is not part of
    # it, so a closed or approved case never takes on new cash; that cash needs its own case.
    covers_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    covers_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")  # lifecycle: open | closed | reversed
    # draft | pending_review | approved | rejected | clarification
    review_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending_review")
    # held | partial (some of the retained amount deposited) | deposited
    deposit_progress: Mapped[str] = mapped_column(String(12), nullable=False, default="held")
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    decided_by: Mapped[uuid.UUID | None] = _user_fk()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evidence_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    __table_args__ = (
        Index("uq_cash_cases_tenant_reference", "tenant_id", "reference", unique=True),
        Index("uq_cash_cases_tenant_client", "tenant_id", "client_key", unique=True, postgresql_where="client_key IS NOT NULL"),
        Index("ix_cash_cases_batch", "tenant_id", "business_date", "branch_id", "cashier_id"),
        Index("ix_cash_cases_tenant_status", "tenant_id", "status"),
    )


class CashCaseEvent(UUIDPKMixin, TenantScopedMixin, Base):
    """Append-only history of a retention case: opened, submitted, approved, rejected, clarification, response, note,
    expected_date, deposit, deposit_reversed, closed, reopened, escalated."""
    __tablename__ = "cash_case_events"
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cash_retention_cases.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = _user_fk()
    actor_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (Index("ix_cash_case_events_case", "case_id", "created_at"),)


class CashCaseReview(UUIDPKMixin, TenantScopedMixin, Base):
    """One review decision on a retention case: who, what, why and when."""
    __tablename__ = "cash_case_reviews"
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cash_retention_cases.id", ondelete="CASCADE"), nullable=False)
    reviewer_id: Mapped[uuid.UUID | None] = _user_fk()
    decision: Mapped[str] = mapped_column(String(16), nullable=False)  # approved | rejected | clarification
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (Index("ix_cash_case_reviews_case", "case_id", "reviewed_at"),)


class CashReconciliation(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "cash_reconciliations"
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    client_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    cash_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounting_accounts.id", ondelete="RESTRICT"), nullable=False)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    system_balance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)  # the ledger's cash on hand
    undeposited: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)  # collected cash not yet banked (subledger)
    deposits_confirmed: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)  # confirmed deposits that day
    counted: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    variance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)  # counted - system balance
    deposit_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="submitted")  # submitted | signed_off | returned
    prepared_by: Mapped[uuid.UUID | None] = _user_fk()
    reviewed_by: Mapped[uuid.UUID | None] = _user_fk()
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        Index("uq_cash_recs_tenant_reference", "tenant_id", "reference", unique=True),
        Index("uq_cash_recs_tenant_client", "tenant_id", "client_key", unique=True, postgresql_where="client_key IS NOT NULL"),
    )


class CashTillSession(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One cashier's shift at one till. It posts nothing: its expected cash is worked out from records that already exist (the
    cashier's cash sales, cash refunds and cash-paid expenses in the branch during the shift, their deposits) plus the cash
    moved in and out of the till (CashMovement). Closing records the count and the variance; a variance is reviewed, never
    adjusted away."""
    __tablename__ = "cash_till_sessions"
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    client_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    till_label: Mapped[str] = mapped_column(String(80), nullable=False)
    cashier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    opened_by: Mapped[uuid.UUID | None] = _user_fk()
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    opening_float: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="open")  # open | closed
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[uuid.UUID | None] = _user_fk()
    expected_cash: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)  # snapshot at close
    counted_cash: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    variance: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)  # counted - expected
    variance_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[dict | None] = mapped_column(JSONB, nullable=True)  # the components of the expected cash at close
    # none (no variance to review) | pending_review | approved | rejected | clarification
    review_status: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    reviewed_by: Mapped[uuid.UUID | None] = _user_fk()
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        Index("uq_cash_tills_tenant_reference", "tenant_id", "reference", unique=True),
        Index("uq_cash_tills_tenant_client", "tenant_id", "client_key", unique=True, postgresql_where="client_key IS NOT NULL"),
        Index("uq_cash_tills_open_cashier", "tenant_id", "cashier_id", unique=True, postgresql_where="status = 'open'"),
        Index("ix_cash_tills_tenant_branch_status", "tenant_id", "branch_id", "status"),
    )


class CashMovement(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """Cash changing hands, never changing the books (it stays Cash on Hand): float_in (cash given to a till), drop (cash taken
    out of a till during the shift) and handover (the counted cash at close). The receiving side acknowledges what it got;
    a difference stays visible in reconciliation."""
    __tablename__ = "cash_movements"
    reference: Mapped[str] = mapped_column(String(30), nullable=False)
    client_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cash_till_sessions.id", ondelete="SET NULL"), nullable=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)  # float_in | drop | handover
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    from_user_id: Mapped[uuid.UUID | None] = _user_fk()
    to_user_id: Mapped[uuid.UUID | None] = _user_fk()
    to_location: Mapped[str | None] = mapped_column(String(80), nullable=True)  # e.g. "Safe" when it goes to a place, not a person
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = _user_fk()
    ack_status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")  # pending | acknowledged | disputed
    acknowledged_by: Mapped[uuid.UUID | None] = _user_fk()
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    ack_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        Index("uq_cash_movements_tenant_reference", "tenant_id", "reference", unique=True),
        Index("uq_cash_movements_tenant_client", "tenant_id", "client_key", unique=True, postgresql_where="client_key IS NOT NULL"),
        Index("ix_cash_movements_session", "session_id"),
        Index("ix_cash_movements_tenant_ack", "tenant_id", "ack_status"),
    )
