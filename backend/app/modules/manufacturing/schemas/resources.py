import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Resource = Literal["water", "electricity", "gas", "fuel", "raw_material", "other"]
SourceType = Literal["utility", "own_source", "supplier", "delivery", "other"]
SourceStatus = Literal["active", "inactive", "suspended"]
MeterUnit = Literal["L", "m3", "kWh", "kg", "t", "unit"]
ReadingType = Literal["normal", "correction", "rollover", "replacement"]
BalanceCategory = Literal["production", "cleaning", "staff_use", "process_reject", "measured_loss", "closing_stock"]


# ── Sources ────────────────────────────────────────────────────────────

class SupplySourceCreate(BaseModel):
    branch_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=150)
    resource: Resource = "water"
    source_type: SourceType = "utility"
    requires_permit: bool = False
    source_ref: str | None = None
    supplier_owner: str | None = None
    permit_reference: str | None = None
    approved_use: str | None = None
    status: SourceStatus = "inactive"
    is_verified: bool = False
    notes: str | None = None


class SupplySourceUpdate(BaseModel):
    branch_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)
    resource: Resource | None = None
    source_type: SourceType | None = None
    requires_permit: bool | None = None
    source_ref: str | None = None
    supplier_owner: str | None = None
    permit_reference: str | None = None
    approved_use: str | None = None
    status: SourceStatus | None = None
    is_verified: bool | None = None
    notes: str | None = None


class SupplySourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    name: str
    resource: str = "water"
    source_type: str
    requires_permit: bool = False
    source_ref: str | None = None
    supplier_owner: str | None = None
    permit_reference: str | None = None
    approved_use: str | None = None
    status: str
    is_verified: bool
    verified_by: uuid.UUID | None = None
    verified_at: datetime | None = None
    notes: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


# ── Meters ───────────────────────────────────────────────────────────────────

class MeterCreate(BaseModel):
    branch_id: uuid.UUID | None = None
    source_id: uuid.UUID
    meter_ref: str = Field(min_length=1, max_length=100)
    serial_number: str | None = None
    unit: MeterUnit = "m3"
    opening_reading: Decimal = Field(default=Decimal(0), ge=0)
    calibration_date: date | None = None
    calibration_due_date: date | None = None
    status: Literal["active", "inactive", "replaced"] = "active"
    replaces_meter_id: uuid.UUID | None = None
    notes: str | None = None


class MeterUpdate(BaseModel):
    branch_id: uuid.UUID | None = None
    meter_ref: str | None = Field(default=None, min_length=1, max_length=100)
    serial_number: str | None = None
    unit: MeterUnit | None = None
    opening_reading: Decimal | None = Field(default=None, ge=0)
    calibration_date: date | None = None
    calibration_due_date: date | None = None
    status: Literal["active", "inactive", "replaced"] | None = None
    notes: str | None = None


class MeterRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    source_id: uuid.UUID
    supply_source_name: str | None = None
    meter_ref: str
    serial_number: str | None = None
    unit: str
    opening_reading: Decimal
    calibration_date: date | None = None
    calibration_due_date: date | None = None
    status: str
    replaces_meter_id: uuid.UUID | None = None
    notes: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    calibration_days_left: int | None = None
    calibration_warning: str | None = None


# ── Meter readings ───────────────────────────────────────────────────────────

class MeterReadingCreate(BaseModel):
    reading_at: datetime
    reading_type: ReadingType = "normal"
    previous_reading: Decimal | None = None
    current_reading: Decimal = Field(ge=0)
    operator_id: uuid.UUID | None = None
    evidence_url: str | None = None
    correction_reason: str | None = None
    notes: str | None = None


class MeterReadingPost(MeterReadingCreate):
    meter_id: uuid.UUID


class MeterReadingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    meter_id: uuid.UUID
    reading_at: datetime
    reading_type: str
    previous_reading: Decimal
    current_reading: Decimal
    consumption: Decimal
    consumption_base: Decimal
    unit: str
    operator_id: uuid.UUID | None = None
    evidence_url: str | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    status: str
    correction_reason: str | None = None
    notes: str | None = None
    created_at: datetime | None = None


class MeterReadingReview(BaseModel):
    status: Literal["approved", "rejected"]
    note: str | None = None


# ── Intake ───────────────────────────────────────────────────────────────────

class MaterialIntakeCreate(BaseModel):
    branch_id: uuid.UUID | None = None
    source_id: uuid.UUID
    meter_id: uuid.UUID | None = None
    meter_reading_id: uuid.UUID | None = None
    intake_at: datetime
    product_id: uuid.UUID | None = None  # the raw material received, when it is a stocked product
    quantity: Decimal = Field(gt=0)
    unit: MeterUnit = "L"
    storage_ref: str | None = None
    storage_capacity: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None


class MaterialIntakeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    source_id: uuid.UUID
    supply_source_name: str | None = None
    meter_id: uuid.UUID | None = None
    meter_reading_id: uuid.UUID | None = None
    intake_at: datetime
    product_id: uuid.UUID | None = None
    quantity: Decimal
    unit: str
    quantity_base: Decimal
    storage_ref: str | None = None
    storage_capacity: Decimal | None = None
    status: str
    recorded_by: uuid.UUID | None = None
    notes: str | None = None
    created_at: datetime | None = None


# ── Usage ────────────────────────────────────────────────────────────

class UsageEntryCreate(BaseModel):
    branch_id: uuid.UUID | None = None
    period_date: date
    category: BalanceCategory
    resource: Resource = "water"
    quantity_base: Decimal = Field(ge=0)
    source_id: uuid.UUID | None = None
    meter_reading_id: uuid.UUID | None = None
    notes: str | None = None


class UsageEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    period_date: date
    category: str
    resource: str = "water"
    quantity_base: Decimal
    source_id: uuid.UUID | None = None
    meter_reading_id: uuid.UUID | None = None
    recorded_by: uuid.UUID | None = None
    notes: str | None = None
    created_at: datetime | None = None


class UsageSummary(BaseModel):
    resource: str = "water"
    unit: str = "L"  # the base unit every figure is in
    branch_id: uuid.UUID | None = None
    period_start: date
    period_end: date
    metered_base: Decimal
    intake_base: Decimal
    allocated_by_category: dict[str, Decimal]
    allocated_base: Decimal
    unallocated_base: Decimal
    exceptions: list[str] = []
