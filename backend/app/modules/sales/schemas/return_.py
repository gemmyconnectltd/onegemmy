import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, computed_field

from app.modules.sales.schemas.customer import CustomerRead
from app.modules.sales.schemas.return_item import ReturnItemCreate, ReturnItemRead


class ReturnCreate(BaseModel):
    order_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    reason: str | None = None
    status: str = "Pending"
    return_date: date
    refund_method: Literal["credit_note", "cash", "bank", "mobile"] = "credit_note"
    items: list[ReturnItemCreate] = []


class ReturnUpdate(BaseModel):
    order_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    reason: str | None = None
    status: str | None = None
    return_date: date | None = None
    refund_method: Literal["credit_note", "cash", "bank", "mobile"] | None = None
    processed_by: uuid.UUID | None = None


class ReturnRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    return_number: str
    order_id: uuid.UUID | None
    customer_id: uuid.UUID | None
    reason: str | None
    refund_amount: float
    refund_method: str = "credit_note"
    # Same currency and frozen rate as the order being returned (never today's rate).
    currency_code: str | None = None
    exchange_rate: Decimal | None = None
    base_refund_amount: Decimal | None = None
    # The insurer's part of refund_amount (Insurance): taken off the claim, not paid out to the customer.
    insurance_refund_amount: Decimal = Decimal(0)
    status: str
    processed_by: uuid.UUID | None
    return_date: date
    customer: CustomerRead | None = None
    items: list[ReturnItemRead] = []
    created_at: datetime | None = None
    updated_at: datetime | None = None
    created_by: uuid.UUID | None = None
    approved_by: uuid.UUID | None = None

    @computed_field
    @property
    def self_approved(self) -> bool:
        return bool(self.approved_by and self.approved_by == self.created_by)
