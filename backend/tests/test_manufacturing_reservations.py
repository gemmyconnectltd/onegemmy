"""Manufacturing phase 2: reservations. Off by default (old behaviour); with "Hold reserved materials" on, no stock-out or transfer can
take what approved work orders hold, while the work order itself still consumes it. Release and expiry free it. Real database, rolled back."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ValidationError
from app.core.stock_context import set_reason
from app.modules.inventory.models.product import Product
from app.modules.inventory.service.stock_ledger import move_between
from app.modules.manufacturing.models.quality import MaterialReservation
from app.modules.manufacturing.schemas.production_order import ProductionCompletion
from app.modules.manufacturing.service import production_order as wo
from app.modules.manufacturing.service import reservations
from app.modules.manufacturing.service import settings as mfg_settings
from tests.test_manufacturing_phase1 import planned, two_warehouses
from tests.test_water_manufacturing_uat import world

pytestmark = pytest.mark.db


async def approved_order(db, w, units=100):
    order = await planned(db, w, units)
    await wo.approve_production_order(db, w.t.id, order.id, w.supervisor)
    return order


async def take(db, product, quantity):
    """Any stock-out (an adjustment here; a sale or a count goes through the same flush)."""
    fresh = (await db.execute(select(Product).where(Product.id == product.id).execution_options(populate_existing=True))).unique().scalar_one()
    set_reason("adjustment", note="test")
    fresh.stock = Decimal(str(fresh.stock)) - quantity
    await db.flush()


async def test_settings_start_off_and_only_an_owner_can_change_them(db):
    w = await world(db)
    saved = await mfg_settings.get_settings(db, w.t.id)
    assert not any(saved[k] for k in mfg_settings.SWITCHES)  # an existing business keeps exactly its flow
    await mfg_settings.update_settings(db, w.t.id, {"reservations_binding": True}, w.owner.id)
    assert await mfg_settings.is_on(db, w.t.id, "reservations_binding")


async def test_without_the_switch_reserved_material_can_still_be_used_as_before(db):
    w = await world(db, empties=150, caps=150)
    await approved_order(db, w, 100)  # holds 100 jerricans
    await take(db, w.jerrican, Decimal(120))  # leaves 30 < 100 held: allowed, as before
    assert (await db.execute(select(Product.stock).where(Product.id == w.jerrican.id))).scalar_one() == 30


async def test_with_the_switch_no_stock_out_can_take_what_a_work_order_holds(db):
    w = await world(db, empties=150, caps=150)
    await mfg_settings.update_settings(db, w.t.id, {"reservations_binding": True}, w.owner.id)
    await approved_order(db, w, 100)
    await take(db, w.jerrican, Decimal(50))  # the 50 free ones: fine
    with pytest.raises(ValidationError, match="reserved for work orders"):
        await take(db, w.jerrican, Decimal(1))


async def test_the_work_order_still_consumes_its_own_reservation(db):
    w = await world(db, empties=100, caps=100)
    await mfg_settings.update_settings(db, w.t.id, {"reservations_binding": True}, w.owner.id)
    order = await approved_order(db, w, 100)
    done = await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=100), w.planner)
    assert done.status == "completed"
    left = (await db.execute(select(MaterialReservation).where(MaterialReservation.production_order_id == order.id))).scalars().all()
    assert {r.status for r in left} == {"consumed"}


async def test_a_transfer_cannot_move_reserved_material_out_of_the_orders_warehouse(db):
    w = await world(db, empties=0, caps=0)
    plant_wh, depot_wh = await two_warehouses(db, w, plant=120, depot=0)
    await mfg_settings.update_settings(db, w.t.id, {"reservations_binding": True}, w.owner.id)
    await approved_order(db, w, 100)
    items = [(w.jerrican.id, None, w.jerrican.name, Decimal(30))]
    with pytest.raises(ValidationError, match="reserved for work orders in this warehouse"):
        await move_between(db, w.t.id, items, source=plant_wh.id, destination=depot_wh.id, reference_type="transfer",
                           reference_id=w.t.id, reference_number="T-1", user_id=w.owner.id)
    await move_between(db, w.t.id, [(w.jerrican.id, None, w.jerrican.name, Decimal(20))], source=plant_wh.id, destination=depot_wh.id,
                       reference_type="transfer", reference_id=w.t.id, reference_number="T-2", user_id=w.owner.id)  # the 20 free ones


async def test_releasing_or_expiry_frees_the_materials(db):
    w = await world(db, empties=150, caps=150)
    await mfg_settings.update_settings(db, w.t.id, {"reservations_binding": True}, w.owner.id)
    order = await approved_order(db, w, 100)
    with pytest.raises(ValidationError):
        await reservations.release_order(db, w.t.id, order.id, w.supervisor, "")
    await reservations.release_order(db, w.t.id, order.id, w.supervisor, "Line down for a week")
    await take(db, w.jerrican, Decimal(120))  # nothing held any more

    second = await approved_order(db, w, 20)  # holds 20 of the 30 left
    await reservations.set_expiry(db, w.t.id, second.id, datetime.now(UTC) + timedelta(hours=1), w.supervisor)
    rows = (await db.execute(select(MaterialReservation).where(MaterialReservation.production_order_id == second.id,
                                                               MaterialReservation.status == "active"))).scalars().all()
    for r in rows:
        r.expires_at = datetime.now(UTC) - timedelta(minutes=1)  # it has lapsed
    await db.flush()
    await take(db, w.jerrican, Decimal(25))  # no longer protected
    info = await reservations.summary(db, w.t.id)
    assert info["items"] == [] and info["binding"] is True
