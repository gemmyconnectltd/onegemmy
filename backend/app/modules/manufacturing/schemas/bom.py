import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BomStatus = Literal["Draft", "Approved", "Archived"]


class BomItemCreate(BaseModel):
    component_product_id: uuid.UUID | None = None
    component_product_name: str | None = None
    quantity_required: int = Field(default=1, ge=0)
    unit_of_measure: str | None = None
    unit_cost: Decimal | None = Field(default=None, ge=0)


class BomItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bom_id: uuid.UUID
    component_product_id: uuid.UUID | None
    component_product_name: str | None
    quantity_required: int
    unit_of_measure: str | None = None
    unit_cost: Decimal | None = None


class BomCreate(BaseModel):
    name: str
    product_id: uuid.UUID | None = None
    product_name: str | None = None
    version: int | None = Field(default=None, ge=1)
    status: BomStatus = "Draft"
    effective_from: date | None = None
    effective_to: date | None = None
    notes: str | None = None
    items: list[BomItemCreate] = []


class BomUpdate(BaseModel):
    name: str | None = None
    product_id: uuid.UUID | None = None
    product_name: str | None = None
    status: BomStatus | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    notes: str | None = None
    items: list[BomItemCreate] | None = None


class BomRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    version: int
    status: str
    effective_from: date | None = None
    effective_to: date | None = None
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    product_id: uuid.UUID | None
    product_name: str | None
    notes: str | None
    items: list[BomItemRead] = []
    created_at: datetime | None = None
    updated_at: datetime | None = None
