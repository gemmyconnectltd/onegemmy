import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BomStatus = Literal["Draft", "Approved", "Archived"]


class BomItemCreate(BaseModel):
    component_product_id: uuid.UUID | None = None
    component_product_name: str | None = None
    quantity_required: Decimal = Field(default=Decimal(1), gt=0)
    unit_of_measure: str | None = None
    unit_cost: Decimal | None = Field(default=None, ge=0)
    wastage_percent: Decimal | None = Field(default=None, ge=0, lt=100)
    is_optional: bool = False
    # A substitute for the components of the same group: not loaded into work orders unless chosen instead.
    is_alternative: bool = False
    alternative_group: str | None = Field(default=None, max_length=40)
    # The quantity is in this package of the component (2 bags), converted to its base unit when a work order loads it.
    packaging_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=2000)


class BomOperationIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    work_centre_id: uuid.UUID | None = None
    minutes_per_unit: Decimal = Field(default=Decimal(0), ge=0)
    setup_minutes: Decimal = Field(default=Decimal(0), ge=0)


class BomOperationRead(BomOperationIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    sequence: int


class BomOutputIn(BaseModel):
    product_id: uuid.UUID
    kind: Literal["by_product", "co_product"]
    quantity: Decimal = Field(gt=0)  # per output quantity of the recipe
    cost_share_percent: Decimal | None = Field(default=None, ge=0, lt=100)


class BomOutputRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    product_id: uuid.UUID | None
    product_name: str | None
    kind: str
    quantity: Decimal
    cost_share_percent: Decimal | None = None


class BomItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bom_id: uuid.UUID
    component_product_id: uuid.UUID | None
    component_product_name: str | None
    quantity_required: Decimal
    unit_of_measure: str | None = None
    unit_cost: Decimal | None = None
    wastage_percent: Decimal | None = None
    is_optional: bool = False
    is_alternative: bool = False
    alternative_group: str | None = None
    packaging_id: uuid.UUID | None = None
    notes: str | None = None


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
    # How much one run of the recipe makes (1 = quantities per unit) and the expected good share of it.
    output_quantity: Decimal = Field(default=Decimal(1), gt=0)
    yield_percent: Decimal | None = Field(default=None, gt=0, le=100)
    instructions: str | None = Field(default=None, max_length=20000)
    quality_specs: str | None = Field(default=None, max_length=20000)
    operations: list[BomOperationIn] = []
    outputs: list[BomOutputIn] = []


class BomUpdate(BaseModel):
    name: str | None = None
    product_id: uuid.UUID | None = None
    product_name: str | None = None
    status: BomStatus | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    notes: str | None = None
    items: list[BomItemCreate] | None = None
    output_quantity: Decimal | None = Field(default=None, gt=0)
    yield_percent: Decimal | None = Field(default=None, gt=0, le=100)
    instructions: str | None = Field(default=None, max_length=20000)
    quality_specs: str | None = Field(default=None, max_length=20000)
    operations: list[BomOperationIn] | None = None
    outputs: list[BomOutputIn] | None = None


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
    output_quantity: Decimal = Decimal(1)
    yield_percent: Decimal | None = None
    instructions: str | None = None
    quality_specs: str | None = None
    operations: list[BomOperationRead] = []
    outputs: list[BomOutputRead] = []
    created_at: datetime | None = None
    updated_at: datetime | None = None
