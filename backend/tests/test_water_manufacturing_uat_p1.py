"""PESAA Water Manufacturing UAT, part 2: returns, containers, delivery, transfers, isolation, reversals, month close, meters and the
stock ledger (real database, rolled back)."""
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ForbiddenError, ValidationError
from app.modules.accounting.models import Transaction
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.warehouse import StockMovement
from app.modules.manufacturing.models.quality import BatchAllocation
from app.modules.manufacturing.service import batches
from app.modules.manufacturing.service.costing import inventory_reconciliation
from app.modules.sales.models.customer import Customer
from app.modules.sales.schemas import OrderCreate, OrderItemCreate, ReturnCreate, ReturnUpdate
from app.modules.sales.schemas.return_item import ReturnItemCreate
from app.modules.sales.service import containers
from app.modules.sales.service import delivery as deliveries
from app.modules.sales.service import order as order_service
from app.modules.sales.service import return_ as returns
from tests.test_request_lifecycle import fresh
from tests.test_water_manufacturing_uat import balance, pass_checks, produce, world

pytestmark = pytest.mark.db


async def released_stock(db, w, units=20):
    _, batch = await produce(db, w, units=units)
    await pass_checks(db, w, batch)
    await batches.release(db, w.t.id, batch.id, w.qc2)
    return batch


async def customer(db, w, name="QA-Hotel"):
    c = Customer(tenant_id=w.t.id, name=name, customer_type="business")
    db.add(c)
    await db.flush()
    return c


def sale(w, qty, who=None, **extra):
    return OrderCreate(status="Completed", amount_paid=1500 * qty, payment_method="cash", customer_id=who.id if who else None,
                       items=[OrderItemCreate(product_id=w.water.id, product_name=w.water.name, unit_price=1500, quantity=qty)], **extra)


# ── 8. Returnable containers ─────────────────────────────────────────────────

async def test_two_jerricans_out_one_empty_back_leaves_one_outstanding_after_inspection(db):
    w = await world(db)
    await released_stock(db, w)
    hotel = await customer(db, w)
    await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 2, hotel, empties_received=1, container_deposit=2000), active_branch_id=w.main.id)
    rows = await containers.customer_balances(db, w.t.id, hotel.id)
    assert [(r["supplied"], r["empties_pending"], r["empties_accepted"], r["outstanding"]) for r in rows] == [(2, 1, 0, 2)]  # the empty doesn't count yet
    # The deposit is a liability, not revenue.
    assert await balance(db, w.t.id, "2300") == -2000
    pending = next(e for e in (await db.execute(select(containers.ContainerLedgerEntry).where(
        containers.ContainerLedgerEntry.customer_id == hotel.id, containers.ContainerLedgerEntry.kind == "empty_returned"))).scalars())
    await containers.inspect_empty(db, w.t.id, pending.id, w.clerk.id, {"reusable": 1})
    assert await containers.outstanding(db, w.t.id, hotel.id) == 1
    pool = await containers.pool(db, w.t.id)
    assert (pool[0]["ready_for_filling"], pool[0]["issued"], pool[0]["returned"], pool[0]["outstanding"], pool[0]["deposits"]) == (1, 2, 1, 1, 2000)
    # A deposit refund is approved by someone else, then posts the reverse.
    refund = await containers.record_entry(db, w.t.id, w.clerk.id, kind="deposit_refunded", customer_id=hotel.id, asset_type="20L jerrican",
                                           amount=Decimal(1000), reason="One jerrican back")
    with pytest.raises(ForbiddenError):
        await containers.decide(db, w.t.id, refund.id, w.clerk, approve=True)
    await containers.decide(db, w.t.id, refund.id, w.owner, approve=True)
    assert await balance(db, w.t.id, "2300") == -1000


# ── 9. Returns go to quarantine, the creator can't approve ───────────────────

async def test_a_return_lands_in_quarantine_and_its_creator_cannot_approve_it(db):
    w = await world(db)
    batch = await released_stock(db, w, units=10)
    done = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 4), active_branch_id=w.main.id)
    line = ReturnItemCreate(order_item_id=done.items[0].id, product_id=w.water.id, product_name=w.water.name, quantity=2, refund_per_unit=1500)
    # Recording it as already approved is refused.
    with pytest.raises(ValidationError, match="Pending"):
        await returns.create_return(db, w.t.id, w.clerk.id, ReturnCreate(order_id=done.id, status="Approved", return_date=date.today(), items=[line]))
    ret = await returns.create_return(db, w.t.id, w.clerk.id, ReturnCreate(order_id=done.id, return_date=date.today(), items=[line]))
    clerk = await fresh(db, w.clerk)
    clerk.permissions_names.append("returns:approve") if isinstance(clerk.permissions_names, list) else None
    with pytest.raises(ForbiddenError):
        await returns.update_return(db, w.t.id, ret.id, w.clerk.id, ReturnUpdate(status="Approved"), actor=w.clerk)
    approved = await returns.update_return(db, w.t.id, ret.id, w.returns_mgr.id, ReturnUpdate(status="Approved"), actor=w.returns_mgr)
    assert approved.status == "Approved"
    # Not back on the shelf: still 6 available, 2 in a quarantine batch linked to the batch they were sold from.
    water = (await db.execute(select(Product).where(Product.id == w.water.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert water.stock == 6
    held = (await db.execute(select(InventoryBatch).where(InventoryBatch.parent_batch_id == batch.id))).unique().scalar_one()
    assert (held.status, Decimal(held.qty_on_hold), held.source) == ("quarantined", 2, "return")
    assert await balance(db, w.t.id, "1230") == 2 * Decimal(batch.unit_cost)
    # Inspection decides: return to stock (released) after a check.
    await batches.record_check(db, w.t.id, held.id, {"name": "Seal and label inspection", "result": "pass"}, w.qc.id)
    await batches.release(db, w.t.id, held.id, w.qc2)
    water = (await db.execute(select(Product).where(Product.id == w.water.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert water.stock == 8 and await balance(db, w.t.id, "1230") == 0


# ── 19. Delivery and proof of delivery ───────────────────────────────────────

async def test_a_delivery_needs_proof_or_an_authorised_exception_and_drivers_see_only_their_own(db):
    from app.modules.tenants.models import User
    w = await world(db)
    await released_stock(db, w)
    hotel = await customer(db, w)
    done = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 2, hotel, for_delivery=True), active_branch_id=w.main.id)
    assert await containers.customer_balances(db, w.t.id, hotel.id) == []  # containers go out with the delivery, not at the counter
    driver = User(email=f"qa-{uuid.uuid4().hex[:8]}@test.local", hashed_password="x", full_name="QA-Driver", tenant_id=w.t.id, is_active=True, role="member")
    other = User(email=f"qa-{uuid.uuid4().hex[:8]}@test.local", hashed_password="x", full_name="QA-Driver2", tenant_id=w.t.id, is_active=True, role="member")
    db.add_all([driver, other])
    await db.flush()
    driver, other = await fresh(db, driver), await fresh(db, other)
    d = await deliveries.create_delivery(db, w.owner, done.id)
    assert d.lines[0].batch_number is not None and d.lines[0].containers == 2
    await deliveries.load(db, w.owner, d.id)
    with pytest.raises(ValidationError):
        await deliveries.dispatch(db, w.owner, d.id, vehicle="RAB 123A", driver_id=None, route="Kigali", delivery_note=None)
    await deliveries.dispatch(db, w.owner, d.id, vehicle="RAB 123A", driver_id=driver.id, route="Kigali", delivery_note="DN-001")
    rows, _ = await deliveries.list_deliveries(db, other, status=None, branches=None, offset=0, limit=10)
    assert rows == []  # another driver sees nothing
    rows, _ = await deliveries.list_deliveries(db, driver, status=None, branches=None, offset=0, limit=10)
    assert [r.id for r in rows] == [d.id]
    with pytest.raises(ValidationError, match="Proof of delivery"):
        await deliveries.record_delivery(db, driver, d.id, delivered={}, received_by=None, signature_url=None, photo_url=None)
    # One refused: an exception, which the driver can't authorise; closing waits for it.
    await deliveries.record_delivery(db, driver, d.id, delivered={d.lines[0].id: Decimal(1)}, received_by="Front desk", signature_url=None,
                                     photo_url="https://x/p.jpg", exception_type="refused", exception_reason="One jerrican leaking", empties_collected=1)
    with pytest.raises(ValidationError, match="authorised"):
        await deliveries.close(db, driver, d.id)
    with pytest.raises(ForbiddenError):
        await deliveries.authorise_exception(db, driver, d.id)
    await deliveries.authorise_exception(db, w.owner, d.id)
    closed = await deliveries.close(db, w.owner, d.id)
    assert closed.status == "closed"
    rows = await containers.customer_balances(db, w.t.id, hotel.id)
    assert (rows[0]["supplied"], rows[0]["empties_pending"], rows[0]["outstanding"]) == (1, 1, 1)


# ── 10. Transfers reconcile sent vs received ─────────────────────────────────

async def test_a_transfer_between_branches_reconciles_sent_and_received(db):
    from app.modules.inventory.models.warehouse import Warehouse
    from app.modules.inventory.schemas.transfer import ReceivedLine, StockTransferCreate, StockTransferUpdate, TransferItemCreate
    from app.modules.inventory.service import transfer as transfers
    w = await world(db)
    await released_stock(db, w)
    main = (await db.execute(select(Warehouse).where(Warehouse.tenant_id == w.t.id))).unique().scalar_one()  # opened by the ledger (B9)
    depot = Warehouse(tenant_id=w.t.id, code="DEP", name="Depot", branch_id=w.other.id, is_active=True)
    db.add(depot)
    await db.flush()
    t = await transfers.create_transfer(db, w.t.id, w.owner.id, StockTransferCreate(
        from_branch_id=w.main.id, to_branch_id=w.other.id, from_warehouse_id=main.id, to_warehouse_id=depot.id,
        items=[TransferItemCreate(product_id=w.water.id, product_name=w.water.name, quantity=10)]))
    await transfers.update_transfer(db, w.t.id, t.id, w.owner.id, StockTransferUpdate(status="in_transit"))
    from app.modules.inventory.models.transfer import StockTransferItem
    item_id = (await db.execute(select(StockTransferItem.id).where(StockTransferItem.transfer_id == t.id))).scalar_one()
    with pytest.raises(ValidationError, match="reason"):
        await transfers.update_transfer(db, w.t.id, t.id, w.owner.id, StockTransferUpdate(status="completed", received=[ReceivedLine(item_id=item_id, received_qty=9)]))
    done = await transfers.update_transfer(db, w.t.id, t.id, w.owner.id, StockTransferUpdate(
        status="completed", received=[ReceivedLine(item_id=item_id, received_qty=9)], discrepancy_reason="One jerrican cracked in transit"))
    assert (done.items[0].quantity, done.items[0].received_qty, done.items[0].discrepancy_reason) == (10, 9, "One jerrican cracked in transit")
    held = {wid: Decimal(0) for wid in (main.id, depot.id)}
    for m in (await db.execute(select(StockMovement).where(StockMovement.tenant_id == w.t.id, StockMovement.product_id == w.water.id))).unique().scalars():
        held[m.warehouse_id] = held.get(m.warehouse_id, Decimal(0)) + Decimal(str(m.quantity))
    water = (await db.execute(select(Product).where(Product.id == w.water.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert (held[main.id], held[depot.id], Decimal(str(water.stock))) == (10, 9, 19)  # 20 made, 10 sent, 9 arrived, 1 written off
    assert (await db.execute(select(Transaction).where(Transaction.client_reference == f"trf-loss:{t.id}"))).scalar_one() is not None


# ── 12. Reversal keeps the original and links the correction ─────────────────

async def test_voiding_a_sale_keeps_the_original_journal_links_the_reversal_and_restores_the_batch(db):
    w = await world(db)
    batch = await released_stock(db, w, units=10)
    done = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 3), active_branch_id=w.main.id)
    await order_service.void_order(db, w.t.id, done.id, w.owner.id, "QA", "Keyed twice")
    journals = (await db.execute(select(Transaction).where(Transaction.order_id == done.id).order_by(Transaction.created_at))).scalars().all()
    original = next(j for j in journals if j.type == "sale")
    reversal = next(j for j in journals if j.type == "reversal")
    assert original.status == "Posted" and reversal.reversal_of_id == original.id
    await db.refresh(batch)
    assert Decimal(batch.quantity_remaining) == 10
    allocation = (await db.execute(select(BatchAllocation).where(BatchAllocation.order_id == done.id))).scalar_one()
    assert Decimal(allocation.reversed_qty) == 3  # the allocation stays; its reversal is recorded on it


# ── 13. Month close: subledger = GL ──────────────────────────────────────────

async def test_month_close_inventory_subledger_equals_the_gl(db):
    w = await world(db)
    await released_stock(db, w, units=20)
    _, held = await produce(db, w, units=5)  # still on hold
    await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 7), active_branch_id=w.main.id)
    rows = {r["bucket"]: r for r in await inventory_reconciliation(db, w.t.id)}
    assert all(r["difference"] == 0 for r in rows.values()), rows
    assert rows["blocked"]["gl"] == 5 * Decimal(held.unit_cost) and rows["available"]["gl"] == 13 * Decimal(held.unit_cost)
    assert rows["wip"]["gl"] == 0 and rows["raw"]["gl"] > 0


# ── 9 (B9). Every stock change is a movement, warehouses on or off ──────────

async def test_issue_release_and_sale_all_write_stock_movements(db):
    w = await world(db)
    await released_stock(db, w, units=4)
    await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 1), active_branch_id=w.main.id)
    kinds = {(m.product_id, m.movement_type) for m in (await db.execute(select(StockMovement).where(StockMovement.tenant_id == w.t.id))).unique().scalars()}
    assert {(w.jerrican.id, "opening"), (w.jerrican.id, "production"), (w.water.id, "release"), (w.water.id, "sale")} <= kinds
    sale_row = (await db.execute(select(StockMovement).where(StockMovement.product_id == w.water.id, StockMovement.movement_type == "sale"))).unique().scalar_one()
    assert (Decimal(sale_row.balance_before), Decimal(sale_row.balance_after)) == (4, 3)


# ── B3 / B12: no typed-in stock, no selling packaging ────────────────────────

async def test_a_manufacturer_cannot_type_stock_and_cannot_sell_packaging(db):
    from app.modules.inventory.schemas.product import ProductCreate
    from app.modules.inventory.service.product import create_product
    w = await world(db)
    with pytest.raises(ValidationError, match="can't type stock"):
        await create_product(db, w.t.id, ProductCreate(name="QA Water 5L", price=600, stock=50), actor=w.owner)
    made = await create_product(db, w.t.id, ProductCreate(name="QA Water 5L", price=600), actor=w.owner)
    assert made.stock == 0
    with pytest.raises(ValidationError, match="packaging item and can't be sold"):
        await order_service.create_order(db, w.t.id, w.owner.id, OrderCreate(status="Completed", amount_paid=100, payment_method="cash", items=[
            OrderItemCreate(product_id=w.cap.id, product_name=w.cap.name, unit_price=100, quantity=1)]), active_branch_id=w.main.id)


async def test_an_approved_stock_adjustment_needs_evidence_another_approver_and_posts_once(db):
    from app.modules.approvals import service as approvals
    w = await world(db)
    with pytest.raises(ValidationError, match="evidence"):
        await approvals.create_request(db, w.clerk, kind="stock_adjustment", subject_id=w.cap.id, branch_id=None, reason="Physical count",
                                       payload={"new_stock": 520})
    request = await approvals.create_request(db, w.clerk, kind="stock_adjustment", subject_id=w.cap.id, branch_id=None, reason="Physical count",
                                             payload={"new_stock": 520, "evidence_url": "https://x/count.pdf"}, notify=False)
    with pytest.raises(ForbiddenError):  # the owner approving their own needs the explicit setting; the clerk has no authority
        await approvals.decide(db, w.clerk, request.id, approve=True, note=None)
    before = await balance(db, w.t.id, "1210")
    await approvals.decide(db, w.t.id and w.owner, request.id, approve=True, note="Count sheet checked")
    assert await balance(db, w.t.id, "1210") == before + 20 * 50  # 20 caps found, at 50
    assert (await db.execute(select(Transaction).where(Transaction.client_reference == f"adj:{request.id}"))).scalar_one() is not None


# ── 1. Meter readings, through the API ───────────────────────────────────────

async def test_meter_readings_give_consumption_in_m3_and_litres_and_the_api_refuses_bad_readings(db):
    from httpx import ASGITransport, AsyncClient

    from app.core.database import get_db
    from app.core.deps import get_current_user
    from app.main import app
    from app.modules.manufacturing.schemas import MeterCreate, SupplySourceCreate
    from app.modules.manufacturing.service.resources import create_meter, create_supply_source
    w = await world(db)
    source = await create_supply_source(db, w.t.id, SupplySourceCreate(name="Mains", source_type="utility", status="active", is_verified=True), actor_id=None)
    with pytest.raises(ValidationError, match="calibration"):  # B17
        await create_meter(db, w.t.id, MeterCreate(source_id=source.id, meter_ref="M-1", unit="m3", opening_reading=Decimal(100), status="active"))
    meter = await create_meter(db, w.t.id, MeterCreate(source_id=source.id, meter_ref="M-1", unit="m3", opening_reading=Decimal(100), status="active",
                                                       calibration_date=date(2026, 6, 1), calibration_due_date=date.today()))
    assert meter.calibration_warning == "Calibration due in 0 days"

    async def database():
        yield db
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = lambda: w.owner
    url = f"/api/v1/tenants/manufacturing/meters/{meter.id}/readings"
    try:
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t") as client:
            first = await client.post(url, json={"reading_at": "2026-12-01T08:00:00Z", "current_reading": "105"})
            second = await client.post(url, json={"reading_at": "2026-12-02T08:00:00Z", "current_reading": "112"})
            lower = await client.post(url, json={"reading_at": "2026-12-03T08:00:00Z", "current_reading": "111"})
            duplicate = await client.post(url, json={"reading_at": "2026-12-02T08:00:00Z", "current_reading": "120"})
            mismatch = await client.post(url, json={"reading_at": "2026-12-04T08:00:00Z", "current_reading": "130", "previous_reading": "100"})
    finally:
        app.dependency_overrides.clear()
    assert first.status_code in (200, 201), first.text
    a, b = first.json()["data"], second.json()["data"]
    assert (Decimal(a["consumption"]), Decimal(b["consumption"])) == (5, 7)
    assert Decimal(a["consumption_base"]) + Decimal(b["consumption_base"]) == 12000  # litres
    assert (lower.status_code, duplicate.status_code, mismatch.status_code) == (422, 409, 422), (lower.text, duplicate.text, mismatch.text)


# ── 11. Tenant and branch isolation ──────────────────────────────────────────

async def test_a_franchise_user_sees_only_their_own_branch_and_business(db):
    from httpx import ASGITransport, AsyncClient

    from app.core.database import get_db
    from app.core.deps import get_current_user
    from app.main import app
    w = await world(db)
    _, plant_batch = await produce(db, w, units=3)  # made in the plant (main branch)
    franchisee = await fresh(db, w.qc2)
    franchisee.branch_ids = [str(w.other.id)]
    franchisee.branch_id = w.other.id
    outsider = await world(db)
    _, foreign = await produce(db, outsider, units=2)

    async def database():
        yield db
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = lambda: franchisee
    base = "/api/v1/tenants/manufacturing/quality"
    try:
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t") as client:
            listed = await client.get(f"{base}/batches")
            other_branch = await client.get(f"{base}/batches/{plant_batch.id}")
            other_branch_trace = await client.get(f"{base}/batches/{plant_batch.id}/genealogy")
            other_tenant = await client.get(f"{base}/batches/{foreign.id}")
            release = await client.post(f"{base}/batches/{plant_batch.id}/release", json={})
            deliveries_list = await client.get("/api/v1/tenants/sales/deliveries")
    finally:
        app.dependency_overrides.clear()
    assert listed.status_code == 200 and listed.json()["data"]["items"] == []
    assert (other_branch.status_code, other_branch_trace.status_code, other_tenant.status_code, release.status_code) == (404, 404, 404, 404)
    assert deliveries_list.status_code == 403  # no deliveries permission at all


async def test_held_quantity_never_counts_as_available_after_hold_of_a_released_batch(db):
    w = await world(db)
    batch = await released_stock(db, w, units=6)
    await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 2), active_branch_id=w.main.id)
    await batches.hold(db, w.t.id, batch.id, w.qc, "Customer complaint: taste")  # a recall of what is left
    water = (await db.execute(select(Product).where(Product.id == w.water.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert water.stock == 0
    await db.refresh(batch)
    assert (Decimal(batch.quantity_remaining), Decimal(batch.qty_on_hold), batch.status) == (0, 4, "quarantined")
    trace = await batches.genealogy(db, w.t.id, batch.id)
    assert [c["quantity"] for c in trace["customers"]] == [2] and len(trace["materials"]) == 0
    assert datetime.now(UTC)  # keep the import used


# ── B15. Selling below the price list needs an approved override, used once ──

async def test_a_price_below_the_list_needs_an_approved_override_used_once(db):
    from app.modules.approvals import service as approvals
    w = await world(db)
    await released_stock(db, w, units=10)
    cheap = OrderCreate(status="Completed", amount_paid=1200, payment_method="cash",
                        items=[OrderItemCreate(product_id=w.water.id, product_name=w.water.name, unit_price=1200, quantity=1)])
    with pytest.raises(ValidationError, match="below the price list"):
        await order_service.create_order(db, w.t.id, w.clerk.id, cheap, active_branch_id=w.main.id)
    request = await approvals.create_request(db, w.clerk, kind="price_override", subject_id=None, branch_id=None, reason="Loyal hotel customer",
                                             payload={"lines": [{"product_id": str(w.water.id), "price": 1200}]}, notify=False)
    with pytest.raises(ForbiddenError):  # not by the person who asked
        await approvals.decide(db, w.clerk, request.id, approve=True, note=None)
    await approvals.decide(db, w.owner, request.id, approve=True, note=None)
    done = await order_service.create_order(db, w.t.id, w.clerk.id, cheap.model_copy(update={"price_override_approval_id": request.id}),
                                            active_branch_id=w.main.id)
    assert float(done.items[0].unit_price) == 1200
    with pytest.raises(ValidationError, match="already used"):
        await order_service.create_order(db, w.t.id, w.clerk.id, cheap.model_copy(update={"price_override_approval_id": request.id}),
                                         active_branch_id=w.main.id)


# ── B10. The owner self-approves only when the business allows it, audited ───

async def test_owner_self_approval_needs_the_explicit_setting_and_is_audited(db):
    from app.core.sod import enforce
    from app.modules.audit.models import AuditLog
    w = await world(db)
    with pytest.raises(ForbiddenError):
        await enforce(db, w.t.id, "batch_release", creator_id=w.owner.id, actor_id=w.owner.id, actor_is_owner=True)
    w.t.sod_policy = {"owner_self_approve": True, "branches": {str(w.other.id): {"returns": False}}}
    await db.flush()
    await enforce(db, w.t.id, "batch_release", creator_id=w.owner.id, actor_id=w.owner.id, actor_is_owner=True)
    assert (await db.execute(select(AuditLog).where(AuditLog.tenant_id == w.t.id, AuditLog.action == "sod.owner_self_approval"))).scalars().first()
    with pytest.raises(ForbiddenError):  # still never for anyone else
        await enforce(db, w.t.id, "batch_release", creator_id=w.qc.id, actor_id=w.qc.id)
    await enforce(db, w.t.id, "returns", creator_id=w.qc.id, actor_id=w.qc.id, branch_id=w.other.id)  # switched off for that branch
