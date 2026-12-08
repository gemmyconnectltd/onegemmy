import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

# Production resources for any manufacturer: what a source supplies and a meter measures.
RESOURCES = ("water", "electricity", "gas", "fuel", "raw_material", "other")

# Where a resource comes from. A source marked `requires_permit` can't be switched active without a permit reference
# (enforced in the service, not the UI).
SOURCE_TYPES = ("utility", "own_source", "supplier", "delivery", "other")
SOURCE_STATUSES = ("active", "inactive", "suspended")

# Units and their conversion to the resource's base unit: litres for liquids and gas, kWh for energy, kg for solids,
# or a plain count. A unit is only accepted for the resources it can measure.
UNITS: dict[str, tuple[Decimal, tuple[str, ...]]] = {
    "L": (Decimal(1), ("water", "fuel", "gas", "raw_material", "other")),
    "m3": (Decimal(1000), ("water", "fuel", "gas", "raw_material", "other")),
    "kWh": (Decimal(1), ("electricity", "other")),
    "kg": (Decimal(1), ("raw_material", "fuel", "gas", "other")),
    "t": (Decimal(1000), ("raw_material", "fuel", "other")),
    "unit": (Decimal(1), ("raw_material", "other")),
}
BASE_UNIT = {"water": "L", "fuel": "L", "gas": "L", "electricity": "kWh", "raw_material": "kg", "other": "unit"}

# What a meter reading is: a normal cumulative reading, an authorised correction, a meter rollover, or the reading
# that starts a replacement meter. A lower cumulative value is only accepted for the last three.
READING_TYPES = ("normal", "correction", "rollover", "replacement")

# Where a day's metered use went.
USAGE_CATEGORIES = (
    "production",  # used to make products
    "cleaning",  # cleaning and sanitation
    "staff_use",  # staff / domestic use
    "process_reject",  # process reject, backwash, scrap
    "measured_loss",  # measured losses (leaks, spills)
    "closing_stock",  # held in storage at close
)


class SupplySource(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """Where a production resource comes from: a utility, the business's own source (well, generator…), a supplier or a delivery."""

    __tablename__ = "manufacturing_supply_sources"

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    resource: Mapped[str] = mapped_column(String(20), nullable=False, default="water", server_default="water")
    source_type: Mapped[str] = mapped_column(String(30), nullable=False, default="utility", server_default="utility")
    requires_permit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    source_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    supplier_owner: Mapped[str | None] = mapped_column(String(255), nullable=True)
    permit_reference: Mapped[str | None] = mapped_column(String(150), nullable=True)
    approved_use: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="inactive", server_default="inactive")
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_manufacturing_supply_sources_tenant_name"),
        Index("ix_manufacturing_supply_sources_tenant_branch", "tenant_id", "branch_id", "status"),
    )


class Meter(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A meter on a source (water, electricity, gas…). Replacement is recorded by opening a new meter that names the one it replaces."""

    __tablename__ = "manufacturing_meters"

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_supply_sources.id", ondelete="RESTRICT"), nullable=False
    )
    meter_ref: Mapped[str] = mapped_column(String(100), nullable=False)
    serial_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    unit: Mapped[str] = mapped_column(String(10), nullable=False, default="m3", server_default="m3")
    opening_reading: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False, default=0, server_default="0")
    calibration_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    calibration_due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    replaces_meter_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_meters.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    source = relationship("SupplySource", lazy="joined")

    __table_args__ = (
        UniqueConstraint("tenant_id", "source_id", "meter_ref", name="uq_manufacturing_meters_tenant_source_ref"),
        Index("ix_manufacturing_meters_tenant_branch", "tenant_id", "branch_id", "status"),
    )


class MeterReading(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """One cumulative meter reading. Consumption is computed and frozen when the reading is recorded."""

    __tablename__ = "manufacturing_meter_readings"

    meter_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_meters.id", ondelete="RESTRICT"), nullable=False
    )
    reading_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reading_type: Mapped[str] = mapped_column(String(20), nullable=False, default="normal", server_default="normal")
    previous_reading: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    current_reading: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    consumption: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    consumption_base: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(10), nullable=False, default="m3", server_default="m3")
    operator_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    evidence_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default="pending")
    correction_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    meter = relationship("Meter", lazy="joined")

    __table_args__ = (
        UniqueConstraint("tenant_id", "meter_id", "reading_at", name="uq_manufacturing_readings_meter_time"),
        Index("ix_manufacturing_readings_tenant_meter_time", "tenant_id", "meter_id", "reading_at"),
        Index("ix_manufacturing_readings_tenant_status", "tenant_id", "status"),
    )


class MaterialIntake(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A documented intake of a resource or raw material into storage (what physically arrived)."""

    __tablename__ = "manufacturing_material_intakes"

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_supply_sources.id", ondelete="RESTRICT"), nullable=False
    )
    meter_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_meters.id", ondelete="SET NULL"), nullable=True
    )
    meter_reading_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_meter_readings.id", ondelete="SET NULL"), nullable=True
    )
    intake_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # The raw material received, when it is a stocked product (optional: a utility intake has none).
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="SET NULL"), nullable=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(10), nullable=False, default="L", server_default="L")
    quantity_base: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    storage_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    storage_capacity: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="recorded", server_default="recorded")
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    source = relationship("SupplySource", lazy="joined")

    __table_args__ = (
        Index("ix_manufacturing_intakes_tenant_branch_time", "tenant_id", "branch_id", "intake_at"),
        Index("ix_manufacturing_intakes_tenant_source_time", "tenant_id", "source_id", "intake_at"),
    )


class UsageEntry(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    """A documented allocation of a resource for a day. Meter consumption is the total; these lines explain where it went."""

    __tablename__ = "manufacturing_usage_entries"

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True
    )
    period_date: Mapped[date] = mapped_column(Date, nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    resource: Mapped[str] = mapped_column(String(20), nullable=False, default="water", server_default="water")
    quantity_base: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_supply_sources.id", ondelete="SET NULL"), nullable=True
    )
    meter_reading_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("manufacturing_meter_readings.id", ondelete="SET NULL"), nullable=True
    )
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_manufacturing_usage_tenant_branch_date", "tenant_id", "branch_id", "period_date"),
        Index("ix_manufacturing_usage_tenant_category", "tenant_id", "category"),
    )
