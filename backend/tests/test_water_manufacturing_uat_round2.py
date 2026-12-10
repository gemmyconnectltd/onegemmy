"""PESAA Water Manufacturing UAT round 2: finished goods never skip quality (N1), inventory postings and the ledger repair (B4), owner
self-approval (N4), item types (B12), batch safety (B2), meter readings on the server (B20) and branch stock (N2/N3). Real database,
rolled back."""
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.warehouse import Warehouse
from app.modules.inventory.schemas.product import RestockRequest
from app.modules.manufacturing.service import batches
from app.modules.manufacturing.service.costing import inventory_reconciliation
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import order as order_service
from tests.test_water_manufacturing_uat import balance, pass_checks, produce, sale, world

pytestmark = pytest.mark.db


async def shared_warehouse(db, w) -> Warehouse:
    found = (await db.execute(select(Warehouse).where(Warehouse.tenant_id == w.t.id, Warehouse.branch_id.is_(None)))).scalars().first()
    if found is None:
        found = Warehouse(tenant_id=w.t.id, code="MAIN", name="Main warehouse", is_default=True)
        db.add(found)
        await db.flush()
    return found


async def reload(db, product_id) -> Product:
    return (await db.execute(select(Product).where(Product.id == product_id).execution_options(populate_existing=True))).unique().scalar_one()


async def pending_of(db, w) -> list[InventoryBatch]:
    return list((await db.execute(select(InventoryBatch).where(InventoryBatch.tenant_id == w.t.id, InventoryBatch.product_id == w.water.id,
                                                               InventoryBatch.status == "pending_inspection")
                                  .execution_options(populate_existing=True))).unique().scalars().all())


# ── N1: finished goods can't skip quality ────────────────────────────────────

async def test_receiving_a_finished_good_lands_as_a_pending_batch_and_cannot_be_sold(db):
    from app.modules.inventory.service.warehouse import receive_stock
    w = await world(db)
    w.water.cost = 200
    wh = await shared_warehouse(db, w)
    result = await receive_stock(db, w.t.id, w.owner, wh.id, [{"product_id": w.water.id, "quantity": 10}], "Found in store", "GRN-1")
    assert len(result["pending_inspection"]) == 1
    assert (await reload(db, w.water.id)).stock == 0  # nothing sellable
    [batch] = await pending_of(db, w)
    assert (Decimal(batch.qty_on_hold), Decimal(batch.quantity_remaining), batch.source) == (10, 0, "receipt")
    assert await balance(db, w.t.id, "1230") == 2000 and await balance(db, w.t.id, "3050") == -2000  # Dr FG on hold / Cr opening equity
    with pytest.raises(ValidationError, match="Only 0 released units"):
        await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 1), active_branch_id=w.main.id)
    # Released after its checks, it sells.
    await pass_checks(db, w, batch)
    await batches.release(db, w.t.id, batch.id, w.qc2)
    await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 3), active_branch_id=w.main.id)
    assert (await reload(db, w.water.id)).stock == 7


async def test_an_untracked_finished_good_cannot_be_received_and_packaging_posts_to_raw_materials(db):
    from app.modules.inventory.service.warehouse import receive_stock
    w = await world(db)
    wh = await shared_warehouse(db, w)
    loose = Product(tenant_id=w.t.id, name="QA Untracked water", sku="UW", price=500, cost=100, stock=0, item_type="finished_good")
    db.add(loose)
    await db.flush()
    with pytest.raises(ValidationError, match="SKU profile"):
        await receive_stock(db, w.t.id, w.owner, wh.id, [{"product_id": loose.id, "quantity": 5}], None, None)
    before = await balance(db, w.t.id, "1210")
    await receive_stock(db, w.t.id, w.owner, wh.id, [{"product_id": w.cap.id, "quantity": 100}], None, "GRN-2")
    assert await balance(db, w.t.id, "1210") - before == 100 * 50


async def test_restocking_a_finished_good_creates_a_pending_batch_and_direct_adjustment_is_refused(db):
    from app.modules.inventory.service.product import restock_product
    w = await world(db)
    await shared_warehouse(db, w)
    await restock_product(db, w.t.id, w.water.id, RestockRequest(qty=5, reason="Counted at the plant"), actor=w.owner, branch_id=w.main.id)
    assert (await reload(db, w.water.id)).stock == 0
    assert [Decimal(b.qty_on_hold) for b in await pending_of(db, w)] == [5]
    with pytest.raises(ValidationError, match="approval"):
        await restock_product(db, w.t.id, w.water.id, RestockRequest(qty=50, mode="adjust"), actor=w.owner, branch_id=w.main.id)


# ── N1 + B4: the repair of existing data ─────────────────────────────────────

async def test_the_repair_sends_uninspected_stock_back_to_inspection_and_reconciles_the_ledger(db):
    from app.modules.manufacturing.service.backfill import backfill_tenant
    w = await world(db)
    w.water.cost = 300
    # As found on the live tenant: a released batch made from received stock, never inspected, and unbatched stock beside it.
    legacy = InventoryBatch(tenant_id=w.t.id, product_id=w.water.id, batch_number="QA-U-001", quantity=50, quantity_remaining=46, unit_cost=300,
                            status="released", source="adjustment")
    db.add(legacy)
    w.water.stock = 48
    await db.flush()
    summary = await backfill_tenant(db, w.t.id)
    assert "QA-U-001" in summary["quarantined"] and len(summary["quarantined"]) == 2  # the batch, and the 2 units without one
    assert (await reload(db, w.water.id)).stock == 0
    with pytest.raises(ValidationError, match="Only 0 released units"):
        await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 1), active_branch_id=w.main.id)
    rows = {r["account"]: r for r in await inventory_reconciliation(db, w.t.id)}
    assert all(rows[code]["difference"] == 0 for code in ("1200", "1210", "1230")), rows
    assert rows["1230"]["gl"] == 48 * 300
    again = await backfill_tenant(db, w.t.id)
    assert again == {"quarantined": [], "movement_journals": 0, "catch_up": [], "returns_to_hold": []}


# ── B2: batch safety ─────────────────────────────────────────────────────────

async def test_a_used_batch_is_voided_never_deleted_and_hand_added_batches_wait_for_inspection(db):
    from app.modules.inventory.schemas.batch import BatchCreate
    from app.modules.inventory.service import batch as batch_service
    w = await world(db)
    _, batch = await produce(db, w, units=4)
    with pytest.raises(ConflictError, match="Void"):
        await batch_service.delete_batch(db, w.t.id, batch.id)
    with pytest.raises(ConflictError, match="still holds stock"):
        await batch_service.void_batch(db, w.t.id, batch.id, w.owner, "Entered twice")
    await batches.reject(db, w.t.id, batch.id, w.qc2, "Seal failure")
    voided = await batch_service.void_batch(db, w.t.id, batch.id, w.owner, "Entered twice")
    assert (voided.status, voided.in_use) == ("void", True)
    added = await batch_service.create_batch(db, w.t.id, BatchCreate(product_id=w.water.id, batch_number="QA-HAND-1", quantity=6, unit_cost=100), w.owner)
    assert (added.status, added.qty_on_hold, added.quantity_remaining) == ("pending_inspection", 6, 0)


# ── B20: meter readings on the server ────────────────────────────────────────

async def test_the_meter_readings_endpoint_refuses_lower_duplicate_and_mismatched_readings(db):
    from httpx import ASGITransport, AsyncClient

    from app.core.database import get_db
    from app.core.deps import get_current_user
    from app.main import app
    from app.modules.manufacturing.schemas import MeterCreate, SupplySourceCreate
    from app.modules.manufacturing.service.resources import create_meter, create_supply_source
    w = await world(db)
    source = await create_supply_source(db, w.t.id, SupplySourceCreate(name="Borehole", source_type="own_source", status="active", is_verified=True), actor_id=None)
    meter = await create_meter(db, w.t.id, MeterCreate(source_id=source.id, meter_ref="BH-1", unit="m3", opening_reading=Decimal(100), status="active",
                                                       calibration_date=date(2026, 6, 1), calibration_due_date=date(2027, 6, 1)))

    async def database():
        yield db
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = lambda: w.owner
    url, m = "/api/v1/tenants/manufacturing/meter-readings", str(meter.id)
    try:
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t") as client:
            ok = await client.post(url, json={"meter_id": m, "reading_at": "2026-12-01T08:00:00Z", "current_reading": "110"})
            lower = await client.post(url, json={"meter_id": m, "reading_at": "2026-12-02T08:00:00Z", "current_reading": "105"})
            rollover_no_reason = await client.post(url, json={"meter_id": m, "reading_at": "2026-12-02T08:00:00Z", "current_reading": "5",
                                                              "reading_type": "rollover"})
            duplicate = await client.post(url, json={"meter_id": m, "reading_at": "2026-12-01T08:00:00Z", "current_reading": "120"})
            mismatch = await client.post(url, json={"meter_id": m, "reading_at": "2026-12-03T08:00:00Z", "current_reading": "130", "previous_reading": "100"})
            earlier = await client.post(url, json={"meter_id": m, "reading_at": "2026-11-30T08:00:00Z", "current_reading": "140"})
            rollover = await client.post(url, json={"meter_id": m, "reading_at": "2026-12-04T08:00:00Z", "current_reading": "5",
                                                    "reading_type": "rollover", "correction_reason": "Meter wrapped at 9999"})
    finally:
        app.dependency_overrides.clear()
    assert ok.status_code == 201, ok.text
    assert (lower.status_code, rollover_no_reason.status_code, duplicate.status_code, mismatch.status_code, earlier.status_code) == (422, 422, 409, 422, 422)
    assert rollover.status_code == 201, rollover.text


# ── N4: only the Owner self-approves, and only when the business allows it ───

async def test_only_the_owner_role_self_approves_and_it_shows(db):
    from app.core.sod import enforce, is_owner_role
    from app.modules.manufacturing.schemas import ProductionOrderRead
    from app.modules.tenants.models import User
    from tests.test_request_lifecycle import fresh
    w = await world(db)
    admin = User(email="qa-admin@test.local", hashed_password="x", full_name="QA-Admin", tenant_id=w.t.id, is_active=True, role="admin", is_superuser=True)
    db.add(admin)
    await db.flush()
    admin = await fresh(db, admin)
    w.t.sod_policy = {"owner_self_approve": True}
    await db.flush()
    with pytest.raises(ForbiddenError):  # an administrator never self-approves, setting or not
        await enforce(db, w.t.id, "work_order_approval", creator_id=admin.id, actor_id=admin.id, actor_is_owner=is_owner_role(admin))
    await enforce(db, w.t.id, "work_order_approval", creator_id=w.owner.id, actor_id=w.owner.id, actor_is_owner=is_owner_role(w.owner))
    read = ProductionOrderRead.model_construct(created_by=w.owner.id, approved_by=w.owner.id, completed_by=None, reconciled_by=None)
    assert read.self_approved is True


# ── B12: item types ──────────────────────────────────────────────────────────

async def test_packaging_cannot_be_sold(db):
    w = await world(db)
    line = OrderItemCreate(product_id=w.cap.id, product_name=w.cap.name, unit_price=100, quantity=1)
    with pytest.raises(ValidationError, match="can't be sold"):
        await order_service.create_order(db, w.t.id, w.owner.id, OrderCreate(status="Completed", amount_paid=100, payment_method="cash", items=[line]),
                                         active_branch_id=w.main.id)


# ── N2: the shared warehouse a single branch sells from is that branch's stock ─

async def test_a_shared_warehouse_serving_one_branch_counts_as_that_branchs_stock(db):
    from app.modules.inventory.service.branch_inventory import SHARED, layout
    w = await world(db)
    wh = await shared_warehouse(db, w)
    lay = await layout(db, w.t.id)
    assert wh.id in lay.by_branch[SHARED]  # two branches sell from it: it stays shared
    w.other.status = "inactive"
    await db.flush()
    lay = await layout(db, w.t.id)
    assert wh.id in lay.by_branch[w.main.id] and lay.row_of(wh.id) == w.main.id and SHARED not in lay.by_branch
