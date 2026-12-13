import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.accounting.schemas.account import AccountRead


class ExpenseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    expense_date: date
    category: str = Field(default="Other", min_length=1, max_length=50)
    notes: str | None = None
    branch_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None
    payment_method: Literal["Cash", "Bank Transfer", "Mobile Money", "Card"] = "Cash"
    reference_number: str | None = Field(default=None, max_length=100)
    client_reference: str | None = Field(default=None, min_length=3, max_length=50)
    account_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    on_credit: bool = False  # booked now, paid later
    allow_duplicate: bool = False  # confirm an expense that looks like one already recorded
    # Tax on the supplier's invoice (Tax Management): the VAT code (VAT is inside `amount`), whether that VAT is reclaimed
    # (default: the code's setting, never when the business is not VAT-registered) and a withholding code. The server works
    # out the amounts from the approved rates in force on `expense_date`.
    tax_code: str | None = Field(default=None, max_length=30)
    vat_recoverable: bool | None = None
    supplier_invoice_number: str | None = Field(default=None, max_length=100)
    withholding_code: str | None = Field(default=None, max_length=30)

    # Foreign-currency expense (e.g. an international supplier invoice). Omit for the tenant's base
    # currency. `exchange_rate` = units of base currency per 1 `currency_code`; omit to use the rate in
    # force on `expense_date`.
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    exchange_rate: Decimal | None = Field(default=None, gt=0)


    @field_validator("title", "category")
    @classmethod
    def meaningful_text(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip()
            if not value:
                raise ValueError("A nonempty value is required")
        return value


class ExpenseBulkCreate(BaseModel):
    items: list[ExpenseCreate]


class ExpenseBulkResult(BaseModel):
    created: int
    failed: int
    errors: list[str] = []


class ExpenseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    expense_date: date | None = None
    category: str | None = Field(default=None, min_length=1, max_length=50)
    # Status changes use the approval/rejection services, never a generic edit.
    notes: str | None = None
    supplier_id: uuid.UUID | None = None
    payment_method: Literal["Cash", "Bank Transfer", "Mobile Money", "Card"] | None = None
    reference_number: str | None = Field(default=None, max_length=100)
    account_id: uuid.UUID | None = None
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    exchange_rate: Decimal | None = Field(default=None, gt=0)
    # Tax on the supplier's invoice (Tax Management): the VAT code (VAT is inside `amount`), whether that VAT is reclaimed
    # (default: the code's setting, never when the business is not VAT-registered) and a withholding code. The server works
    # out the amounts from the approved rates in force on `expense_date`.
    tax_code: str | None = Field(default=None, max_length=30)
    vat_recoverable: bool | None = None
    supplier_invoice_number: str | None = Field(default=None, max_length=100)
    withholding_code: str | None = Field(default=None, max_length=30)


    @field_validator("title", "category")
    @classmethod
    def meaningful_text(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip()
            if not value:
                raise ValueError("A nonempty value is required")
        return value


class ExpenseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    reference: str
    title: str
    amount: float
    expense_date: date
    category: str
    status: str
    notes: str | None = None
    branch_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None
    payment_method: str = "Cash"
    reference_number: str | None = None
    receipt_name: str | None = None
    receipt_type: str | None = None
    account_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    approved_by: uuid.UUID | None = None
    created_by: uuid.UUID | None = None
    # `amount` is in `currency_code` (None = tenant base currency); `base_amount` is its value in the
    # tenant's base currency at the frozen `exchange_rate`.
    currency_code: str | None = None
    exchange_rate: Decimal | None = None
    base_amount: Decimal | None = None
    account: AccountRead | None = None
    reversed_at: datetime | None = None
    reversal_reason: str | None = None
    on_credit: bool = False
    paid_at: datetime | None = None
    refunded_amount: Decimal = Decimal(0)
    tax_code: str | None = None
    tax_treatment: str | None = None
    tax_rate: Decimal | None = None
    taxable_amount: Decimal | None = None
    tax_amount: Decimal | None = None
    vat_recoverable: bool | None = None
    supplier_invoice_number: str | None = None
    withholding_code: str | None = None
    withholding_rate: Decimal | None = None
    withholding_amount: Decimal | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ExpenseReclassify(BaseModel):
    account_id: uuid.UUID
    reason: str = Field(min_length=3, max_length=500)


class ExpensePayment(BaseModel):
    payment_method: Literal["Cash", "Bank Transfer", "Mobile Money", "Card"] = "Cash"
    paid_on: date | None = None


class ExpenseRefund(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    method: Literal["Cash", "Bank Transfer", "Mobile Money", "Card"] = "Cash"
    reason: str = Field(min_length=3, max_length=500)
    received_on: date | None = None


class ExpenseSettings(BaseModel):
    auto_approve_below: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)


class RecurringExpenseInput(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    category: str = Field(min_length=1, max_length=50)
    frequency: Literal["weekly", "monthly"]
    next_date: date
    account_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    payment_method: Literal["Cash", "Bank Transfer", "Mobile Money", "Card"] = "Cash"
    on_credit: bool = False


class ExpenseReversal(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
