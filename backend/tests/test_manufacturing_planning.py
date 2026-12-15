"""Manufacturing phases 7, 10, 11 and 12, and the API guards: the dashboard and reports (including orders completed the original way),
material planning with purchase orders and requisitions, scheduling conflicts, production stages in order, and switches/permissions
enforced by the server for direct API calls. Real database, rolled back."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import ConflictError, ForbiddenError
from app.core.period import DatePeriod
from app.core.security import create_access_token
from app.main import app
from app.modules.manufacturing.models.execution import BomOperation
from app.modules.manufacturing.schemas import ProductionOrderCreate
from app.modules.manufacturing.schemas.production_order import ProductionCompletion
from app.modules.manufacturing.service import planning, reports, scheduling, stages
from app.modules.manufacturing.service import production_order as wo
from app.modules.manufacturing.service import settings as mfg_settings
from app.modules.procurement.models.requisition import PurchaseRequisition
from tests.test_manufacturing_execution import running
from tests.test_water_manufacturing_uat import world

pytestmark = pytest.mark.db
API = "/api/v1/tenants"


async def test_the_dashboard_and_reports_count_orders_completed_the_original_way(db):
    w = await world(db, empties=500, caps=500)
    order = await running(db, w)
    await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(good_qty=96, rejected_qty=4), w.planner)
    late = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=10,
                                                                             scheduled_date=datetime.now(UTC).date() - timedelta(days=2)),
                                            w.main.id, actor_id=w.planner.id)
    board = await reports.dashboard(db, w.t.id, None, DatePeriod())
    assert (board["completed_orders"], board["good_units"], board["rejected_units"], board["delayed_orders"]) == (1, 96, 4, 1)
    assert board["yield_pct"] == 96.0 and board["material_cost"] == Decimal("45000.00")
    rows, total, _ = await reports.report(db, w.t.id, "consumption", None, DatePeriod())
    assert total == 2 and {r["material"]: r["consumed"] for r in rows} == {"QA Empty jerrican": Decimal(100), "QA Cap": Decimal(100)}
    perf, _, perf_totals = await reports.report(db, w.t.id, "performance", None, DatePeriod())
    assert {r["order_number"] for r in perf} == {order.order_number, late.order_number} and perf_totals["good"] == 96
    losses, _, _ = await reports.report(db, w.t.id, "losses", None, DatePeriod())
    assert losses[0]["rejected_value"] == Decimal("1800.00")  # 4 × 450


async def test_material_planning_finds_the_shortage_counts_purchase_orders_and_raises_requisitions(db):
    w = await world(db, empties=500, caps=700)
    await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=600), w.main.id, actor_id=w.planner.id)
    with pytest.raises(ForbiddenError):
        await planning.requirements(db, w.t.id)
    await mfg_settings.update_settings(db, w.t.id, {"mrp": True}, w.owner.id)
    from app.modules.procurement.models.purchase_item import PurchaseItem
    from app.modules.procurement.models.purchase_order import PurchaseOrder
    po = PurchaseOrder(tenant_id=w.t.id, reference=f"PO-{uuid.uuid4().hex[:5]}", status="Draft", expected_date=datetime.now(UTC).date() + timedelta(days=3),
                       subtotal=0, total=0)
    db.add(po)
    await db.flush()
    db.add(PurchaseItem(purchase_order_id=po.id, product_id=w.jerrican.id, product_name=w.jerrican.name, unit_cost=400, quantity=40, line_total=16000))
    await db.flush()
    plan = await planning.requirements(db, w.t.id)
    jerrican = next(r for r in plan["materials"] if r["product_id"] == w.jerrican.id)
    cap = next(r for r in plan["materials"] if r["product_id"] == w.cap.id)
    assert (jerrican["demand"], jerrican["on_hand"], jerrican["on_order"], jerrican["shortage"]) == (Decimal(600), Decimal(500), Decimal(40), Decimal(60))
    assert jerrican["status"] == "short" and cap["status"] == "ok"
    made = await planning.raise_requisitions(db, w.t.id, [{"product_id": w.jerrican.id, "quantity": 60}], w.planner)
    req = (await db.execute(select(PurchaseRequisition).where(PurchaseRequisition.id == made[0]["id"]))).scalar_one()
    assert (req.status, float(req.quantity)) == ("Pending", 60.0) and "MRP" in req.notes  # waits for the purchase approver


async def test_scheduling_refuses_overlaps_beyond_capacity_and_downtime(db):
    w = await world(db, empties=500, caps=500)
    await mfg_settings.update_settings(db, w.t.id, {"scheduling": True}, w.owner.id)
    line = await scheduling.save_centre(db, w.t.id, {"code": "L1", "name": "Filling line", "branch_id": w.main.id,
                                                     "capacity_per_hour": Decimal(50), "working_days": "1,2,3,4,5,6,7"}, None, w.owner.id)
    first = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=100), w.main.id, actor_id=w.planner.id)
    second = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=50), w.main.id, actor_id=w.planner.id)
    monday_8 = datetime(2027, 1, 4, 8, 0, tzinfo=UTC)
    planned = await scheduling.schedule_order(db, w.t.id, first.id, work_centre_id=line.id, start=monday_8, end=None, crew_size=3, actor_id=w.planner.id)
    assert planned.planned_end_at == monday_8 + timedelta(hours=2)  # 100 units at 50 an hour
    with pytest.raises(ConflictError, match="already runs"):
        await scheduling.schedule_order(db, w.t.id, second.id, work_centre_id=line.id, start=monday_8 + timedelta(hours=1), end=None, crew_size=None,
                                        actor_id=w.planner.id)
    await scheduling.add_downtime(db, w.t.id, line.id, monday_8 + timedelta(hours=3), monday_8 + timedelta(hours=5), "maintenance", "Filter change",
                                  w.owner.id)
    with pytest.raises(ConflictError, match="Maintenance"):
        await scheduling.schedule_order(db, w.t.id, second.id, work_centre_id=line.id, start=monday_8 + timedelta(hours=2, minutes=30), end=None,
                                        crew_size=None, actor_id=w.planner.id)
    ok = await scheduling.schedule_order(db, w.t.id, second.id, work_centre_id=line.id, start=monday_8 + timedelta(hours=5), end=None, crew_size=None,
                                         actor_id=w.planner.id)
    assert ok.scheduled_date == monday_8.date()
    board = await scheduling.calendar(db, w.t.id, monday_8 - timedelta(hours=1), monday_8 + timedelta(days=1))
    assert sorted(o["order_number"] for o in board["centres"][0]["orders"]) == sorted([first.order_number, second.order_number])


async def test_stages_come_from_the_recipe_and_are_done_in_order(db):
    w = await world(db, empties=500, caps=500)
    await mfg_settings.update_settings(db, w.t.id, {"routing": True}, w.owner.id)
    db.add_all([BomOperation(bom_id=w.bom.id, sequence=1, name="Wash", minutes_per_unit=Decimal("0.5")),
                BomOperation(bom_id=w.bom.id, sequence=2, name="Fill and cap", minutes_per_unit=Decimal("0.2"), setup_minutes=Decimal(15))])
    await db.flush()
    order = await running(db, w)
    rows = await stages.stages_of(db, w.t.id, order.id)
    assert [(s.name, s.planned_minutes) for s in rows] == [("Wash", Decimal("50.00")), ("Fill and cap", Decimal("35.00"))]
    with pytest.raises(ConflictError, match="Finish Wash first"):
        await stages.start_stage(db, w.t.id, rows[1].id, w.planner.id)
    await stages.start_stage(db, w.t.id, rows[0].id, w.planner.id)
    done = await stages.finish_stage(db, w.t.id, rows[0].id, 100, 0, None, w.planner.id)
    assert done.status == "done"
    await stages.start_stage(db, w.t.id, rows[1].id, w.planner.id)


async def test_the_api_enforces_switches_and_permissions_for_direct_calls(db, monkeypatch):
    monkeypatch.setattr(settings, "ENFORCE_PLAN_ENTITLEMENTS", False)
    w = await world(db, empties=500, caps=500)
    order = await running(db, w)

    async def session():
        yield db

    app.dependency_overrides[get_db] = session

    def client(user):
        token = create_access_token(str(user.id), {"tenant_id": str(w.t.id)})
        return AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t",
                           headers={"Authorization": f"Bearer {token}", "X-Branch-Id": str(w.main.id)})
    try:
        async with client(w.planner) as c:
            seen = (await c.get(f"{API}/manufacturing/settings")).json()["data"]
            assert seen["can_change"] is False and not any(seen["settings"][k] for k in mfg_settings.SWITCHES)
            assert (await c.put(f"{API}/manufacturing/settings", json={"partial_production": True})).status_code == 403
            issue = await c.post(f"{API}/manufacturing/orders/{order.id}/issues", json={"lines": [{"item_id": str(order.items[0].id), "quantity": 1}]})
            assert issue.status_code == 403 and "switched on" in issue.text  # the switch, not only the screen
            assert (await c.get(f"{API}/manufacturing/mrp")).status_code == 403  # the planner has no mrp permission
            assert (await c.get(f"{API}/manufacturing/dashboard")).status_code == 200
        async with client(w.owner) as c:
            assert (await c.put(f"{API}/manufacturing/settings", json={"partial_production": True})).status_code == 200
        async with client(w.planner) as c:
            run = await c.post(f"{API}/manufacturing/orders/{order.id}/outputs", json={"good_qty": 30})
            assert run.status_code == 200, run.text
            assert run.json()["data"]["status"] == "in_progress" and run.json()["data"]["produced_good_qty"] == 30
            runs = (await c.get(f"{API}/manufacturing/orders/{order.id}/runs")).json()["data"]
            assert runs["remaining"] == 70 and len(runs["runs"]) == 1
    finally:
        app.dependency_overrides.clear()
