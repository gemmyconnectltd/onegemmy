import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

WorkOrderStatus = Literal["draft", "submitted", "approved", "in_progress", "completed", "reconciled", "closed", "cancelled"]


class ProductionItemCreate(BaseModel):
    product_id: uuid.UUID | None = None
    product_name: str | None = None
    wastage_quantity: Decimal = Field(default=Decimal(0), ge=0)
    # Total for the whole order (not per unit).
    quantity_required: Decimal = Field(default=Decimal(1), gt=0)
    unit_of_measure: str | None = Field(default=None, max_length=20)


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
    wastage_quantity: Decimal = Decimal(0)
    quantity_required: Decimal
    bom_qty_per_unit: Decimal | None = None
    is_variance: bool = False
    damaged_qty: Decimal = Decimal(0)
    issued_cost: Decimal | None = None
    issued_qty: Decimal = Decimal(0)
    actual_quantity: Decimal | None = None
    returned_quantity: Decimal = Decimal(0)
    unit_of_measure: str | None = None
    is_optional: bool = False
    expected_wastage: Decimal = Decimal(0)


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
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    responsible_id: uuid.UUID | None = None
    production_warehouse_id: uuid.UUID | None = None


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
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    responsible_id: uuid.UUID | None = None
    production_warehouse_id: uuid.UUID | None = None


class DamagedMaterial(BaseModel):
    item_id: uuid.UUID
    quantity: Decimal = Field(ge=0)


class MaterialUse(BaseModel):
    """What one material line really used in a run (actual consumption): used in the product, wasted, damaged."""
    item_id: uuid.UUID
    used: Decimal = Field(ge=0)
    wastage: Decimal = Field(default=Decimal(0), ge=0)
    damaged: Decimal = Field(default=Decimal(0), ge=0)


class CostInput(BaseModel):
    """A conversion cost for a run: a rate times hours (or units), or a described amount."""
    rate_id: uuid.UUID | None = None
    quantity: Decimal | None = Field(default=None, ge=0)  # hours for an hourly rate, units for a per-unit rate
    description: str | None = Field(default=None, max_length=255)
    amount: Decimal | None = Field(default=None, ge=0)


class ProductionCompletion(BaseModel):
    """What actually happened on the line: good and rejected units are counted apart, materials damaged on top of the plan, water used,
    downtime and the reason for any variance. `materials`, `labour`, `machine` and `overhead` are for businesses that switched on actual
    consumption and conversion costing; they are refused otherwise."""
    good_qty: int = Field(ge=0)
    rejected_qty: int = Field(default=0, ge=0)
    damaged: list[DamagedMaterial] = []
    actual_water_litres: Decimal | None = Field(default=None, ge=0)
    downtime_minutes: int | None = Field(default=None, ge=0)
    variance_reason: str | None = Field(default=None, max_length=2000)
    materials: list[MaterialUse] = []
    labour: list[CostInput] = []
    machine: list[CostInput] = []
    overhead: list[CostInput] = []


class OutputRun(ProductionCompletion):
    """One output run of a work order (partial production). `finish` completes the order with this run; anything still planned then
    needs `cancel_reason`."""
    notes: str | None = Field(default=None, max_length=2000)
    finish: bool = False
    cancel_reason: str | None = Field(default=None, max_length=2000)


class FinishOrder(BaseModel):
    """Complete a work order after its runs; the quantity not produced is cancelled with a reason."""
    cancel_reason: str | None = Field(default=None, max_length=2000)


class IssueLine(BaseModel):
    item_id: uuid.UUID
    quantity: Decimal = Field(gt=0)


class MaterialIssue(BaseModel):
    lines: list[IssueLine] = Field(min_length=1)
    note: str | None = Field(default=None, max_length=500)


class ReturnLine(BaseModel):
    item_id: uuid.UUID
    quantity: Decimal = Field(gt=0)
    condition: Literal["good", "damaged"] = "good"
    reason: str | None = Field(default=None, max_length=500)


class MaterialReturn(BaseModel):
    lines: list[ReturnLine] = Field(min_length=1)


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
    kind: str = "standard"
    rework_of_batch_id: uuid.UUID | None = None
    work_centre_id: uuid.UUID | None = None
    planned_start_at: datetime | None = None
    planned_end_at: datetime | None = None
    crew_size: int | None = None
    produced_good_qty: int = 0
    produced_rejected_qty: int = 0
    cancelled_qty: int = 0
    completion_count: int = 0
    estimated_cost: Decimal | None = None
    labour_cost: Decimal | None = None
    machine_cost: Decimal | None = None
    overhead_cost: Decimal | None = None
    byproduct_credit: Decimal | None = None
    total_cost: Decimal | None = None
    priority: str = "normal"
    responsible_id: uuid.UUID | None = None
    production_warehouse_id: uuid.UUID | None = None
    paused_at: datetime | None = None
    pause_reason: str | None = None
    plan_id: uuid.UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
