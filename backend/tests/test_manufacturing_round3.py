"""Manufacturing, third round: order priority/owner/warehouse and pause-resume, recipe versions and (de)activation, inspection stages,
production planning (demand, check, approval, generated work orders), WIP and quality summaries, the added reports and CSV export.
Real database, rolled back."""
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import ConflictError, ValidationError
from app.core.period import DatePeriod
from app.core.security import create_access_token
from app.main import app
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.production_order import ProductionOrder
from app.modules.manufacturing.schemas import ProductionOrderCreate
from app.modules.manufacturing.schemas.production_order import IssueLine, MaterialIssue, ProductionCompletion
from app.modules.manufacturing.service import batches, execution, production_plans, reports
from app.modules.manufacturing.service import bom as bom_service
from app.modules.manufacturing.service import production_order as wo
from app.modules.manufacturing.service import settings as mfg_settings
from tests.test_manufacturing_execution import running
from tests.test_manufacturing_phase1 import two_warehouses
from tests.test_water_manufacturing_uat import world

pytestmark = pytest.mark.db


async def test_orders_carry_priority_owner_and_a_warehouse_of_their_own_branch(db):
    w = await world(db, empties=0, caps=0)
    plant_wh, depot_wh = await two_warehouses(db, w, plant=200, depot=0)
    with pytest.raises(ValidationError, match="another branch"):
        await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=10, production_warehouse_id=depot_wh.id),
                                         w.main.id, actor_id=w.planner.id)
    order = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=10, priority="urgent",
                                                                               responsible_id=w.supervisor.id, production_warehouse_id=plant_wh.id),
                                             w.main.id, actor_id=w.planner.id)
    assert (order.priority, order.responsible_id, order.production_warehouse_id) == ("urgent", w.supervisor.id, plant_wh.id)


async def test_a_paused_order_records_nothing_until_resumed_and_the_pause_is_downtime(db):
    w = await world(db)
    order = await running(db, w, 10)
    with pytest.raises(ValidationError):
        await wo.pause_production_order(db, w.t.id, order.id, w.planner.id, "")
    await wo.pause_production_order(db, w.t.id, order.id, w.planner.id, "Filler broke down")
    with pytest.raises(ConflictError, match="paused"):
        await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=10), w.planner)
    resumed = await wo.resume_production_order(db, w.t.id, order.id, w.planner.id)
    assert resumed.paused_at is None and resumed.downtime_minutes is not None
    done = await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=10), w.planner)
    assert done.status == "completed"


async def test_a_new_recipe_version_is_a_draft_copy_and_the_used_one_is_untouched(db):
    w = await world(db)
    v2 = await bom_service.copy_bom(db, w.t.id, w.bom.id, actor_id=w.planner.id)
    assert (v2.status, v2.version, len(v2.items)) == ("Draft", 2, 2)
    original = await bom_service.get_bom(db, w.t.id, w.bom.id)
    assert original.status == "Approved"
    await bom_service.archive_bom(db, w.t.id, w.bom.id, False, w.supervisor.id)
    assert (await bom_service.get_bom(db, w.t.id, w.bom.id)).status == "Archived"
    await bom_service.archive_bom(db, w.t.id, w.bom.id, True, w.supervisor.id)
    assert (await bom_service.get_bom(db, w.t.id, w.bom.id)).status == "Approved"


async def test_inspections_record_their_stage(db):
    w = await world(db)
    order = await running(db, w, 10)
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=10), w.planner)
    from sqlalchemy import select

    from app.modules.inventory.models.batch import InventoryBatch
    batch = (await db.execute(select(InventoryBatch).where(InventoryBatch.production_order_id == order.id))).unique().scalar_one()
    check = await batches.record_check(db, w.t.id, batch.id, {"name": "Cap torque", "stage": "in_process", "result": "pass"}, w.qc.id)
    assert check.stage == "in_process"
    summary = await reports.quality_summary(db, w.t.id, None, DatePeriod())
    assert summary["checks_passed"] >= 1 and summary["by_stage"]["in_process"]["pass"] == 1


async def test_planning_from_reorder_level_to_draft_work_orders(db):
    w = await world(db, empties=20, caps=500)
    await db.execute(update(Product).where(Product.id == w.water.id).values(min_stock=50))
    need = await production_plans.demand(db, w.t.id)
    line = next(r for r in need if r["product_id"] == w.water.id)
    assert (line["source"], line["suggested"]) == ("reorder", 50)
    plan = await production_plans.create_plan(db, w.t.id, name="Week 51", notes=None, branch_id=w.main.id, actor_id=w.planner.id,
                                              lines=[{"product_id": w.water.id, "quantity": 50, "start_date": "2027-01-04"}])
    check = await production_plans.check_plan(db, w.t.id, plan.id)
    jerrican = next(m for m in check["materials"] if m["product_id"] == w.jerrican.id)
    assert jerrican["short"] == Decimal(30)  # 50 needed, 20 in stock
    with pytest.raises(ConflictError):
        await production_plans.generate_orders(db, w.t.id, plan.id, w.planner)  # not approved yet
    await production_plans.approve_plan(db, w.t.id, plan.id, w.supervisor)
    made = await production_plans.generate_orders(db, w.t.id, plan.id, w.planner)
    order = await db.get(ProductionOrder, made[0])
    assert (order.status, order.quantity, order.plan_id, str(order.scheduled_date)) == ("draft", 50, plan.id, "2027-01-04")


async def test_wip_and_the_added_reports(db, monkeypatch):
    w = await world(db, empties=500, caps=500)
    await mfg_settings.update_settings(db, w.t.id, {"material_issuance": True}, w.owner.id)
    order = await running(db, w, 100)
    await execution.issue_materials(db, w.t.id, order.id, MaterialIssue(lines=[IssueLine(item_id=order.items[0].id, quantity=Decimal(40))]), w.planner)
    data = await reports.wip(db, w.t.id, None)
    assert data["active_orders"] == 1 and data["wip_value"] > 0
    rows, total, _ = await reports.report(db, w.t.id, "issuance", None, DatePeriod())
    assert total == 1 and rows[0]["kind"] == "issue"

    monkeypatch.setattr(settings, "ENFORCE_PLAN_ENTITLEMENTS", False)

    async def session():
        yield db
    app.dependency_overrides[get_db] = session
    try:
        token = create_access_token(str(w.owner.id), {"tenant_id": str(w.t.id)})
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t",
                               headers={"Authorization": f"Bearer {token}", "X-Branch-Id": str(w.main.id)}) as c:
            csv = await c.get("/api/v1/tenants/manufacturing/reports/issuance?format=csv")
            assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv") and "Order number" in csv.text.splitlines()[0]
            board = (await c.get("/api/v1/tenants/manufacturing/dashboard")).json()["data"]
            assert "alerts" in board and "trends" in board and board["pending_inspections"] == 0
    finally:
        app.dependency_overrides.clear()


async def test_the_overview_brings_kpis_tables_and_activity_in_one_call(db):
    from datetime import UTC, datetime, timedelta
    w = await world(db, empties=500, caps=500)
    order = await running(db, w, 100)
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=90, rejected_qty=10), w.planner)
    await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=600), w.main.id, actor_id=w.planner.id)
    today = datetime.now(UTC).date()
    data = await reports.overview(db, w.t.id, None, DatePeriod(from_date=today - timedelta(days=6), to_date=today))
    assert (data["total_orders"], data["completed_orders"], data["yield_pct"]) == (2, 1, 90.0)
    assert data["previous"] is None  # nothing in the week before: no misleading comparison
    assert {r["order_number"] for r in data["orders_table"]} == {order.order_number, "WO-0002"}
    jerrican = next(r for r in data["materials_table"] if r["product_id"] == w.jerrican.id)
    assert jerrican["required"] == Decimal(600) and jerrican["shortage"] == Decimal(200)  # 400 left after the first order used 100
    assert data["quality_table"][0]["inspected"] == Decimal(90)
    assert data["planned_vs_actual"][-1]["actual"] == 100 and any(a["kind"] == "shortage" for a in data["alerts"])
    assert any("completed" in a["summary"] for a in data["activity"])


async def test_order_preview_estimate_activity_and_batches(db):
    w = await world(db, empties=50, caps=500)
    got = await execution.preview(db, w.t.id, product_id=w.water.id, quantity=100, bom_id=None, branch_id=w.main.id)
    jer = next(m for m in got["materials"] if m["product_id"] == w.jerrican.id)
    assert (jer["required"], jer["shortage"], got["short_materials"]) == (Decimal(100), Decimal(50), 1)
    assert got["estimate"]["materials"] == Decimal("45000.00")  # 100 × 400 + 100 × 50
    order = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=10), w.main.id, actor_id=w.planner.id)
    assert order.estimated_cost == Decimal("4500.00")
    await wo.submit_production_order(db, w.t.id, order.id, w.planner.id)
    await wo.approve_production_order(db, w.t.id, order.id, w.supervisor)
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=10), w.planner)
    history = await execution.activity(db, w.t.id, order.id)
    assert {"work_order.submit", "work_order.approve", "work_order.complete"} <= {h["action"] for h in history}
    made = await execution.order_batches(db, w.t.id, order.id)
    assert len(made) == 1 and made[0]["on_hold"] == Decimal(10)
