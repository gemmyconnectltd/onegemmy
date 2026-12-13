"""Request bodies for the Tax Management API. Responses are plain dicts built by the services."""
import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

TaxType = Literal["vat", "withholding", "paye", "rssb_employee", "rssb_employer", "excise", "corporate_income", "other"]
Method = Literal["percentage", "brackets", "fixed"]
Frequency = Literal["monthly", "quarterly", "annual"]
Treatment = Literal["standard", "zero_rated", "exempt", "out_of_scope"]


class _Trim(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() or None if isinstance(v, str) else v


class Bracket(BaseModel):
    upto: Decimal | None = Field(default=None, ge=0)
    rate: Decimal = Field(ge=0, le=100)


# ── Profile, registrations, settings ─────────────────────────────────────────────────────────────────────────────────────

class ProfileUpdate(_Trim):
    legal_name: str | None = Field(default=None, max_length=255)
    tin: str | None = Field(default=None, max_length=50)
    jurisdiction_code: str | None = Field(default=None, max_length=10)
    contact_name: str | None = Field(default=None, max_length=160)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=50)


class RegistrationIn(_Trim):
    tax_type: TaxType
    registration_number: str | None = Field(default=None, max_length=60)
    status: Literal["active", "suspended", "deregistered"] = "active"
    effective_from: date
    effective_to: date | None = None
    filing_frequency: Frequency | None = None
    filing_due_days: int | None = Field(default=None, ge=0, le=365)
    payment_due_days: int | None = Field(default=None, ge=0, le=365)
    authority: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=2000)


class RegistrationUpdate(_Trim):
    registration_number: str | None = Field(default=None, max_length=60)
    status: Literal["active", "suspended", "deregistered"] | None = None
    effective_to: date | None = None
    filing_frequency: Frequency | None = None
    filing_due_days: int | None = Field(default=None, ge=0, le=365)
    payment_due_days: int | None = Field(default=None, ge=0, le=365)
    authority: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=2000)


class Approvals(BaseModel):
    payments: bool = False
    adjustments: bool = True


class SettingsUpdate(BaseModel):
    approvals: Approvals | None = None
    notify_days_before: int | None = Field(default=None, ge=0, le=60)


class AccountMappingIn(BaseModel):
    purpose: str = Field(max_length=40)
    account_id: uuid.UUID | None = None


# ── Codes and rule versions ──────────────────────────────────────────────────────────────────────────────────────────────

class _RuleFields(_Trim):
    method: Method = "percentage"
    rate: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=4)
    brackets: list[Bracket] | None = Field(default=None, max_length=30)
    pricing: Literal["inclusive", "exclusive"] | None = None
    compound: bool = False
    effective_from: date
    effective_to: date | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("brackets", mode="after")
    @classmethod
    def _plain(cls, v):
        return [{"upto": str(b.upto) if b.upto is not None else None, "rate": str(b.rate)} for b in v] if v else v


class CodeCreate(_RuleFields):
    tax_type: TaxType
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9_.\-]+$")
    name: str = Field(min_length=2, max_length=160)
    treatment: Treatment | None = None
    recoverable: bool | None = None
    applies_to: list[Literal["sales", "purchases", "expenses", "payroll"]] | None = None
    jurisdiction_code: str | None = Field(default=None, max_length=10)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("code", mode="after")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()


class CodeUpdate(_Trim):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    recoverable: bool | None = None
    applies_to: list[Literal["sales", "purchases", "expenses", "payroll"]] | None = None
    is_active: bool | None = None


class VersionCreate(_RuleFields):
    pass


class VersionUpdate(_Trim):
    method: Method | None = None
    rate: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=4)
    brackets: list[Bracket] | None = Field(default=None, max_length=30)
    pricing: Literal["inclusive", "exclusive"] | None = None
    compound: bool | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("brackets", mode="after")
    @classmethod
    def _plain(cls, v):
        return [{"upto": str(b.upto) if b.upto is not None else None, "rate": str(b.rate)} for b in v] if v else v


class VersionApprove(_Trim):
    review_reference: str | None = Field(default=None, max_length=2000)


class VersionRetire(BaseModel):
    effective_to: date | None = None


class PreviewIn(BaseModel):
    amount: Decimal = Field(ge=0, max_digits=16, decimal_places=2)
    codes: list[str] = Field(min_length=1, max_length=5)
    on: date | None = None
    mode: Literal["inclusive", "exclusive"] = "exclusive"
    quantity: Decimal = Field(default=Decimal(1), gt=0)


# ── Periods, payments, adjustments, returns, reconciliation ───────────────────────────────────────────────────────────────

class PeriodCreate(_Trim):
    tax_type: TaxType
    frequency: Frequency
    start_date: date
    filing_due: date | None = None
    payment_due: date | None = None
    opening_balance: Decimal | None = Field(default=None, max_digits=16, decimal_places=2)
    notes: str | None = Field(default=None, max_length=2000)


class PeriodBulk(_Trim):
    """A whole year of one calendar at once (e.g. VAT monthly for 2026). Due days left empty come from that tax's registration."""
    tax_types: list[TaxType] = Field(min_length=1, max_length=8)
    frequency: Frequency
    year: int = Field(ge=2000, le=2100)
    filing_due_days: int | None = Field(default=None, ge=0, le=366)
    payment_due_days: int | None = Field(default=None, ge=0, le=366)


class PeriodUpdate(_Trim):
    filing_due: date | None = None
    payment_due: date | None = None
    opening_balance: Decimal | None = Field(default=None, max_digits=16, decimal_places=2)
    notes: str | None = Field(default=None, max_length=2000)


class AllocationIn(BaseModel):
    period_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)


class PaymentCreate(_Trim):
    client_reference: str = Field(min_length=8, max_length=60)
    tax_type: TaxType
    authority: str | None = Field(default=None, max_length=160)
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    payment_date: date
    payment_method: Literal["bank_transfer", "mobile_money", "cash", "other"]
    account_id: uuid.UUID
    payment_reference: str | None = Field(default=None, max_length=80)
    document_url: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=2000)
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=24)


class Decision(_Trim):
    approve: bool
    note: str | None = Field(default=None, max_length=2000)


class Reason(_Trim):
    reason: str = Field(min_length=3, max_length=2000)


class AdjustmentCreate(_Trim):
    adjustment_type: Literal["correction", "declaration", "opening_balance", "bad_debt_relief", "other"]
    tax_type: TaxType
    direction: Literal["output", "input"] = "output"
    period_id: uuid.UUID | None = None
    adjustment_date: date
    taxable_amount: Decimal = Field(default=Decimal(0), max_digits=16, decimal_places=2)
    amount: Decimal = Field(max_digits=16, decimal_places=2)
    contra_account_id: uuid.UUID | None = None
    original_reference: str | None = Field(default=None, max_length=80)
    branch_id: uuid.UUID | None = None
    reason: str = Field(min_length=5, max_length=2000)
    evidence_url: str | None = Field(default=None, max_length=500)


class ReturnMove(_Trim):
    to: Literal["under_review", "approved", "filed", "paid", "closed", "draft"]
    note: str | None = Field(default=None, max_length=2000)
    submission_reference: str | None = Field(default=None, max_length=100)
    filed_at: date | None = None
    document_url: str | None = Field(default=None, max_length=500)


class ReconcileIn(BaseModel):
    start: date
    end: date


class ResolveIn(_Trim):
    key: str = Field(max_length=120)
    note: str = Field(min_length=5, max_length=2000)


# ── Super Admin templates ────────────────────────────────────────────────────────────────────────────────────────────────

class JurisdictionIn(_Trim):
    code: str = Field(min_length=2, max_length=10)
    name: str = Field(min_length=2, max_length=120)
    currency: str = Field(min_length=3, max_length=3)
    authority: str | None = Field(default=None, max_length=160)
    is_active: bool = True
    notes: str | None = Field(default=None, max_length=2000)


class TemplateIn(_Trim):
    jurisdiction_id: uuid.UUID
    tax_type: TaxType
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9_.\-]+$")
    name: str = Field(min_length=2, max_length=160)
    treatment: Treatment | None = None
    method: Method = "percentage"
    rate: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=4)
    brackets: list[Bracket] | None = Field(default=None, max_length=30)
    recoverable: bool | None = None
    effective_from: date
    effective_to: date | None = None
    status: Literal["pending_review", "approved", "retired"] = "pending_review"
    review_reference: str | None = Field(default=None, max_length=2000)
    source: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("brackets", mode="after")
    @classmethod
    def _plain(cls, v):
        return [{"upto": str(b.upto) if b.upto is not None else None, "rate": str(b.rate)} for b in v] if v else v
