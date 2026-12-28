import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True)]


class ProviderIn(BaseModel):
    name: Text = Field(..., min_length=2, max_length=150)
    code: Text | None = Field(None, max_length=30)
    coverage_percent: float = Field(100, ge=0, le=100, allow_inf_nan=False)
    payment_terms_days: int = Field(30, ge=0, le=365)
    phone: Text | None = Field(None, max_length=50)
    email: Text | None = Field(None, max_length=150)
    notes: Text | None = Field(None, max_length=2000)
    is_active: bool = True


class ProviderPatch(BaseModel):
    name: Text | None = Field(None, min_length=2, max_length=150)
    code: Text | None = Field(None, max_length=30)
    coverage_percent: float | None = Field(None, ge=0, le=100, allow_inf_nan=False)
    payment_terms_days: int | None = Field(None, ge=0, le=365)
    phone: Text | None = Field(None, max_length=50)
    email: Text | None = Field(None, max_length=150)
    notes: Text | None = Field(None, max_length=2000)
    is_active: bool | None = None


Relationship = Literal["self", "spouse", "child", "parent", "other"]


class CardIn(BaseModel):
    customer_id: uuid.UUID
    provider_id: uuid.UUID
    member_number: Text = Field(..., min_length=1, max_length=80)
    holder_name: Text | None = Field(None, max_length=150)
    relationship_to_holder: Relationship = "self"
    coverage_percent: float | None = Field(None, ge=0, le=100, allow_inf_nan=False)
    expires_on: date | None = None
    is_active: bool = True


class CardPatch(BaseModel):
    provider_id: uuid.UUID | None = None
    member_number: Text | None = Field(None, min_length=1, max_length=80)
    holder_name: Text | None = Field(None, max_length=150)
    relationship_to_holder: Relationship | None = None
    coverage_percent: float | None = Field(None, ge=0, le=100, allow_inf_nan=False)
    expires_on: date | None = None
    is_active: bool | None = None


class SubmitIn(BaseModel):
    claim_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=500)
    insurer_reference: Text | None = Field(None, max_length=100)


class DecisionIn(BaseModel):
    approved_amount: float = Field(..., ge=0, allow_inf_nan=False)
    reason: Text | None = Field(None, max_length=1000)
    insurer_reference: Text | None = Field(None, max_length=100)


class RemittanceLineIn(BaseModel):
    claim_id: uuid.UUID
    amount: float = Field(..., gt=0, allow_inf_nan=False)


class RemittanceIn(BaseModel):
    provider_id: uuid.UUID
    amount: float = Field(..., gt=0, allow_inf_nan=False)
    payment_method: Literal["bank", "mobile", "cash"] = "bank"
    payment_reference: Text | None = Field(None, max_length=100)
    paid_on: date | None = None
    notes: Text | None = Field(None, max_length=2000)
    lines: list[RemittanceLineIn] = Field(..., min_length=1, max_length=500)
