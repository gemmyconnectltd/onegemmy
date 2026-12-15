"""Manufacturing phases 4, 5, 6, 8 and 9: actual consumption, partial production in several batches, labour/machine/overhead costing,
material issuance with returns (work in progress) and rework orders. Each is refused until switched on; with them on, stock, batches and
journals stay consistent (WIP back to zero when an order is done). Real database, rolled back."""
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.exceptions import ForbiddenError, ValidationError
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.execution import CostRate, MaterialMove, ProductionOutput
from app.modules.manufacturing.schemas import ProductionItemCreate
from app.modules.manufacturing.schemas.production_order import (
    CostInput,
    DamagedMaterial,
    IssueLine,
    MaterialIssue,
    MaterialReturn,
    MaterialUse,
    OutputRun,
    ProductionCompletion,
    ReturnLine,
)
from app.modules.manufacturing.service import batches, execution, rework
from app.modules.manufacturing.service import production_order as wo
from app.modules.manufacturing.service import settings as mfg_settings
from app.modules.manufacturing.service.costing_rates import ensure_accounts
from tests.test_manufacturing_phase1 import planned
from tests.test_water_manufacturing_uat import balance, world

pytestmark = pytest.mark.db


async def switch(db, w, **flags):
    await mfg_settings.update_settings(db, w.t.id, flags, w.owner.id)


async def running(db, w, units=100):
    order = await planned(db, w, units)
    await wo.approve_production_order(db, w.t.id, order.id, w.supervisor)
    await wo.start_production_order(db, w.t.id, order.id, w.planner.id)
    return order


async def stock(db, product) -> Decimal:
    return Decimal(str((await db.execute(select(Product.stock).where(Product.id == product.id).execution_options(populate_existing=True))).scalar_one()))


def line(order, product):
    return next(i for i in order.items if i.product_id == product.id)


async def test_new_inputs_are_refused_until_their_workflow_is_switched_on(db):
    w = await world(db)
    order = await running(db, w)
    with pytest.raises(ForbiddenError, match="switched on"):
        await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(
            good_qty=100, materials=[MaterialUse(item_id=line(order, w.jerrican).id, used=Decimal(90))]), w.planner)
    with pytest.raises(ForbiddenError):
        await execution.issue_materials(db, w.t.id, order.id, MaterialIssue(lines=[IssueLine(item_id=line(order, w.cap).id, quantity=Decimal(1))]), w.planner)


async def test_actual_consumption_takes_what_was_really_used(db):
    w = await world(db, empties=500, caps=500)
    await switch(db, w, actual_consumption=True)
    order = await running(db, w)
    jer, cap = line(order, w.jerrican), line(order, w.cap)
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=97, rejected_qty=3, variance_reason="Two jerricans cracked", materials=[
        MaterialUse(item_id=jer.id, used=Decimal(100), wastage=Decimal(3), damaged=Decimal(2)),
        MaterialUse(item_id=cap.id, used=Decimal(98))]), w.planner)
    assert await stock(db, w.jerrican) == 395 and await stock(db, w.cap) == 402  # 105 and 98 taken, not the plan's 100 each
    kinds = dict((await db.execute(select(MaterialMove.kind, func.sum(MaterialMove.quantity)).where(
        MaterialMove.production_order_id == order.id).group_by(MaterialMove.kind))).all())
    assert {k: Decimal(str(v)) for k, v in kinds.items()} == {"consume": 198, "wastage": 3, "damage": 2}
    done = await wo.get_production_order(db, w.t.id, order.id)
    assert done.status == "completed" and done.good_qty == 97 and done.reconciliation["units"]["rejected"] == 3


async def test_partial_production_makes_a_batch_per_run_and_cancels_what_is_not_made(db):
    w = await world(db, empties=500, caps=500)
    await switch(db, w, partial_production=True)
    order = await running(db, w)
    await execution.record_run(db, w.t.id, order.id, OutputRun(good_qty=40), w.planner)
    mid = await wo.get_production_order(db, w.t.id, order.id)
    assert (mid.status, mid.produced_good_qty) == ("in_progress", 40) and await stock(db, w.jerrican) == 460
    with pytest.raises(ValidationError, match="not produced"):
        await execution.record_run(db, w.t.id, order.id, OutputRun(good_qty=50, finish=True), w.planner)
    await execution.record_run(db, w.t.id, order.id, OutputRun(good_qty=50, finish=True, cancel_reason="Ran out of time"), w.planner)
    done = await wo.get_production_order(db, w.t.id, order.id)
    assert (done.status, done.produced_good_qty, done.cancelled_qty) == ("completed", 90, 10)
    assert await stock(db, w.jerrican) == 410  # 90 used: materials for the 10 cancelled units stay in stock
    made = (await db.execute(select(func.count()).select_from(InventoryBatch).where(InventoryBatch.production_order_id == order.id))).scalar_one()
    assert made == 2


async def test_labour_machine_and_overhead_go_into_the_cost_of_the_output(db):
    w = await world(db, empties=500, caps=500)
    await switch(db, w, conversion_costing=True)
    await ensure_accounts(db, w.t.id)
    labour = CostRate(tenant_id=w.t.id, kind="labour", name="Line operator", basis="per_hour", rate=Decimal(2000))
    power = CostRate(tenant_id=w.t.id, kind="overhead", name="Electricity", basis="per_unit", rate=Decimal(10), auto_apply=True)
    db.add_all([labour, power])
    await db.flush()
    order = await running(db, w)
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(
        good_qty=100, labour=[CostInput(rate_id=labour.id, quantity=Decimal(3))]), w.planner)
    done = await wo.get_production_order(db, w.t.id, order.id)
    assert (done.material_cost, done.labour_cost, done.overhead_cost) == (Decimal("45000.00"), Decimal("6000.00"), Decimal("1000.00"))
    run = (await db.execute(select(ProductionOutput).where(ProductionOutput.production_order_id == order.id))).scalar_one()
    assert run.unit_cost == Decimal("520.0000")  # (45 000 + 6 000 + 1 000) / 100
    assert await balance(db, w.t.id, "5860") == Decimal("-6000.00") and await balance(db, w.t.id, "5862") == Decimal("-1000.00")
    assert await balance(db, w.t.id, "1220") == 0  # WIP fully passed on to the output
    assert await balance(db, w.t.id, "5100") == 0 and await balance(db, w.t.id, "5200") == 0  # rent and utilities never touched


async def test_issued_materials_are_work_in_progress_until_used_or_returned(db):
    w = await world(db, empties=500, caps=500)
    await switch(db, w, material_issuance=True)
    order = await running(db, w)
    jer, cap = line(order, w.jerrican), line(order, w.cap)
    with pytest.raises(ValidationError, match="more than"):
        await execution.issue_materials(db, w.t.id, order.id, MaterialIssue(lines=[IssueLine(item_id=jer.id, quantity=Decimal(110))]), w.planner)
    await execution.issue_materials(db, w.t.id, order.id, MaterialIssue(lines=[IssueLine(item_id=jer.id, quantity=Decimal(110)),
                                                                               IssueLine(item_id=cap.id, quantity=Decimal(100))],
                                                                        note="Spare jerricans in case of cracks"), w.planner)
    assert await stock(db, w.jerrican) == 390 and await balance(db, w.t.id, "1220") == Decimal("49000.00")  # 110×400 + 100×50
    with pytest.raises(ValidationError, match="not all used"):
        await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=100), w.planner)
    await execution.return_materials(db, w.t.id, order.id, MaterialReturn(lines=[ReturnLine(item_id=jer.id, quantity=Decimal(8)),
                                                                                  ReturnLine(item_id=jer.id, quantity=Decimal(2), condition="damaged")]),
                                     w.planner)
    assert await stock(db, w.jerrican) == 398  # the 8 good ones are back; the 2 damaged are a loss
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=100), w.planner)
    assert await stock(db, w.jerrican) == 398  # completion used what was issued, it didn't take stock again
    assert await balance(db, w.t.id, "1220") == 0 and await balance(db, w.t.id, "5850") == Decimal("800.00")


async def test_a_rework_order_reworks_the_batch_at_a_separate_cost_and_sends_it_back_to_inspection(db):
    w = await world(db, empties=500, caps=500)
    order = await running(db, w)
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=100), w.planner)
    batch = (await db.execute(select(InventoryBatch).where(InventoryBatch.production_order_id == order.id))).unique().scalar_one()
    await batches.rework(db, w.t.id, batch.id, w.qc, "Caps not sealed")
    with pytest.raises(ForbiddenError):
        await rework.create_rework_order(db, w.t.id, batch.id, reason="Reseal", items=[], actor=w.planner)
    await switch(db, w, rework_orders=True)
    fix = await rework.create_rework_order(db, w.t.id, batch.id, reason="Reseal every cap", actor=w.planner,
                                           items=[ProductionItemCreate(product_id=w.cap.id, quantity_required=Decimal(100))])
    assert (fix.kind, fix.quantity) == ("rework", 100)
    await wo.submit_production_order(db, w.t.id, fix.id, w.planner.id)
    await wo.approve_production_order(db, w.t.id, fix.id, w.supervisor)
    await wo.complete_production_order(db, w.t.id, fix.id, ProductionCompletion(good_qty=95, rejected_qty=5), w.planner)
    again = (await db.execute(select(InventoryBatch).where(InventoryBatch.id == batch.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert (again.status, Decimal(str(again.qty_on_hold))) == ("pending_inspection", Decimal(95))
    costs = await rework.rework_costs(db, w.t.id, batch.id)
    assert costs["rework_cost"] == Decimal("5000.00")  # 100 caps × 50, kept apart from what the batch cost to make
    assert await balance(db, w.t.id, "5870") == Decimal("5000.00") and await balance(db, w.t.id, "1220") == 0


async def test_with_no_switch_on_the_single_completion_is_unchanged(db):
    w = await world(db, empties=500, caps=500)
    order = await running(db, w)
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(
        good_qty=98, rejected_qty=2, damaged=[DamagedMaterial(item_id=line(order, w.cap).id, quantity=Decimal(1))]), w.planner)
    assert await stock(db, w.jerrican) == 400 and await stock(db, w.cap) == 399
    runs = (await db.execute(select(func.count()).select_from(ProductionOutput).where(ProductionOutput.production_order_id == order.id))).scalar_one()
    assert runs == 0  # the original flow: no run records
