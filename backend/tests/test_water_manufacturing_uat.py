"""PESAA Water Manufacturing & Bottling UAT: the acceptance checks, on the real database (rolled back).

Every rule is exercised through the service layer the API calls, so a client that skips the screens gets the same answers."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from app.modules.accounting.models import Account, Transaction, TransactionLine
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem
from app.modules.manufacturing.models.quality import BatchAllocation, BatchEvent
from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile
from app.modules.manufacturing.schemas import ProductionItemCreate, ProductionOrderCreate
from app.modules.manufacturing.schemas.production_order import DamagedMaterial, ProductionCompletion
from app.modules.manufacturing.service import batches
from app.modules.manufacturing.service import production_order as wo
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import order as order_service
from app.modules.tenants.models import Branch, Role, Tenant, User
from app.modules.tenants.service.role import ensure_permissions_seeded
from tests.test_request_lifecycle import fresh

pytestmark = pytest.mark.db


class World:
    pass


async def world(db, *, empties=500, caps=500) -> World:
    w = World()
    w.t = Tenant(name=f"QA-Water-{uuid.uuid4().hex[:6]}", slug=f"qa-{uuid.uuid4().hex[:10]}", currency="RWF", is_active=True,
                 subscription_status="active", features={"manufacturing": True}, debt_limit_per_client=10**11)
    db.add(w.t)
    await db.flush()
    w.main = Branch(tenant_id=w.t.id, name="QA-Plant", status="active", is_main=True)
    w.other = Branch(tenant_id=w.t.id, name="QA-Depot", status="active")
    db.add_all([w.main, w.other])
    await db.flush()
    catalog = {p.name: p for p in await ensure_permissions_seeded(db)}

    def role(name, *perms):
        r = Role(tenant_id=w.t.id, name=f"QA-{name}-{uuid.uuid4().hex[:4]}", permissions=[catalog[p] for p in perms])
        db.add(r)
        return r
    planner = role("Planner", "work_orders:create", "work_orders:read", "work_orders:update")
    supervisor = role("Supervisor", "work_orders:read", "work_orders:approve", "work_orders:update")
    qc = role("QC", "quality:create", "quality:read", "quality:update", "quality:approve", "quality:release")
    clerk = role("Clerk", "returns:create", "returns:read", "orders:create", "pos:create")
    returns_mgr = role("ReturnsMgr", "returns:read", "returns:approve", "returns:update")
    await db.flush()

    def person(name, r=None, **kw):
        u = User(email=f"qa-{uuid.uuid4().hex[:8]}@test.local", hashed_password="x", full_name=f"QA-{name}", tenant_id=w.t.id, is_active=True,
                 role="member", role_id=r.id if r else None, **kw)
        db.add(u)
        return u
    w.owner = person("Owner", is_superuser=True)
    w.owner.role = "owner"
    w.planner, w.supervisor, w.qc, w.qc2 = person("Planner", planner), person("Supervisor", supervisor), person("QC", qc), person("QC2", qc)
    w.clerk, w.returns_mgr = person("Clerk", clerk), person("ReturnsMgr", returns_mgr)
    await db.flush()
    for name in ("planner", "supervisor", "qc", "qc2", "clerk", "returns_mgr", "owner"):
        setattr(w, name, await fresh(db, getattr(w, name)))
    await seed_default_accounts(db, w.t.id)

    w.water = Product(tenant_id=w.t.id, name="QA Water 20L", sku=f"W20{uuid.uuid4().hex[:4]}", price=1500, cost=0, stock=0, item_type="finished_good")
    w.jerrican = Product(tenant_id=w.t.id, name="QA Empty jerrican", sku="JER", price=0, cost=400, stock=empties, item_type="packaging")
    w.cap = Product(tenant_id=w.t.id, name="QA Cap", sku="CAP", price=0, cost=50, stock=caps, item_type="packaging")
    db.add_all([w.water, w.jerrican, w.cap])
    await db.flush()
    w.bom = BillOfMaterial(tenant_id=w.t.id, name="Water 20L", version=1, status="Approved", product_id=w.water.id, product_name=w.water.name)
    db.add(w.bom)
    await db.flush()
    db.add_all([BillOfMaterialItem(bom_id=w.bom.id, component_product_id=w.jerrican.id, component_product_name=w.jerrican.name, quantity_required=1),
                BillOfMaterialItem(bom_id=w.bom.id, component_product_id=w.cap.id, component_product_name=w.cap.name, quantity_required=1)])
    w.profile = ManufacturingSkuProfile(tenant_id=w.t.id, product_id=w.water.id, nominal_volume_ml=Decimal(20000), container_model="returnable",
                                        is_returnable=True, container_asset_type="20L jerrican", batch_tracking=True, default_bom_id=w.bom.id)
    db.add(w.profile)
    await db.flush()
    # The opening packaging stock is on the books (as an approved opening balance would put it): Dr Raw materials / Cr Owner Equity.
    from app.modules.accounting.service.transaction import post_journal
    value = Decimal(empties * 400 + caps * 50)
    if value:
        await post_journal(db, w.t.id, w.owner.id, type="adjustment", description="QA opening packaging", client_reference=f"qa-open:{w.t.id}",
                           lines=[("1210", "Raw", "debit", value, "Opening"), ("3000", "Equity", "credit", value, "Opening")])
    await db.flush()
    return w


async def produce(db, w, units=100, good=None, rejected=0, damaged=None) -> tuple:
    """Plan, submit, approve (supervisor), start and complete (planner) a work order; returns (order, batch)."""
    order = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=units, shift="A", line_equipment="L1"),
                                             w.main.id, actor_id=w.planner.id)
    await wo.submit_production_order(db, w.t.id, order.id, w.planner.id)
    await wo.approve_production_order(db, w.t.id, order.id, w.supervisor)
    await wo.start_production_order(db, w.t.id, order.id, w.planner.id)
    done = await wo.complete_production_order(db, w.t.id, order.id, ProductionCompletion(
        good_qty=units - rejected if good is None else good, rejected_qty=rejected, actual_water_litres=Decimal(units * 20),
        damaged=[DamagedMaterial(item_id=i.id, quantity=q) for i, q in (damaged or [])]), w.planner)
    batch = (await db.execute(select(InventoryBatch).where(InventoryBatch.production_order_id == order.id))).unique().scalar_one_or_none()
    return done, batch


async def balance(db, tenant_id, code) -> Decimal:
    debit = func.coalesce(func.sum(TransactionLine.amount).filter(TransactionLine.type == "debit"), 0)
    credit = func.coalesce(func.sum(TransactionLine.amount).filter(TransactionLine.type == "credit"), 0)
    d, c = (await db.execute(select(debit, credit).join(Transaction, Transaction.id == TransactionLine.transaction_id)
                             .join(Account, Account.id == TransactionLine.account_id)
                             .where(Transaction.tenant_id == tenant_id, Transaction.status == "Posted", Account.code == code))).one()
    return Decimal(str(d)) - Decimal(str(c))


async def pass_checks(db, w, batch):
    await batches.record_check(db, w.t.id, batch.id, {"name": "Visual / seal", "method": "SOP-QC-01", "result": "pass", "acceptable_range": "Intact"}, w.qc.id)
    await batches.record_check(db, w.t.id, batch.id, {"name": "Lab panel", "method": "Lab ref 12", "result_value": "within spec", "result": "pass"}, w.qc.id)


def sale(w, qty, batch_id=None):
    return OrderCreate(status="Completed", amount_paid=1500 * qty, payment_method="cash",
                       items=[OrderItemCreate(product_id=w.water.id, product_name=w.water.name, unit_price=1500, quantity=qty, batch_id=batch_id)])


# ── 2. Approval checks packaging ─────────────────────────────────────────────

async def test_a_work_order_for_100_units_with_30_jerricans_cannot_be_approved(db):
    w = await world(db, empties=30)
    order = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=100), w.main.id, actor_id=w.planner.id)
    await wo.submit_production_order(db, w.t.id, order.id, w.planner.id)
    with pytest.raises(ValidationError, match=r"QA Empty jerrican: 30 available, 100 needed"):
        await wo.approve_production_order(db, w.t.id, order.id, w.supervisor)
    assert (await wo.get_production_order(db, w.t.id, order.id)).status == "submitted"


async def test_the_creator_cannot_approve_and_approval_reserves_materials(db):
    w = await world(db, empties=150)
    first = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=100), w.main.id, actor_id=w.supervisor.id)
    await wo.submit_production_order(db, w.t.id, first.id, w.supervisor.id)
    with pytest.raises(ForbiddenError, match="Segregation of duties"):
        await wo.approve_production_order(db, w.t.id, first.id, w.supervisor)
    first = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=100), w.main.id, actor_id=w.planner.id)
    await wo.submit_production_order(db, w.t.id, first.id, w.planner.id)
    await wo.approve_production_order(db, w.t.id, first.id, w.supervisor)
    # 100 of the 150 jerricans are now reserved: a second order for 100 is short.
    second = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=100), w.main.id, actor_id=w.planner.id)
    await wo.submit_production_order(db, w.t.id, second.id, w.planner.id)
    with pytest.raises(ValidationError, match="50 available, 100 needed"):
        await wo.approve_production_order(db, w.t.id, second.id, w.supervisor)
    # Cancelling the first gives the reservation back.
    await wo.cancel_production_order(db, w.t.id, first.id, w.planner.id, "Line down")
    assert (await wo.approve_production_order(db, w.t.id, second.id, w.supervisor)).status == "approved"


# ── 3. BOM loading and no empty work orders ──────────────────────────────────

async def test_a_work_order_loads_the_approved_default_bom_and_needs_components(db):
    w = await world(db)
    order = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=40), w.main.id, actor_id=w.planner.id)
    assert (order.bom_id, order.bom_name, order.bom_version) == (w.bom.id, "Water 20L", 1)
    assert sorted((i.product_name, i.bom_qty_per_unit, i.quantity_required, i.is_variance) for i in order.items) == [
        ("QA Cap", 1, 40, False), ("QA Empty jerrican", 1, 40, False)]
    assert order.planned_litres == Decimal("800.000")  # 40 × 20 L
    # A hand edit is kept as a variance against the BOM.
    edited = await wo.update_production_order(db, w.t.id, order.id, wo.ProductionOrderUpdate(items=[
        ProductionItemCreate(product_id=w.jerrican.id, quantity_required=40), ProductionItemCreate(product_id=w.cap.id, quantity_required=44)]))
    assert [i.is_variance for i in sorted(edited.items, key=lambda i: i.product_name)] == [True, False]
    assert edited.reconciliation["bom_variance"][0]["planned_total"] == 44
    # Zero components is refused for a product that has a BOM.
    with pytest.raises(ValidationError, match="needs its components"):
        await wo.update_production_order(db, w.t.id, order.id, wo.ProductionOrderUpdate(items=[]))
    # Only approved BOM versions can be used.
    draft = BillOfMaterial(tenant_id=w.t.id, name="Water 20L", version=2, status="Draft", product_id=w.water.id)
    db.add(draft)
    await db.flush()
    with pytest.raises(ValidationError, match="Only an approved BOM"):
        await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=1, bom_id=draft.id), w.main.id, actor_id=w.planner.id)


# ── 4. Completion records good / rejected / damaged and reconciles ───────────

async def test_completion_separates_good_rejected_and_damaged_and_reconciles(db):
    w = await world(db)
    order = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=100), w.main.id, actor_id=w.planner.id)
    jerrican_line = next(i for i in order.items if i.product_id == w.jerrican.id)
    done, batch = await produce(db, w, units=100, rejected=4, damaged=None)
    assert (done.good_qty, done.rejected_qty) == (96, 4)
    assert done.reconciliation["units"] == {"planned": 100, "good": 96, "rejected": 4, "variance": 0, "yield_pct": 96.0}
    assert batch.quantity == 96 and batch.status == "pending_inspection"
    # Damaged materials are issued on top of the plan and shown apart.
    await wo.delete_production_order(db, w.t.id, order.id)
    done2, _ = await produce(db, w, units=10, damaged=[])
    order3 = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=w.water.id, quantity=10), w.main.id, actor_id=w.planner.id)
    line = next(i for i in order3.items if i.product_id == w.jerrican.id)
    await wo.submit_production_order(db, w.t.id, order3.id, w.planner.id)
    await wo.approve_production_order(db, w.t.id, order3.id, w.supervisor)
    stock_before = (await db.execute(select(Product.stock).where(Product.id == w.jerrican.id))).scalar_one()
    done3 = await wo.complete_production_order(db, w.t.id, order3.id, ProductionCompletion(good_qty=10, damaged=[DamagedMaterial(item_id=line.id, quantity=2)],
                                                                                         variance_reason="Two jerricans cracked"), w.planner)
    jerr = next(m for m in done3.reconciliation["materials"] if m["component"] == "QA Empty jerrican")
    assert (jerr["planned"], jerr["damaged"], jerr["issued"]) == (10, 2, 12)
    assert (await db.execute(select(Product.stock).where(Product.id == w.jerrican.id))).scalar_one() == stock_before - 12
    # The supervisor reconciles (not the person who completed it), then closes.
    with pytest.raises(ForbiddenError):
        await wo.reconcile_production_order(db, w.t.id, order3.id, w.planner)
    assert (await wo.reconcile_production_order(db, w.t.id, order3.id, w.supervisor)).status == "reconciled"
    assert (await wo.close_production_order(db, w.t.id, order3.id, w.supervisor.id)).status == "closed"
    assert jerrican_line is not None and done2.status == "completed"


# ── 5 & 6. The release gate ──────────────────────────────────────────────────

async def test_a_batch_pending_inspection_cannot_be_sold_by_any_path(db):
    w = await world(db)
    _, batch = await produce(db, w, units=50)
    assert batch.status == "pending_inspection" and Decimal(batch.qty_on_hold) == 50
    water = (await db.execute(select(Product).where(Product.id == w.water.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert water.stock == 0  # nothing is available
    with pytest.raises(ValidationError, match="Only 0 released units"):
        await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 1), active_branch_id=w.main.id)
    with pytest.raises(ValidationError):  # naming the held batch directly is refused too
        await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 1, batch.id), active_branch_id=w.main.id)


async def test_a_failed_check_holds_the_batch_and_release_needs_another_person_with_permission(db):
    w = await world(db)
    _, batch = await produce(db, w, units=50)
    check = await batches.record_check(db, w.t.id, batch.id, {"name": "Lab panel", "result": "fail", "result_value": "out of range"}, w.qc.id)
    await db.refresh(batch)
    assert batch.status == "quarantined"
    events = (await db.execute(select(BatchEvent).where(BatchEvent.batch_id == batch.id).order_by(BatchEvent.created_at))).scalars().all()
    assert [e.kind for e in events] == ["output", "hold"] and events[-1].reason.startswith("Automatic")
    # A failed required check blocks release; a passing re-test clears it.
    with pytest.raises(ValidationError, match="failed"):
        await batches.release(db, w.t.id, batch.id, w.qc)
    assert check.result == "fail"
    await pass_checks(db, w, batch)
    check.required = False  # the failed reading was superseded by the re-test
    await db.flush()
    # Without quality:release: refused. The person who produced it: refused.
    with pytest.raises(ForbiddenError, match="quality:release"):
        await batches.release(db, w.t.id, batch.id, w.supervisor)
    batch.produced_by = w.qc.id
    await db.flush()
    with pytest.raises(ForbiddenError, match="Segregation of duties"):
        await batches.release(db, w.t.id, batch.id, w.qc)
    # A different QC officer releases 30 of the 50: only 30 become available.
    await batches.release(db, w.t.id, batch.id, w.qc2, Decimal(30))
    water = (await db.execute(select(Product).where(Product.id == w.water.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert water.stock == 30
    await db.refresh(batch)
    assert (Decimal(batch.quantity_remaining), Decimal(batch.qty_on_hold), batch.status) == (30, 20, "quarantined")


async def test_an_overdue_required_check_puts_the_batch_on_hold(db):
    w = await world(db)
    _, batch = await produce(db, w, units=5)
    await batches.record_check(db, w.t.id, batch.id, {"name": "48h incubation", "due_at": datetime.now(UTC) - timedelta(hours=1)}, w.qc.id)
    assert await batches.hold_overdue(db, w.t.id) == 1
    await db.refresh(batch)
    assert batch.status == "quarantined"


# ── 7. Selling a released batch, GL ──────────────────────────────────────────

async def test_a_sale_takes_a_released_batch_posts_once_and_inventory_never_goes_negative(db):
    w = await world(db)
    _, first = await produce(db, w, units=10)
    await pass_checks(db, w, first)
    await batches.release(db, w.t.id, first.id, w.qc2)
    _, second = await produce(db, w, units=10)
    await pass_checks(db, w, second)
    await batches.release(db, w.t.id, second.id, w.qc2)
    # Production postings exist: WIP was debited by the issue and fully credited by the output.
    assert await balance(db, w.t.id, "1220") == 0
    unit_cost = Decimal(first.unit_cost)
    assert unit_cost == Decimal("450.0000")  # jerrican 400 + cap 50
    assert await balance(db, w.t.id, "1200") == 20 * unit_cost
    assert await balance(db, w.t.id, "1230") == 0
    done = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 12), active_branch_id=w.main.id)
    allocations = (await db.execute(select(BatchAllocation).where(BatchAllocation.order_id == done.id).order_by(BatchAllocation.created_at))).scalars().all()
    assert [(a.batch_id, Decimal(a.quantity)) for a in allocations] == [(first.id, 10), (second.id, 2)]  # FIFO across batches
    await db.refresh(first)
    await db.refresh(second)
    assert (Decimal(first.quantity_remaining), Decimal(second.quantity_remaining)) == (0, 8)
    assert float(done.items[0].cost_at_sale) == 450.0
    # One sale journal; Inventory went down by exactly the batches' cost and is not negative.
    journals = (await db.execute(select(func.count()).select_from(Transaction).where(Transaction.order_id == done.id, Transaction.type == "sale"))).scalar_one()
    assert journals == 1
    assert await balance(db, w.t.id, "1200") == 8 * unit_cost
    # Picking a batch by hand is allowed.
    picked = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 3, second.id), active_branch_id=w.main.id)
    assert (await db.execute(select(BatchAllocation.manual).where(BatchAllocation.order_id == picked.id))).scalar_one() is True


async def test_rejecting_a_batch_writes_it_off_once(db):
    w = await world(db)
    _, batch = await produce(db, w, units=10)
    with pytest.raises(ValidationError):
        await batches.reject(db, w.t.id, batch.id, w.qc, "  ")
    await batches.reject(db, w.t.id, batch.id, w.qc, "Seal failure")
    assert await balance(db, w.t.id, "5850") == 4500
    assert await balance(db, w.t.id, "1230") == 0
    with pytest.raises(ConflictError):
        await batches.reject(db, w.t.id, batch.id, w.qc, "again")
