import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Reason = Literal["bank_closed", "security", "operating_cash", "banking_challenge", "other"]


class RetentionInput(BaseModel):
    """Why cash is still held after a deposit (or without one). The retained amount is worked out by the server."""
    reason: Reason
    explanation: str = Field(min_length=1, max_length=2000)
    expected_date: date
    reviewer_id: uuid.UUID | None = None

    @field_validator("explanation")
    @classmethod
    def _trim(cls, value: str) -> str:
        return value.strip()


class DepositCreate(BaseModel):
    client_key: str = Field(min_length=8, max_length=100)
    payment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    batch_keys: list[str] = Field(default_factory=list, max_length=200)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    bank_account_id: uuid.UUID
    cash_account_id: uuid.UUID | None = None
    deposit_date: date
    bank_reference: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)
    retention: RetentionInput | None = None
    handover_id: uuid.UUID | None = None  # the till handover this cash came from, when banking a handover


class CaseCreate(RetentionInput):
    """Explain cash held without depositing any of it (e.g. the bank was closed)."""
    client_key: str = Field(min_length=8, max_length=100)
    batch_key: str = Field(min_length=3, max_length=120)
    submit: bool = True


class CaseDecision(BaseModel):
    action: Literal["approve", "reject", "clarify"]
    comment: str | None = Field(default=None, max_length=2000)


class CaseResponse(BaseModel):
    """The preparer answers a rejection or a request for clarification, or adds a note or a new expected date."""
    comment: str = Field(min_length=3, max_length=2000)
    expected_date: date | None = None
    resubmit: bool = True


class DepositDecision(BaseModel):
    action: Literal["confirm", "reject", "reverse"]
    reason: str | None = Field(default=None, max_length=1000)


class ReconciliationCreate(BaseModel):
    client_key: str = Field(min_length=8, max_length=100)
    branch_id: uuid.UUID | None = None
    cash_account_id: uuid.UUID | None = None
    as_of: date
    counted: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    deposit_reference: str | None = Field(default=None, max_length=100)
    explanation: str | None = Field(default=None, max_length=2000)


class ReconciliationReview(BaseModel):
    action: Literal["sign_off", "return"]
    comment: str | None = Field(default=None, max_length=2000)


class PolicyUpdate(BaseModel):
    approval_threshold: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    manager_limit: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    approve_comment_above: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    till_variance_threshold: Decimal = Field(default=Decimal(0), ge=0, max_digits=14, decimal_places=2)
    max_retention_days: int = Field(ge=0, le=60)
    escalate_after_days: int = Field(ge=0, le=60)
    explanation_min: int = Field(ge=3, le=500)
    evidence_reasons: list[Reason] = Field(default_factory=list)
    independent_approval: bool = True
    confirm_deposits: bool = False
    aging_bands: list[int] = Field(min_length=1, max_length=8)
    tracking_from: date | None = None

    @field_validator("aging_bands")
    @classmethod
    def _bands(cls, value: list[int]) -> list[int]:
        if any(v < 0 or v > 365 for v in value) or sorted(set(value)) != value:
            raise ValueError("Aging bands must be increasing day counts between 0 and 365")
        return value


# ── Till Management ──────────────────────────────────────────────────────────

class TillOpen(BaseModel):
    client_key: str = Field(min_length=8, max_length=100)
    till_label: str = Field(min_length=1, max_length=80)
    branch_id: uuid.UUID | None = None
    cashier_id: uuid.UUID | None = None  # someone else's till: managers only
    opening_float: Decimal = Field(default=Decimal(0), ge=0, max_digits=14, decimal_places=2)


class MovementCreate(BaseModel):
    client_key: str = Field(min_length=8, max_length=100)
    kind: Literal["float_in", "drop"]
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    from_user_id: uuid.UUID | None = None  # float_in: who gave the cash
    to_user_id: uuid.UUID | None = None  # drop: who receives it
    to_location: str | None = Field(default=None, max_length=80)  # drop: or where it goes (the safe)
    reason: str = Field(min_length=3, max_length=1000)


class Acknowledge(BaseModel):
    amount: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    note: str | None = Field(default=None, max_length=1000)


class HandoverInput(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    to_user_id: uuid.UUID | None = None
    to_location: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=1000)


class TillClose(BaseModel):
    counted: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    variance_reason: str | None = Field(default=None, max_length=2000)
    handover: HandoverInput | None = None


class TillReview(BaseModel):
    action: Literal["approve", "reject", "clarify"]
    comment: str | None = Field(default=None, max_length=2000)


class TillRespond(BaseModel):
    comment: str = Field(min_length=3, max_length=2000)
