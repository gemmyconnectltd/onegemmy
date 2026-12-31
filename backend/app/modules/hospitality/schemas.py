import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.sales.schemas.order import OrderPaymentEntry

Name = Field(min_length=1, max_length=80)


class AreaIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    branch_id: uuid.UUID | None = None
    sort_order: int = Field(default=0, ge=0, le=10000)
    is_active: bool = True


class TableIn(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    area_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    seats: int = Field(default=4, ge=1, le=100)
    shape: Literal["square", "round", "long"] = "square"
    sort_order: int = Field(default=0, ge=0, le=10000)
    is_active: bool = True


class TablesBulkIn(BaseModel):
    """Add several tables at once: prefix + numbers from..to ("T" 1..10 → T1…T10)."""
    area_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    prefix: str = Field(default="", max_length=10)
    start: int = Field(ge=0, le=9999)
    end: int = Field(ge=0, le=9999)
    seats: int = Field(default=4, ge=1, le=100)


class HoldIn(BaseModel):
    hold: Literal["cleaning", "unavailable"] | None = None


class StationIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: Literal["kitchen", "bar"] = "kitchen"
    category_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    late_after_minutes: int = Field(default=15, ge=1, le=240)
    sort_order: int = Field(default=0, ge=0, le=10000)
    is_active: bool = True


class OptionIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    price: float = Field(default=0, ge=0, le=100_000_000, allow_inf_nan=False)
    product_id: uuid.UUID | None = None
    is_active: bool = True


class ModifierGroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    min_choices: int = Field(default=0, ge=0, le=20)
    max_choices: int = Field(default=1, ge=1, le=20)
    product_ids: list[uuid.UUID] = Field(default_factory=list, max_length=1000)
    category_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    options: list[OptionIn] = Field(min_length=1, max_length=40)
    is_active: bool = True


class MenuItemIn(BaseModel):
    station_id: uuid.UUID | None = None
    available: bool = True


class OpenIn(BaseModel):
    channel: Literal["dine_in", "takeaway", "counter", "bar_tab", "delivery"] = "dine_in"
    table_id: uuid.UUID | None = None
    name: str | None = Field(default=None, max_length=80)
    guests: int | None = Field(default=None, ge=1, le=500)
    waiter_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class OrderPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    guests: int | None = Field(default=None, ge=1, le=500)
    waiter_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class ItemIn(BaseModel):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    packaging_id: uuid.UUID | None = None  # a serving size (Tot 50 ml, Glass, Bottle)
    quantity: float = Field(default=1, gt=0, le=1000, allow_inf_nan=False)
    option_ids: list[uuid.UUID] = Field(default_factory=list, max_length=40)
    notes: str | None = Field(default=None, max_length=300)


class AddItemsIn(BaseModel):
    items: list[ItemIn] = Field(min_length=1, max_length=100)
    send: bool = True  # straight to the kitchen and bar


class ItemPatch(BaseModel):
    quantity: float | None = Field(default=None, gt=0, le=1000, allow_inf_nan=False)
    notes: str | None = Field(default=None, max_length=300)


class CancelIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)
    # Already made: record it as waste too (a stock adjustment with this reason).
    waste_reason: Literal["spillage", "preparation_waste", "returned_food", "damaged", "expired"] | None = None


class StatusIn(BaseModel):
    item_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    status: Literal["sent", "preparing", "ready", "served"]


class MoveIn(BaseModel):
    table_id: uuid.UUID


class MergeIn(BaseModel):
    into_order_id: uuid.UUID


class PayLine(BaseModel):
    item_id: uuid.UUID
    quantity: float = Field(gt=0, allow_inf_nan=False)


class PayIn(BaseModel):
    request_key: str = Field(min_length=8, max_length=80)
    lines: list[PayLine] | None = Field(default=None, max_length=200)  # left out: everything still unpaid
    payments: list[OrderPaymentEntry] | None = Field(default=None, max_length=6)
    payment_method: Literal["cash", "mobile", "card", "bank"] | None = None
    amount_paid: float | None = Field(default=None, ge=0, allow_inf_nan=False)  # less than the bill = the rest on credit
    amount_tendered: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    payment_reference: str | None = Field(default=None, max_length=100)
    customer_id: uuid.UUID | None = None
    due_date: date | None = None


class RecipeLineIn(BaseModel):
    product_id: uuid.UUID
    quantity: Decimal = Field(gt=0, le=100000)  # in the ingredient's own unit, per portion


class RecipeIn(BaseModel):
    lines: list[RecipeLineIn] = Field(min_length=1, max_length=60)
    instructions: str | None = Field(default=None, max_length=5000)


class WasteIn(BaseModel):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    packaging_id: uuid.UUID | None = None
    quantity: Decimal = Field(gt=0, le=100000)
    reason: Literal["spillage", "preparation_waste", "returned_food", "damaged", "expired"]
    note: str | None = Field(default=None, max_length=300)


class ReservationIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    phone: str | None = Field(default=None, max_length=30)
    guests: int = Field(default=2, ge=1, le=500)
    starts_at: datetime | None = None  # none: the waiting list
    duration_minutes: int = Field(default=90, ge=15, le=720)
    table_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=500)


class ReservationPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    phone: str | None = Field(default=None, max_length=30)
    guests: int | None = Field(default=None, ge=1, le=500)
    starts_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=15, le=720)
    table_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=500)


class ReservationStatusIn(BaseModel):
    status: Literal["cancelled", "no_show"]


class SeatIn(BaseModel):
    table_id: uuid.UUID | None = None
