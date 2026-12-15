"""Manufacturing phase 1: a work order uses its own branch's warehouse (whoever presses the button), is refused rather than leaving a
warehouse negative, quality release lands in the batch's branch, and BOM quantities can be fractions. Real database, rolled back."""
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select, update

from app.core import stock_context
from app.core.exceptions import ValidationError
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.warehouse import StockMovement, Warehouse
from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem
from app.modules.manufacturing.schemas import ProductionOrderCreate
from app.modules.manufacturing.schemas.production_order import ProductionCompletion
from app.modules.manufacturing.service import batches
from app.modules.manufacturing.service import production_order as wo
from tests.test_water_manufacturing_uat import pass_checks, world

pytestmark = pytest.mark.db


async def two_warehouses(db, w, *, plant: int, depot: int):
    """A warehouse for each branch; the packaging (jerricans and caps) split between them."""
    plant_wh = Warehouse(tenant_id=w.t.id, code=f"P{uuid.uuid4().hex[:4]}", name="Plant warehouse", branch_id=w.main.id, is_default=True)
    depot_wh = Warehouse(tenant_id=w.t.id, code=f"D{uuid.uuid4().hex[:4]}", name="Depot warehouse", branch_id=w.other.id)
    db.add_all([plant_wh, depot_wh])
    await db.flush()
    for product in (w.jerrican, w.cap):
        for wh, qty in ((plant_wh, plant), (depot_wh, depot)):
            if qty:
                db.add(StockMovement(tenant_id=w.t.id, warehouse_id=wh.id, product_id=product.id, quantity=Decimal(qty), movement_type="opening"))
        # The books' total, set without the ledger hook (it would book the change again as a receipt in the default warehouse).
        await db.execute(update(Product).where(Product.id == product.id).values(stock=Decimal(plant + depot)))
    await db.flush()
    return plant_wh, depot_wh


async def held_in(db, w, warehouse_id, product_id) -> Decimal:
    return Decimal(str((await db.execute(select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
        StockMovement.tenant_id == w.t.id, StockMovement.warehouse_id == warehouse_id, StockMovement.product_id == product_id))).scalar_one()))


async def planned(db, w, units: int):
    order = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=units, shift="A"), w.main.id,
                                             actor_id=w.planner.id)
    await wo.submit_production_order(db, w.t.id, order.id, w.planner.id)
    return order


async def test_approval_needs_the_materials_in_the_orders_own_branch_not_just_somewhere(db):
    w = await world(db, empties=0, caps=0)
    await two_warehouses(db, w, plant=0, depot=300)  # 300 in the business, none at the plant
    order = await planned(db, w, 100)
    with pytest.raises(ValidationError, match="in this branch"):
        await wo.approve_production_order(db, w.t.id, order.id, w.supervisor)


async def test_completion_takes_materials_from_the_orders_branch_whoever_completes_it(db):
    w = await world(db, empties=0, caps=0)
    plant_wh, depot_wh = await two_warehouses(db, w, plant=150, depot=300)
    order = await planned(db, w, 100)
    await wo.approve_production_order(db, w.t.id, order.id, w.supervisor)
    token = stock_context.current_branch_id.set(w.other.id)  # completed by someone working in the depot
    try:
        await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=100), w.planner)
    finally:
        stock_context.current_branch_id.reset(token)
    assert await held_in(db, w, plant_wh.id, w.jerrican.id) == 50  # 150 - 100 at the plant
    assert await held_in(db, w, depot_wh.id, w.jerrican.id) == 300  # the depot's stock is untouched


async def test_a_warehouse_never_goes_negative_completion_is_refused_instead(db):
    w = await world(db, empties=0, caps=0)
    plant_wh, _ = await two_warehouses(db, w, plant=150, depot=300)
    order = await planned(db, w, 100)
    await wo.approve_production_order(db, w.t.id, order.id, w.supervisor)
    # Stock leaves the plant after approval (e.g. moved out): the plant now has 40 of the 100 jerricans the order needs.
    db.add(StockMovement(tenant_id=w.t.id, warehouse_id=plant_wh.id, product_id=w.jerrican.id, quantity=Decimal(-110), movement_type="adjustment"))
    await db.flush()
    with pytest.raises(ValidationError, match="in this branch"):
        await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=100), w.planner)
    negative = (await db.execute(select(func.count()).select_from(StockMovement).where(
        StockMovement.tenant_id == w.t.id, StockMovement.note.like("%more than the ledger held%")))).scalar_one()
    assert negative == 0


async def test_quality_release_puts_the_batch_in_its_own_branch_warehouse(db):
    w = await world(db, empties=0, caps=0)
    plant_wh, depot_wh = await two_warehouses(db, w, plant=150, depot=0)
    order = await planned(db, w, 100)
    await wo.approve_production_order(db, w.t.id, order.id, w.supervisor)
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=100), w.planner)
    from app.modules.inventory.models.batch import InventoryBatch
    batch = (await db.execute(select(InventoryBatch).where(InventoryBatch.production_order_id == order.id))).unique().scalar_one()
    await pass_checks(db, w, batch)
    token = stock_context.current_branch_id.set(w.other.id)  # released by someone working in the depot
    try:
        await batches.release(db, w.t.id, batch.id, w.qc)
    finally:
        stock_context.current_branch_id.reset(token)
    await db.flush()
    assert await held_in(db, w, plant_wh.id, w.water.id) == 100
    assert await held_in(db, w, depot_wh.id, w.water.id) == 0


async def test_a_bom_can_ask_for_a_fraction_of_a_material_per_unit(db):
    w = await world(db)
    sugar = Product(tenant_id=w.t.id, name="QA Sugar (kg)", sku=f"SUG{uuid.uuid4().hex[:4]}", price=0, cost=1000, stock=Decimal(10), item_type="raw_material")
    db.add(sugar)
    await db.flush()
    bom = BillOfMaterial(tenant_id=w.t.id, name="Syrup", version=2, status="Approved", product_id=w.water.id, product_name=w.water.name)
    db.add(bom)
    await db.flush()
    db.add(BillOfMaterialItem(bom_id=bom.id, component_product_id=sugar.id, component_product_name=sugar.name, quantity_required=Decimal("0.25")))
    await db.flush()
    order = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=10, bom_id=bom.id), w.main.id,
                                             actor_id=w.planner.id)
    assert [Decimal(str(i.quantity_required)) for i in order.items] == [Decimal("2.5")]  # 0.25 kg × 10, not rounded to 0 or 2
    await wo.submit_production_order(db, w.t.id, order.id, w.planner.id)
    await wo.approve_production_order(db, w.t.id, order.id, w.supervisor)
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=10), w.planner)
    left = (await db.execute(select(Product.stock).where(Product.id == sugar.id).execution_options(populate_existing=True))).scalar_one()
    assert Decimal(str(left)) == Decimal("7.5")
