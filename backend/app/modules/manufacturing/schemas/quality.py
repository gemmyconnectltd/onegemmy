import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    batch_number: str
    product_id: uuid.UUID
    product_name: str | None = None
    status: str
    source: str
    quantity: Decimal
    quantity_remaining: Decimal
    qty_on_hold: Decimal
    qty_rejected: Decimal
    unit_cost: Decimal
    branch_id: uuid.UUID | None = None
    production_order_id: uuid.UUID | None = None
    parent_batch_id: uuid.UUID | None = None
    shift: str | None = None
    operator_id: uuid.UUID | None = None
    produced_by: uuid.UUID | None = None
    manufactured_date: date | None = None
    expiry_date: date | None = None
    notes: str | None = None
    created_at: datetime | None = None


class QualityCheckCreate(BaseModel):
    """One test or inspection. Limits and methods are the business's own (free text): nothing here assumes a particular standard."""
    name: str = Field(min_length=1, max_length=150)
    # Where in the process it was inspected: materials coming in, during production, or the finished batch (as before).
    stage: Literal["raw_material", "in_process", "finished"] = "finished"
    method: str | None = Field(default=None, max_length=255)
    result_value: str | None = Field(default=None, max_length=100)
    unit: str | None = Field(default=None, max_length=30)
    acceptable_range: str | None = Field(default=None, max_length=255)
    sample_id: str | None = Field(default=None, max_length=100)
    attachment_url: str | None = Field(default=None, max_length=500)
    result: Literal["pending", "pass", "fail"] = "pending"
    required: bool = True
    due_at: datetime | None = None
    reviewer_id: uuid.UUID | None = None
    notes: str | None = None


class QualityCheckUpdate(BaseModel):
    result_value: str | None = Field(default=None, max_length=100)
    result: Literal["pending", "pass", "fail"] | None = None
    attachment_url: str | None = Field(default=None, max_length=500)
    reviewer_id: uuid.UUID | None = None
    notes: str | None = None


class QualityCheckRead(QualityCheckCreate):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    batch_id: uuid.UUID
    recorded_by: uuid.UUID | None = None
    created_at: datetime | None = None


class BatchEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    from_status: str | None
    to_status: str | None
    quantity: Decimal
    available_before: Decimal
    available_after: Decimal
    hold_before: Decimal
    hold_after: Decimal
    reason: str | None
    reference_type: str | None
    reference_id: uuid.UUID | None
    user_id: uuid.UUID | None
    created_at: datetime


class ReleaseRequest(BaseModel):
    quantity: Decimal | None = Field(default=None, gt=0)
    reason: str | None = Field(default=None, max_length=1000)


class ReasonRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)
