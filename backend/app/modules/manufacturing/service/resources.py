import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.manufacturing.models.resources import (
    BASE_UNIT,
    RESOURCES,
    SOURCE_TYPES,
    UNITS,
    USAGE_CATEGORIES,
    MaterialIntake,
    Meter,
    MeterReading,
    SupplySource,
    UsageEntry,
)
from app.modules.manufacturing.repository import (
    MaterialIntakeRepository,
    MeterReadingRepository,
    MeterRepository,
    SupplySourceRepository,
    UsageEntryRepository,
)
from app.modules.manufacturing.schemas import (
    MaterialIntakeCreate,
    MaterialIntakeRead,
    MeterCreate,
    MeterRead,
    MeterReadingCreate,
    MeterReadingRead,
    MeterReadingReview,
    MeterUpdate,
    SupplySourceCreate,
    SupplySourceRead,
    SupplySourceUpdate,
    UsageEntryCreate,
    UsageEntryRead,
    UsageSummary,
)

TOLERANCE = Decimal("0.001")


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _check_unit(unit: str, resource: str) -> None:
    """A unit is only accepted for the resources it can measure (kWh for electricity, litres or m3 for liquids…)."""
    known = UNITS.get(unit)
    if known is None or resource not in known[1]:
        allowed = ", ".join(u for u, (_, rs) in UNITS.items() if resource in rs) or "none"
        raise ValidationError(f"'{unit}' can't measure {resource.replace('_', ' ')}. Use: {allowed}.")


def _base_qty(value: Decimal, unit: str) -> Decimal:
    """The quantity in the resource's base unit (litres, kWh, kg or a count)."""
    known = UNITS.get(unit)
    if known is None:
        raise ValidationError(f"Unsupported unit '{unit}'")
    return _d(value) * known[0]


# ── Sources ────────────────────────────────────────────────────────────

def _validate_source_activation(
    source_type: str, status: str, is_verified: bool, permit_reference: str | None,
    resource: str = "water", requires_permit: bool = False,
) -> None:
    if source_type not in SOURCE_TYPES:
        raise ValidationError("Unknown source type")
    if resource not in RESOURCES:
        raise ValidationError("Unknown resource")
    if status != "active":
        return
    if not is_verified:
        raise ValidationError("Verify the source before switching it active")
    if requires_permit and not (permit_reference or "").strip():
        raise ValidationError("This source needs a permit or authorisation reference before it can be switched active")


async def list_supply_sources(
    db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
    branch_id: uuid.UUID | None = None, status: str | None = None,
) -> list[SupplySourceRead]:
    rows = await SupplySourceRepository(db).list_for_tenant(tenant_id, offset, limit, branch_id, status)
    return [SupplySourceRead.model_validate(r) for r in rows]


async def get_supply_source(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID
) -> SupplySourceRead:
    obj = await SupplySourceRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Source not found")
    return SupplySourceRead.model_validate(obj)


async def count_supply_sources(
    db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None,
    status: str | None = None,
) -> int:
    return await SupplySourceRepository(db).count_for_tenant(tenant_id, branch_id, status)


async def create_supply_source(
    db: AsyncSession, tenant_id: uuid.UUID, data: SupplySourceCreate, actor_id: uuid.UUID | None
) -> SupplySourceRead:
    _validate_source_activation(data.source_type, data.status, data.is_verified, data.permit_reference, data.resource, data.requires_permit)
    obj = SupplySource(tenant_id=tenant_id, **data.model_dump())
    if data.is_verified:
        obj.verified_by = actor_id
        obj.verified_at = datetime.now(UTC)
    await SupplySourceRepository(db).save(obj)
    await db.commit()
    return SupplySourceRead.model_validate(obj)


async def update_supply_source(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: SupplySourceUpdate,
    actor_id: uuid.UUID | None,
) -> SupplySourceRead:
    repo = SupplySourceRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Source not found")
    payload = data.model_dump(exclude_unset=True)
    source_type = payload.get("source_type", obj.source_type)
    status = payload.get("status", obj.status)
    is_verified = payload.get("is_verified", obj.is_verified)
    permit_reference = payload.get("permit_reference", obj.permit_reference)
    _validate_source_activation(source_type, status, is_verified, permit_reference,
                                payload.get("resource", obj.resource), payload.get("requires_permit", obj.requires_permit))
    if is_verified and not obj.is_verified:
        obj.verified_by = actor_id
        obj.verified_at = datetime.now(UTC)
    for field, value in payload.items():
        setattr(obj, field, value)
    await repo.save(obj)
    await db.commit()
    return SupplySourceRead.model_validate(obj)


async def delete_supply_source(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID
) -> None:
    repo = SupplySourceRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Source not found")
    await repo.delete(obj)
    await db.commit()


# ── Meters ───────────────────────────────────────────────────────────────────

CALIBRATION_WARNING_DAYS = 30


def _meter_read(meter: Meter) -> MeterRead:
    data = MeterRead.model_validate(meter)
    if meter.source is not None:
        data.supply_source_name = meter.source.name
    if meter.calibration_due_date is not None:
        days = (meter.calibration_due_date - datetime.now(UTC).date()).days
        data.calibration_days_left = days
        data.calibration_warning = ("Calibration overdue" if days < 0 else f"Calibration due in {days} day{'s' if days != 1 else ''}"
                                    if days <= CALIBRATION_WARNING_DAYS else None)
    return data


def _require_calibration(status: str | None, calibration_date) -> None:
    """A meter whose readings feed production and costing must be verified: no active meter without its calibration/verification date."""
    if status == "active" and calibration_date is None:
        raise ValidationError("Record the meter's calibration or verification date before making it active")


async def _source_for_tenant(
    db: AsyncSession, tenant_id: uuid.UUID, source_id: uuid.UUID
) -> SupplySource:
    source = await SupplySourceRepository(db).get_by_id_for_tenant(tenant_id, source_id)
    if source is None:
        raise ValidationError("Source not found in this company")
    return source


async def list_meters(
    db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
    branch_id: uuid.UUID | None = None, source_id: uuid.UUID | None = None,
) -> list[MeterRead]:
    rows = await MeterRepository(db).list_for_tenant(
        tenant_id, offset, limit, branch_id, source_id
    )
    return [_meter_read(r) for r in rows]


async def count_meters(
    db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None,
    source_id: uuid.UUID | None = None,
) -> int:
    return await MeterRepository(db).count_for_tenant(tenant_id, branch_id, source_id)


async def get_meter(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> MeterRead:
    obj = await MeterRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Meter not found")
    return _meter_read(obj)


async def create_meter(
    db: AsyncSession, tenant_id: uuid.UUID, data: MeterCreate
) -> MeterRead:
    source = await _source_for_tenant(db, tenant_id, data.source_id)
    _check_unit(data.unit, source.resource)
    _require_calibration(data.status, data.calibration_date)
    if data.status == "active" and source.status != "active":
        raise ValidationError("Activate and verify the source before activating a meter on it")
    if data.replaces_meter_id is not None:
        replaced = await MeterRepository(db).get_by_id_for_tenant(tenant_id, data.replaces_meter_id)
        if replaced is None:
            raise ValidationError("Replaced meter not found in this company")
    obj = Meter(tenant_id=tenant_id, **data.model_dump())
    await MeterRepository(db).save(obj)
    await db.commit()
    return _meter_read(obj)


async def update_meter(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: MeterUpdate
) -> MeterRead:
    repo = MeterRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Meter not found")
    payload = data.model_dump(exclude_unset=True)
    if payload.get("unit", obj.unit) not in UNITS or obj.source.resource not in UNITS[payload.get("unit", obj.unit)][1]:
        raise ValidationError("Meter unit must be m3 or L")
    _require_calibration(payload.get("status", obj.status) if ("status" in payload or "calibration_date" in payload) else None,
                         payload.get("calibration_date", obj.calibration_date))
    if payload.get("status") == "active":
        source = await _source_for_tenant(db, tenant_id, obj.source_id)
        if source.status != "active":
            raise ValidationError("Activate and verify the source before activating this meter")
    for field, value in payload.items():
        setattr(obj, field, value)
    await repo.save(obj)
    await db.commit()
    return _meter_read(obj)


async def delete_meter(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> None:
    repo = MeterRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Meter not found")
    await repo.delete(obj)
    await db.commit()


# ── Meter readings ───────────────────────────────────────────────────────────

async def list_meter_readings(
    db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
    meter_id: uuid.UUID | None = None, status: str | None = None,
) -> list[MeterReadingRead]:
    rows = await MeterReadingRepository(db).list_for_tenant(tenant_id, offset, limit, meter_id, status)
    return [MeterReadingRead.model_validate(r) for r in rows]


async def count_meter_readings(
    db: AsyncSession, tenant_id: uuid.UUID, meter_id: uuid.UUID | None = None,
    status: str | None = None,
) -> int:
    return await MeterReadingRepository(db).count_for_tenant(tenant_id, meter_id, status)


async def get_meter_reading(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID
) -> MeterReadingRead:
    obj = await MeterReadingRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Meter reading not found")
    return MeterReadingRead.model_validate(obj)


async def create_meter_reading(
    db: AsyncSession, tenant_id: uuid.UUID, meter_id: uuid.UUID, data: MeterReadingCreate,
    actor_id: uuid.UUID | None,
) -> MeterReadingRead:
    meter = await MeterRepository(db).get_by_id_for_tenant(tenant_id, meter_id)
    if meter is None:
        raise NotFoundError("Meter not found")
    if meter.status != "active":
        raise ValidationError("Readings can only be recorded on an active meter")
    source = await SupplySourceRepository(db).get_by_id_for_tenant(tenant_id, meter.source_id)
    if source is None or source.status != "active":
        raise ValidationError("Readings can only be recorded against an active source")

    repo = MeterReadingRepository(db)
    if await repo.exists_at(tenant_id, meter_id, data.reading_at):
        raise ConflictError("A reading already exists for this meter at that date and time")

    last = await repo.last_for_meter(tenant_id, meter_id)
    previous = _d(last.current_reading) if last is not None else _d(meter.opening_reading)
    if (
        data.previous_reading is not None
        and data.reading_type != "replacement"
        and abs(_d(data.previous_reading) - previous) > TOLERANCE
    ):
        raise ValidationError(
            "Previous reading does not match the meter's last recorded reading "
            f"({previous})"
        )
    current = _d(data.current_reading)
    if current < previous and data.reading_type not in ("correction", "rollover", "replacement"):
        raise ValidationError(
            "A reading lower than the last cumulative reading needs a correction, rollover or "
            "meter replacement"
        )
    if data.reading_type != "normal" and len((data.correction_reason or "").strip()) < 5:
        raise ValidationError(f"Give a reason of at least 5 characters for a {data.reading_type}")
    at = data.reading_at if data.reading_at.tzinfo else data.reading_at.replace(tzinfo=UTC)
    last_at = None if last is None else last.reading_at if last.reading_at.tzinfo else last.reading_at.replace(tzinfo=UTC)
    if last is not None and data.reading_type == "normal" and at <= last_at:
        raise ValidationError("A reading must be later than the meter's last reading; record an earlier one as a correction")

    consumption = current - previous
    obj = MeterReading(
        tenant_id=tenant_id,
        meter_id=meter_id,
        reading_at=data.reading_at,
        reading_type=data.reading_type,
        previous_reading=previous,
        current_reading=current,
        consumption=consumption,
        consumption_base=_base_qty(consumption, meter.unit),
        unit=meter.unit,
        operator_id=data.operator_id or actor_id,
        evidence_url=data.evidence_url,
        status="pending",
        correction_reason=data.correction_reason,
        notes=data.notes,
    )
    await repo.save(obj)
    await db.commit()
    return MeterReadingRead.model_validate(obj)


async def review_meter_reading(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: MeterReadingReview,
    actor_id: uuid.UUID | None, actor_is_owner: bool = False,
) -> MeterReadingRead:
    from app.core.sod import enforce
    repo = MeterReadingRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Meter reading not found")
    if obj.status != "pending":
        raise ConflictError("This reading has already been reviewed")
    await enforce(db, tenant_id, "meter_reading_review", creator_id=obj.operator_id, actor_id=actor_id, actor_is_owner=actor_is_owner,
                  entity_type="meter_reading", entity_id=str(obj.id))
    obj.status = data.status
    obj.reviewed_by = actor_id
    obj.reviewed_at = datetime.now(UTC)
    if data.note:
        obj.notes = ((obj.notes or "") + "\n" + data.note).strip()
    await repo.save(obj)
    await db.commit()
    return MeterReadingRead.model_validate(obj)


# ── Intake ───────────────────────────────────────────────────────────────────

async def list_material_intakes(
    db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
    branch_id: uuid.UUID | None = None, source_id: uuid.UUID | None = None,
) -> list[MaterialIntakeRead]:
    rows = await MaterialIntakeRepository(db).list_for_tenant(
        tenant_id, offset, limit, branch_id, source_id
    )
    out = []
    for row in rows:
        item = MaterialIntakeRead.model_validate(row)
        if row.source is not None:
            item.supply_source_name = row.source.name
        out.append(item)
    return out


async def count_material_intakes(
    db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None,
    source_id: uuid.UUID | None = None,
) -> int:
    return await MaterialIntakeRepository(db).count_for_tenant(tenant_id, branch_id, source_id)


async def get_material_intake(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID
) -> MaterialIntakeRead:
    row = await MaterialIntakeRepository(db).get_by_id_for_tenant(tenant_id, id)
    if row is None:
        raise NotFoundError("Material intake not found")
    item = MaterialIntakeRead.model_validate(row)
    if row.source is not None:
        item.supply_source_name = row.source.name
    return item


async def create_material_intake(
    db: AsyncSession, tenant_id: uuid.UUID, data: MaterialIntakeCreate, actor_id: uuid.UUID | None
) -> MaterialIntakeRead:
    source = await _source_for_tenant(db, tenant_id, data.source_id)
    _check_unit(data.unit, source.resource)
    if data.product_id is not None:
        from app.modules.inventory.models.product import Product
        product = await db.get(Product, data.product_id)
        if product is None or product.tenant_id != tenant_id:
            raise ValidationError("Choose a product from this company")
    if data.meter_id is not None:
        meter = await MeterRepository(db).get_by_id_for_tenant(tenant_id, data.meter_id)
        if meter is None:
            raise ValidationError("Meter not found in this company")
        if meter.source_id != data.source_id:
            raise ValidationError("Meter does not belong to the selected source")
    if data.meter_reading_id is not None:
        reading = await MeterReadingRepository(db).get_by_id_for_tenant(
            tenant_id, data.meter_reading_id
        )
        if reading is None:
            raise ValidationError("Meter reading not found in this company")
        if data.meter_id is not None and reading.meter_id != data.meter_id:
            raise ValidationError("Meter reading does not belong to the selected meter")

    obj = MaterialIntake(
        tenant_id=tenant_id,
        branch_id=data.branch_id,
        source_id=data.source_id,
        meter_id=data.meter_id,
        meter_reading_id=data.meter_reading_id,
        intake_at=data.intake_at,
        product_id=data.product_id,
        quantity=data.quantity,
        unit=data.unit,
        quantity_base=_base_qty(data.quantity, data.unit),
        storage_ref=data.storage_ref,
        storage_capacity=data.storage_capacity,
        recorded_by=actor_id,
        notes=data.notes,
    )
    await MaterialIntakeRepository(db).save(obj)
    await db.commit()
    return await get_material_intake(db, tenant_id, obj.id)


# ── Usage ────────────────────────────────────────────────────────────

async def list_balance_entries(
    db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
    branch_id: uuid.UUID | None = None, category: str | None = None,
    period_start=None, period_end=None,
) -> list[UsageEntryRead]:
    rows = await UsageEntryRepository(db).list_for_tenant(
        tenant_id, offset, limit, branch_id, category, period_start, period_end
    )
    return [UsageEntryRead.model_validate(r) for r in rows]


async def count_balance_entries(
    db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None,
    category: str | None = None, period_start=None, period_end=None,
) -> int:
    return await UsageEntryRepository(db).count_for_tenant(
        tenant_id, branch_id, category, period_start, period_end
    )


async def create_balance_entry(
    db: AsyncSession, tenant_id: uuid.UUID, data: UsageEntryCreate,
    actor_id: uuid.UUID | None,
) -> UsageEntryRead:
    if data.category not in USAGE_CATEGORIES:
        raise ValidationError("Unknown usage category")
    if data.resource not in RESOURCES:
        raise ValidationError("Unknown resource")
    if data.source_id is not None:
        await _source_for_tenant(db, tenant_id, data.source_id)
    obj = UsageEntry(
        tenant_id=tenant_id,
        branch_id=data.branch_id,
        period_date=data.period_date,
        category=data.category,
        resource=data.resource,
        quantity_base=data.quantity_base,
        source_id=data.source_id,
        meter_reading_id=data.meter_reading_id,
        recorded_by=actor_id,
        notes=data.notes,
    )
    await UsageEntryRepository(db).save(obj)
    await db.commit()
    return UsageEntryRead.model_validate(obj)


async def usage_summary(
    db: AsyncSession, tenant_id: uuid.UUID, period_start, period_end,
    branch_id: uuid.UUID | None = None, resource: str = "water",
) -> UsageSummary:
    """One resource's balance for a period: metered use (approved readings), recorded intake and where it went."""
    if resource not in RESOURCES:
        raise ValidationError("Unknown resource")
    unit = BASE_UNIT[resource]
    if period_start > period_end:
        raise ValidationError("The period start must not be after the period end")

    meter_where = [
        MeterReading.tenant_id == tenant_id,
        MeterReading.status == "approved",
        SupplySource.resource == resource,
        MeterReading.reading_at >= datetime.combine(period_start, datetime.min.time(), tzinfo=UTC),
        MeterReading.reading_at < datetime.combine(period_end, datetime.max.time(), tzinfo=UTC),
    ]
    if branch_id:
        meter_where.append(Meter.branch_id == branch_id)
    meter_total = (
        await db.execute(
            select(func.coalesce(func.sum(MeterReading.consumption_base), 0))
            .select_from(MeterReading)
            .join(Meter, Meter.id == MeterReading.meter_id)
            .join(SupplySource, SupplySource.id == Meter.source_id)
            .where(*meter_where)
        )
    ).scalar_one()

    intake_where = [
        MaterialIntake.tenant_id == tenant_id,
        MaterialIntake.intake_at >= datetime.combine(period_start, datetime.min.time(), tzinfo=UTC),
        MaterialIntake.intake_at < datetime.combine(period_end, datetime.max.time(), tzinfo=UTC),
    ]
    if branch_id:
        intake_where.append(MaterialIntake.branch_id == branch_id)
    intake_total = (
        await db.execute(
            select(func.coalesce(func.sum(MaterialIntake.quantity_base), 0))
            .join(SupplySource, SupplySource.id == MaterialIntake.source_id)
            .where(*intake_where, SupplySource.resource == resource)
        )
    ).scalar_one()

    alloc_where = [
        UsageEntry.tenant_id == tenant_id,
        UsageEntry.period_date >= period_start,
        UsageEntry.period_date <= period_end,
        UsageEntry.resource == resource,
    ]
    if branch_id:
        alloc_where.append(UsageEntry.branch_id == branch_id)
    rows = (
        await db.execute(
            select(
                UsageEntry.category,
                func.coalesce(func.sum(UsageEntry.quantity_base), 0),
            )
            .where(*alloc_where)
            .group_by(UsageEntry.category)
        )
    ).all()
    allocated = {category: _d(total) for category, total in rows}
    allocated_total = sum(allocated.values(), Decimal(0))

    metered = _d(meter_total)
    intake = _d(intake_total)
    unallocated = metered - allocated_total
    exceptions: list[str] = []
    if allocated_total > metered + TOLERANCE:
        exceptions.append(
            f"Allocated use exceeds metered consumption by {allocated_total - metered} {unit}"
        )
    elif unallocated > TOLERANCE:
        exceptions.append(f"{unallocated} {unit} of metered consumption is unallocated")
    if metered > TOLERANCE and intake > TOLERANCE and abs(metered - intake) > TOLERANCE:
        exceptions.append(
            f"Recorded intake ({intake} {unit}) differs from metered consumption ({metered} {unit})"
        )
    missing = [c for c in USAGE_CATEGORIES if c not in allocated]
    if missing and metered > TOLERANCE:
        exceptions.append("No allocation recorded for: " + ", ".join(missing))

    return UsageSummary(
        resource=resource,
        unit=unit,
        branch_id=branch_id,
        period_start=period_start,
        period_end=period_end,
        metered_base=metered,
        intake_base=intake,
        allocated_by_category=allocated,
        allocated_base=allocated_total,
        unallocated_base=unallocated,
        exceptions=exceptions,
    )
