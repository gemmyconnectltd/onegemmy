"""Manufacturing resources (water, electricity, gas, raw materials…): meter readings must move forward and reconcile to intake and
allocation, BOMs are versioned and immutable once approved, and SKU container rules hold."""
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.core.exceptions import ConflictError, ValidationError
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.schemas import (
    BomCreate,
    BomItemCreate,
    BomUpdate,
    MaterialIntakeCreate,
    MeterCreate,
    MeterReadingCreate,
    MeterReadingReview,
    SkuProfileCreate,
    SkuProfileUpdate,
    SupplySourceCreate,
    SupplySourceUpdate,
    UsageEntryCreate,
)
from app.modules.manufacturing.service.bom import approve_bom, create_bom, update_bom
from app.modules.manufacturing.service.resources import (
    create_balance_entry,
    create_material_intake,
    create_meter,
    create_meter_reading,
    create_supply_source,
    review_meter_reading,
    update_supply_source,
    usage_summary,
)
from app.modules.manufacturing.service.sku_profile import (
    create_sku_profile,
    update_sku_profile,
)
from app.modules.tenants.models import Tenant

pytestmark = pytest.mark.db


async def factory(db):
    tenant = Tenant(name="Bottler", slug=uuid.uuid4().hex, features={"manufacturing": True})
    db.add(tenant)
    await db.flush()
    bottle = Product(tenant_id=tenant.id, name="500ml bottle", stock=0)
    cap = Product(tenant_id=tenant.id, name="Cap", stock=100)
    db.add_all([bottle, cap])
    await db.flush()
    return tenant, bottle, cap


async def active_source(db, tenant_id):
    return await create_supply_source(
        db, tenant_id,
        SupplySourceCreate(
            name="Mains water", source_type="utility", status="active", is_verified=True
        ),
        actor_id=None,
    )


async def test_source_activation_requires_verification_and_permit(db):
    tenant, _bottle, _cap = await factory(db)

    with pytest.raises(ValidationError):
        await create_supply_source(
            db, tenant.id,
            SupplySourceCreate(name="Unverified", source_type="utility", status="active"),
            actor_id=None,
        )
    with pytest.raises(ValidationError):
        await create_supply_source(
            db, tenant.id,
            SupplySourceCreate(
                name="Borehole", source_type="own_source", requires_permit=True, status="active", is_verified=True
            ),
            actor_id=None,
        )

    source = await create_supply_source(
        db, tenant.id,
        SupplySourceCreate(name="Borehole", source_type="own_source", requires_permit=True, is_verified=True),
        actor_id=None,
    )
    with pytest.raises(ValidationError):
        await update_supply_source(
            db, tenant.id, source.id, SupplySourceUpdate(status="active"), actor_id=None
        )
    activated = await update_supply_source(
        db, tenant.id, source.id,
        SupplySourceUpdate(status="active", permit_reference="WRA/2026/123"),
        actor_id=None,
    )
    assert activated.status == "active"


async def test_meter_needs_active_source(db):
    tenant, _bottle, _cap = await factory(db)
    inactive = await create_supply_source(
        db, tenant.id, SupplySourceCreate(name="Spare", source_type="utility"), actor_id=None
    )
    with pytest.raises(ValidationError):
        await create_meter(
            db, tenant.id,
            MeterCreate(source_id=inactive.id, meter_ref="M-1", unit="m3"),
        )


async def test_meter_readings_move_forward_and_compute_consumption(db):
    tenant, _bottle, _cap = await factory(db)
    source = await active_source(db, tenant.id)
    meter = await create_meter(
        db, tenant.id,
        MeterCreate(source_id=source.id, meter_ref="M-1", unit="m3", opening_reading=0, calibration_date=date(2026, 1, 1)),
    )

    first = await create_meter_reading(
        db, tenant.id, meter.id,
        MeterReadingCreate(reading_at=datetime(2026, 1, 1, tzinfo=UTC), current_reading=Decimal(10)),
        actor_id=None,
    )
    assert first.previous_reading == Decimal(0)
    assert first.consumption == Decimal(10)
    assert first.consumption_base == Decimal(10000)
    assert first.status == "pending"

    second = await create_meter_reading(
        db, tenant.id, meter.id,
        MeterReadingCreate(reading_at=datetime(2026, 1, 2, tzinfo=UTC), current_reading=Decimal(25)),
        actor_id=None,
    )
    assert second.previous_reading == Decimal(10)
    assert second.consumption == Decimal(15)
    assert second.consumption_base == Decimal(15000)

    with pytest.raises(ValidationError):
        await create_meter_reading(
            db, tenant.id, meter.id,
            MeterReadingCreate(
                reading_at=datetime(2026, 1, 3, tzinfo=UTC), current_reading=Decimal(5)
            ),
            actor_id=None,
        )
    with pytest.raises(ValidationError):
        await create_meter_reading(
            db, tenant.id, meter.id,
            MeterReadingCreate(
                reading_at=datetime(2026, 1, 3, tzinfo=UTC),
                current_reading=Decimal(30),
                previous_reading=Decimal(999),
            ),
            actor_id=None,
        )
    with pytest.raises(ValidationError):
        await create_meter_reading(
            db, tenant.id, meter.id,
            MeterReadingCreate(
                reading_at=datetime(2026, 1, 3, tzinfo=UTC),
                current_reading=Decimal(4),
                reading_type="correction",
                correction_reason="x",
            ),
            actor_id=None,
        )
    with pytest.raises(ConflictError):
        await create_meter_reading(
            db, tenant.id, meter.id,
            MeterReadingCreate(reading_at=datetime(2026, 1, 2, tzinfo=UTC), current_reading=Decimal(40)),
            actor_id=None,
        )


async def test_usage_reconciles_readings_intake_and_allocation(db):
    tenant, _bottle, _cap = await factory(db)
    source = await active_source(db, tenant.id)
    meter = await create_meter(
        db, tenant.id,
        MeterCreate(source_id=source.id, meter_ref="M-1", unit="m3", opening_reading=0, calibration_date=date(2026, 1, 1)),
    )
    reading = await create_meter_reading(
        db, tenant.id, meter.id,
        MeterReadingCreate(reading_at=datetime(2026, 2, 1, tzinfo=UTC), current_reading=Decimal(10)),
        actor_id=None,
    )
    await review_meter_reading(
        db, tenant.id, reading.id, MeterReadingReview(status="approved"), actor_id=None
    )

    await create_material_intake(
        db, tenant.id,
        MaterialIntakeCreate(
            source_id=source.id, meter_id=meter.id, meter_reading_id=reading.id,
            intake_at=datetime(2026, 2, 1, tzinfo=UTC), quantity=Decimal(10), unit="m3",
        ),
        actor_id=None,
    )
    for category, volume in (
        ("production", 8000),
        ("cleaning", 1000),
        ("staff_use", 500),
    ):
        await create_balance_entry(
            db, tenant.id,
            UsageEntryCreate(
                period_date=date(2026, 2, 1), category=category, quantity_base=Decimal(volume)
            ),
            actor_id=None,
        )

    summary = await usage_summary(db, tenant.id, date(2026, 2, 1), date(2026, 2, 1))
    assert summary.metered_base == Decimal(10000)
    assert summary.intake_base == Decimal(10000)
    assert summary.allocated_base == Decimal(9500)
    assert summary.unallocated_base == Decimal(500)
    assert any("unallocated" in e for e in summary.exceptions)
    assert any(e.startswith("No allocation recorded") for e in summary.exceptions)
    assert not any("Recorded intake" in e for e in summary.exceptions)


async def test_bom_is_versioned_and_immutable_once_approved(db):
    tenant, bottle, cap = await factory(db)
    v1 = await create_bom(
        db, tenant.id,
        BomCreate(
            name="Bottle recipe", product_id=bottle.id,
            items=[BomItemCreate(component_product_id=cap.id, quantity_required=1)],
        ),
    )
    assert v1.version == 1 and v1.status == "Draft"

    with pytest.raises(ValidationError):
        await update_bom(db, tenant.id, v1.id, BomUpdate(status="Approved"))

    await approve_bom(db, tenant.id, v1.id, actor_id=None)
    with pytest.raises(ConflictError):
        await update_bom(db, tenant.id, v1.id, BomUpdate(name="Renamed"))

    v2 = await create_bom(
        db, tenant.id,
        BomCreate(
            name="Bottle recipe", product_id=bottle.id,
            items=[BomItemCreate(component_product_id=cap.id, quantity_required=2)],
        ),
    )
    assert v2.version == 2
    await approve_bom(db, tenant.id, v2.id, actor_id=None)

    from app.modules.manufacturing.repository import BomRepository
    approved = await BomRepository(db).approved_for_product(tenant.id, bottle.id)
    assert approved is not None and approved.version == 2
    archived = await BomRepository(db).get_by_id_for_tenant(tenant.id, v1.id)
    assert archived.status == "Archived"


async def test_sku_profile_container_rules_and_unique_product(db):
    tenant, bottle, cap = await factory(db)

    with pytest.raises(ValidationError):
        await create_sku_profile(
            db, tenant.id,
            SkuProfileCreate(
                product_id=bottle.id, container_model="returnable", is_returnable=False
            ),
        )

    profile = await create_sku_profile(
        db, tenant.id, SkuProfileCreate(product_id=bottle.id, nominal_volume_ml=Decimal(500))
    )
    assert profile.container_model == "non_returnable"

    with pytest.raises(ConflictError):
        await create_sku_profile(db, tenant.id, SkuProfileCreate(product_id=bottle.id))

    with pytest.raises(ValidationError):
        await update_sku_profile(
            db, tenant.id, profile.id,
            SkuProfileUpdate(container_model="company_owned", is_returnable=False),
        )

    other_bom = await create_bom(
        db, tenant.id,
        BomCreate(
            name="Cap recipe", product_id=cap.id,
            items=[BomItemCreate(component_product_name="Resin", quantity_required=1)],
        ),
    )
    with pytest.raises(ValidationError):
        await update_sku_profile(
            db, tenant.id, profile.id, SkuProfileUpdate(default_bom_id=other_bom.id)
        )



async def test_any_resource_uses_its_own_units_and_balance(db):
    """Electricity is metered in kWh; a litre meter on it is refused; its usage is summed apart from water."""
    tenant, _bottle, _cap = await factory(db)
    grid = await create_supply_source(
        db, tenant.id, SupplySourceCreate(name="Grid power", resource="electricity", source_type="utility", status="active", is_verified=True),
        actor_id=None,
    )
    with pytest.raises(ValidationError, match="can't measure electricity"):
        await create_meter(db, tenant.id, MeterCreate(source_id=grid.id, meter_ref="E-1", unit="L"))
    meter = await create_meter(db, tenant.id, MeterCreate(source_id=grid.id, meter_ref="E-1", unit="kWh", calibration_date=date(2026, 1, 1)))
    assert meter.unit == "kWh"
    await create_balance_entry(
        db, tenant.id, UsageEntryCreate(period_date=date(2026, 3, 1), category="production", resource="electricity", quantity_base=Decimal(120)),
        actor_id=None,
    )
    power = await usage_summary(db, tenant.id, date(2026, 3, 1), date(2026, 3, 1), None, "electricity")
    water = await usage_summary(db, tenant.id, date(2026, 3, 1), date(2026, 3, 1), None, "water")
    assert (power.unit, power.allocated_base, water.allocated_base) == ("kWh", Decimal(120), Decimal(0))
