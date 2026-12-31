import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError


class LotInput(BaseModel):
    """One batch of a delivery, as printed on the box; the quantity is in the unit being received."""
    batch_number: str = Field(max_length=100)
    expiry_date: date
    manufactured_date: date | None = None
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)

    @field_validator("batch_number")
    @classmethod
    def _number(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter the batch number.")
        return value


class BatchCreate(BaseModel):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    purchase_order_id: uuid.UUID | None = None
    batch_number: str
    quantity: float
    unit_cost: float = 0
    manufactured_date: date | None = None
    expiry_date: date | None = None
    supplier_id: uuid.UUID | None = None
    notes: str | None = None


class BatchVoid(BaseModel):
    reason: str


class BatchUpdate(BaseModel):
    quantity_remaining: float | None = None
    expiry_date: date | None = None
    notes: str | None = None


class BatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    product_id: uuid.UUID
    variant_id: uuid.UUID | None
    purchase_order_id: uuid.UUID | None
    batch_number: str
    quantity: float
    quantity_remaining: float
    unit_cost: float
    manufactured_date: date | None
    expiry_date: date | None
    received_at: datetime | None = None
    supplier_id: uuid.UUID | None
    notes: str | None
    product_name: str | None = None
    supplier_name: str | None = None
    days_to_expiry: int | None = None
    created_at: datetime | None = None
    status: str = "released"
    source: str | None = None
    qty_on_hold: float = 0
    in_use: bool = False  # has movements, sales or quality records: can be voided, never deleted


class QuarantineIn(BaseModel):
    reason: Literal["expired", "damaged", "recalled", "other"]
    quantity: Decimal | None = Field(None, gt=0, max_digits=14, decimal_places=3)  # None = everything left in stock
    note: str | None = Field(None, max_length=300)

    @model_validator(mode="after")
    def _why(self):
        if self.reason == "other" and not (self.note or "").strip():
            raise PydanticCustomError("note_required", "Write why it is quarantined.")
        return self


class _Note(BaseModel):
    note: str = Field(min_length=3, max_length=300)

    @field_validator("note", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value


class ReleaseIn(_Note):
    pass


class DisposalIn(_Note):
    method: Literal["destroyed", "returned", "handed_over", "other"]


class DisposalDecisionIn(BaseModel):
    note: str | None = Field(None, max_length=300)
