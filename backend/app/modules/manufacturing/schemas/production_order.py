import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

WorkOrderStatus = Literal["draft", "submitted", "approved", "in_progress", "completed", "reconciled", "closed", "cancelled"]


class ProductionItemCreate(BaseModel):
    product_id: uuid.UUID | None = None
    product_name: str | None = None
    wastage_quantity: int = Field(default=0, ge=0)
    # Total for the whole order (not per unit).
    quantity_required: int = Field(default=1, ge=1)


class ProductionItemUpdate(BaseModel):
    product_id: uuid.UUID | None = None
    product_name: str | None = None
    quantity_required: int | None = Field(default=None, ge=1)


class ProductionItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    production_order_id: uuid.UUID
    product_id: uuid.UUID | None
    product_name: str | None
    wastage_quantity: int = 0
    quantity_required: int
    bom_qty_per_unit: int | None = None
    is_variance: bool = False
    damaged_qty: int = 0
    issued_cost: Decimal | None = None


class ProductionOrderCreate(BaseModel):
    branch_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    product_name: str | None = None
    quantity: int = Field(default=1, ge=1)
    # Kept for older clients: a work order always starts as a draft.
    status: str = "draft"
    scheduled_date: date | None = None
    notes: str | None = None
    # Leave empty to load the components from the SKU's approved default BOM (or pick another approved version with bom_id).
    items: list[ProductionItemCreate] = []
    bom_id: uuid.UUID | None = None
    shift: str | None = Field(default=None, max_length=30)
    line_equipment: str | None = Field(default=None, max_length=120)
    water_allocation_litres: Decimal | None = Field(default=None, ge=0)
    operator_id: uuid.UUID | None = None
    supervisor_id: uuid.UUID | None = None


class ProductionOrderUpdate(BaseModel):
    branch_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    product_name: str | None = None
    quantity: int | None = Field(default=None, ge=1)
    # Status moves only through the lifecycle actions (submit, approve, start, complete, reconcile, close, cancel).
    status: str | None = None
    scheduled_date: date | None = None
    notes: str | None = None
    items: list[ProductionItemCreate] | None = None
    bom_id: uuid.UUID | None = None
    shift: str | None = Field(default=None, max_length=30)
    line_equipment: str | None = Field(default=None, max_length=120)
    water_allocation_litres: Decimal | None = Field(default=None, ge=0)
    operator_id: uuid.UUID | None = None
    supervisor_id: uuid.UUID | None = None


class DamagedMaterial(BaseModel):
    item_id: uuid.UUID
    quantity: int = Field(ge=0)


class ProductionCompletion(BaseModel):
    """What actually happened on the line: good and rejected units are counted apart, materials damaged on top of the plan, water used,
    downtime and the reason for any variance."""
    good_qty: int = Field(ge=0)
    rejected_qty: int = Field(default=0, ge=0)
    damaged: list[DamagedMaterial] = []
    actual_water_litres: Decimal | None = Field(default=None, ge=0)
    downtime_minutes: int | None = Field(default=None, ge=0)
    variance_reason: str | None = Field(default=None, max_length=2000)


class ProductionAction(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class ProductionOrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    order_number: str
    product_id: uuid.UUID | None
    product_name: str | None
    quantity: int
    status: str
    scheduled_date: date | None
    completed_at: datetime | None
    notes: str | None
    items: list[ProductionItemRead] = []
    bom_id: uuid.UUID | None = None
    bom_name: str | None = None
    bom_version: int | None = None
    shift: str | None = None
    line_equipment: str | None = None
    planned_litres: Decimal | None = None
    water_allocation_litres: Decimal | None = None
    operator_id: uuid.UUID | None = None
    supervisor_id: uuid.UUID | None = None
    created_by: uuid.UUID | None = None
    submitted_at: datetime | None = None
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    started_at: datetime | None = None
    completed_by: uuid.UUID | None = None
    reconciled_by: uuid.UUID | None = None

    @computed_field
    @property
    def self_approved(self) -> bool:
        """The owner approved a work order they created, or reconciled one they completed (allowed only by Business Settings › Approvals)."""
        return bool((self.approved_by and self.approved_by == self.created_by) or (self.reconciled_by and self.reconciled_by == self.completed_by))

    reconciled_at: datetime | None = None
    closed_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancel_reason: str | None = None
    good_qty: int | None = None
    rejected_qty: int | None = None
    actual_water_litres: Decimal | None = None
    downtime_minutes: int | None = None
    variance_reason: str | None = None
    reconciliation: dict | None = None
    material_cost: Decimal | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
