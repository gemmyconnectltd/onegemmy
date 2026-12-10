"""Round 4: inventory in the ledger for every business (retail included), per branch. Real database, rolled back."""
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.stock_context import set_reason
from app.modules.accounting.models import Account, Transaction
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.accounting.service.inventory_opening import backfill, reconciliation
from app.modules.accounting.service.transaction import post_journal
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.warehouse import Warehouse
from app.modules.tenants.models import Branch, Tenant, User
from tests.test_water_manufacturing_uat import balance

pytestmark = pytest.mark.db


class Shop:
    pass


async def shop(db, monkeypatch) -> Shop:
    """A retail business (no SKU profile) with two branches, a warehouse each, and stock that reached the warehouses before the ledger
    posted receipts (as on OneGemmy Electronics)."""
    monkeypatch.setattr(settings, "ENFORCE_PLAN_ENTITLEMENTS", False)
    s = Shop()
    s.t = Tenant(name=f"QA-Retail-{uuid.uuid4().hex[:6]}", slug=uuid.uuid4().hex, currency="RWF", is_active=True, subscription_status="active", timezone="UTC")
    db.add(s.t)
    await db.flush()
    s.a = Branch(tenant_id=s.t.id, name="QA-Accra", is_main=True, status="active")
    s.b = Branch(tenant_id=s.t.id, name="QA-ju", status="active")
    db.add_all([s.a, s.b])
    await db.flush()
    s.wa = Warehouse(tenant_id=s.t.id, code="WA", name="Accra store", branch_id=s.a.id, is_default=True)
    s.wb = Warehouse(tenant_id=s.t.id, code="WB", name="ju store", branch_id=s.b.id)
    s.owner = User(tenant_id=s.t.id, full_name="QA-Owner", email=f"{uuid.uuid4().hex}@example.test", hashed_password="x", is_active=True,
                   is_superuser=True, role="owner")
    s.hammer = Product(tenant_id=s.t.id, name="QA Hammer", price=200, cost=100, stock=0)
    db.add_all([s.wa, s.wb, s.owner, s.hammer])
    await db.flush()
    await seed_default_accounts(db, s.t.id)
    set_reason("receipt", warehouse_id=s.wa.id)
    s.hammer.stock = 10
    await db.flush()
    set_reason("receipt", warehouse_id=s.wb.id)
    s.hammer.stock = 15
    await db.flush()
    # A sale from before branches were recorded: it credited Inventory with no branch.
    await post_journal(db, s.t.id, None, type="sale", description="QA old sale", client_reference=f"qa-old:{s.t.id}",
                       lines=[("5000", "COGS", "debit", Decimal(300), "COGS"), ("1200", "Inventory", "credit", Decimal(300), "Inventory")])
    await db.flush()
    return s


async def test_a_retail_business_gets_no_manufacturing_accounts(db, monkeypatch):
    s = await shop(db, monkeypatch)
    codes = set((await db.execute(select(Account.code).where(Account.tenant_id == s.t.id))).scalars().all())
    assert {"1200", "2050", "3050", "5800"} <= codes
    assert not codes & {"1220", "1230", "2300", "5850"}


async def test_the_opening_backfill_reconciles_every_branch_and_a_second_run_posts_nothing(db, monkeypatch):
    s = await shop(db, monkeypatch)
    before = await reconciliation(db, s.t.id)
    assert before["total"]["stock_value"] == 1500 and before["total"]["gl"] == -300
    revenue_before = await balance(db, s.t.id, "4000")
    first = await backfill(db, s.t.id)
    await db.flush()
    after = await reconciliation(db, s.t.id)
    assert after["total"]["difference"] == 0 and after["total"]["gl"] == 1500
    rows = {(r["branch"], r["account"]): r for r in after["rows"]}
    assert rows[("QA-Accra", "1200")]["gl"] == 1000 and rows[("QA-ju", "1200")]["gl"] == 500
    assert all(r["difference"] == 0 for r in after["rows"])
    kinds = [p["kind"] for p in first["posted"]]
    assert kinds.count("opening balance") == 2 and "branch attribution" in kinds
    refs = (await db.execute(select(Transaction.client_reference).where(Transaction.tenant_id == s.t.id,
                                                                        Transaction.client_reference.like("OB-%")))).scalars().all()
    assert len(refs) == 2 and len(set(refs)) == 2
    assert (await backfill(db, s.t.id))["posted"] == []  # idempotent
    assert await balance(db, s.t.id, "4000") == revenue_before  # sales untouched


async def test_retail_receiving_posts_to_the_branch_and_skips_the_quality_gate(db, monkeypatch):
    from app.modules.inventory.service.warehouse import receive_stock
    s = await shop(db, monkeypatch)
    await backfill(db, s.t.id)
    await receive_stock(db, s.t.id, s.owner, s.wb.id, [{"product_id": s.hammer.id, "quantity": 5}], None, "GRN-QA-1")
    hammer = (await db.execute(select(Product).where(Product.id == s.hammer.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert hammer.stock == 20  # straight into sellable stock, as before
    assert not (await db.execute(select(InventoryBatch).where(InventoryBatch.tenant_id == s.t.id))).first()
    rows = {(r["branch"], r["account"]): r for r in (await reconciliation(db, s.t.id))["rows"]}
    assert rows[("QA-ju", "1200")]["gl"] == 1000 and rows[("QA-ju", "1200")]["difference"] == 0  # booked to ju's books


async def test_an_approved_stock_count_posts_its_difference_once(db, monkeypatch):
    from app.modules.inventory.service.warehouse import decide_count, submit_count
    s = await shop(db, monkeypatch)
    await backfill(db, s.t.id)
    adj_before = await balance(db, s.t.id, "5800")
    count = await submit_count(db, s.t.id, s.owner, s.wa.id, [{"product_id": s.hammer.id, "counted_quantity": 7}], "QA count", False)
    await decide_count(db, s.t.id, s.owner, count["id"], True, "ok")
    assert await balance(db, s.t.id, "5800") - adj_before == 300  # 3 missing × 100: a loss
    assert (await reconciliation(db, s.t.id))["total"]["difference"] == 0


async def test_a_return_to_quarantine_books_its_cost_to_finished_goods_on_hold_without_autoflush(db):
    """The app's sessions don't autoflush: the return's journal must still see the quarantine allocation (RET-0003 on Isoko)."""
    from datetime import date

    from app.modules.sales.schemas import ReturnCreate, ReturnUpdate
    from app.modules.sales.schemas.return_item import ReturnItemCreate
    from app.modules.sales.service import order as order_service
    from app.modules.sales.service import return_ as returns
    from tests.test_water_manufacturing_uat_p1 import released_stock, sale
    from tests.test_water_manufacturing_uat import world
    w = await world(db)
    batch = await released_stock(db, w, units=5)
    done = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, 1), active_branch_id=w.main.id)
    line = ReturnItemCreate(order_item_id=done.items[0].id, product_id=w.water.id, product_name=w.water.name, quantity=1, refund_per_unit=1500)
    ret = await returns.create_return(db, w.t.id, w.clerk.id, ReturnCreate(order_id=done.id, return_date=date.today(), items=[line]))
    hold_before = await balance(db, w.t.id, "1230")
    db.sync_session.autoflush = False
    try:
        await returns.update_return(db, w.t.id, ret.id, w.returns_mgr.id, ReturnUpdate(status="Approved"), actor=w.returns_mgr)
    finally:
        db.sync_session.autoflush = True
    assert await balance(db, w.t.id, "1230") - hold_before == Decimal(batch.unit_cost)
