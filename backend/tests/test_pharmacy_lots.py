"""Medicine leaves a pharmacy batch by batch: earliest expiry first, never expired, and quarantine and disposal are recorded."""
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import func, select, update

from app.main import app
from app.modules.accounting.models import Account, Transaction, TransactionLine
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.transfer import StockTransferItem
from app.modules.inventory.models.variant import ProductVariant
from app.modules.inventory.models.warehouse import Warehouse
from app.modules.inventory.service import lots
from app.modules.manufacturing.models.quality import BatchAllocation, BatchEvent
from app.modules.notifications.models import UserNotification
from app.modules.notifications.stock_alerts import check_expiry
from app.modules.procurement.models.goods_receipt import GoodsReceipt
from app.modules.tenants.models import Branch, Role, User
from app.modules.tenants.service.role import ensure_permissions_seeded
from tests.test_pharmacy_batches import INV, _shop, held, lot, order, receive, stock
from tests.test_sales_team import API

ORDERS, LOTS = f"{API}/sales/orders", f"{INV}/lots"


@pytest.fixture
async def pharmacy(db, monkeypatch):
    s = await _shop(db, monkeypatch, "Pharmacy")
    yield s
    app.dependency_overrides.clear()


async def shelf(s, *entries, loose=0, product=None, variant=None):
    """Puts batches on the shelf: (number, quantity, days to expiry). `loose` is stock with no batch recorded."""
    product, target = product or s.product, variant or product or s.product
    where = await lots.place_of(s.db, s.tenant.id, s.branch.id)
    for number, quantity, days in entries:
        s.db.add(InventoryBatch(tenant_id=s.tenant.id, product_id=product.id, variant_id=variant.id if variant else None, branch_id=where.branch_id, is_lot=True,
                                batch_number=number, quantity=quantity, quantity_remaining=quantity, unit_cost=50, status="released",
                                expiry_date=s.today + timedelta(days=days)))
    target.stock = float(target.stock or 0) + sum(q for _, q, _ in entries) + loose
    await s.db.flush()


def cart(s, quantity, **line):
    return {"status": "Completed", "client_order_id": uuid.uuid4().hex, "payment_method": "cash", "amount_paid": 100 * quantity, "amount_tendered": 100 * quantity,
            "items": [{"product_id": str(s.product.id), "product_name": s.product.name, "unit_price": 100, "quantity": quantity, **line}]}


async def refused(s, call):
    """A refused request changes nothing: on the server its session closes without saving; the tests share one session, so undo it here."""
    async with s.db.begin_nested() as nested:
        res = await call()
        await nested.rollback()
    s.db.expire_all()
    for row in (s.tenant, s.product, s.branch, s.supplier, s.owner, s.ann):
        await s.db.refresh(row)
    assert res.status_code in (409, 422), res.text
    return res


async def left(s):
    return {n: (float(b.quantity_remaining), float(b.qty_on_hold)) for n, b in (await held(s)).items()}


async def balance(s, code):
    """Debits less credits of one account."""
    rows = (await s.db.execute(select(TransactionLine.type, func.sum(TransactionLine.amount)).join(Account, Account.id == TransactionLine.account_id).join(
        Transaction, Transaction.id == TransactionLine.transaction_id).where(Transaction.tenant_id == s.tenant.id, Account.code == code).group_by(TransactionLine.type))).all()
    sums = {k: D(str(v)) for k, v in rows}
    return sums.get("debit", D(0)) - sums.get("credit", D(0))


async def person(s, role, *permissions, branch=None):
    catalog = await ensure_permissions_seeded(s.db)
    made = Role(tenant_id=s.tenant.id, name=role, permissions=[p for p in catalog if p.name in permissions])
    s.db.add(made)
    await s.db.flush()
    user = User(tenant_id=s.tenant.id, full_name=role, email=f"{uuid.uuid4().hex}@example.test", hashed_password="x", is_active=True, is_superuser=False,
                role="member", role_id=made.id, branch_id=branch.id if branch else None, branch_ids=[str(branch.id)] if branch else None)
    s.db.add(user)
    await s.db.flush()
    return user


# ── Selling ──────────────────────────────────────────────────────────────────

@pytest.mark.db
async def test_a_sale_takes_the_batch_that_expires_first_and_a_void_puts_it_back(pharmacy):
    s = pharmacy
    await shelf(s, ("LATE", 10, 300), ("SOON", 4, 20), loose=5)
    async with s.client(s.owner) as c:
        sale = await c.post(ORDERS, json=cart(s, 6))
        assert sale.status_code == 201, sale.text
        assert await left(s) == {"LATE": (8, 0), "SOON": (0, 0)} and await stock(s) == 13
        sold = (await s.db.execute(select(BatchAllocation.quantity).where(BatchAllocation.tenant_id == s.tenant.id).order_by(BatchAllocation.quantity))).scalars().all()
        assert [float(q) for q in sold] == [2, 4]
        # beyond the batches, stock with no batch is still sold
        assert (await c.post(ORDERS, json=cart(s, 10))).status_code == 201
        assert await left(s) == {"LATE": (0, 0), "SOON": (0, 0)} and await stock(s) == 3
        void = await c.post(f"{ORDERS}/{sale.json()['data']['id']}/void", json={"reason": "wrong patient"})
        assert void.status_code == 200, void.text
    assert await left(s) == {"LATE": (2, 0), "SOON": (4, 0)} and await stock(s) == 9


@pytest.mark.db
async def test_expired_medicine_is_never_sold(pharmacy):
    s = pharmacy
    await shelf(s, ("OLD", 10, -1), ("GOOD", 3, 0))
    async with s.client(s.owner) as c:
        seen = next(p for p in (await c.get(f"{INV}/products?for_sale=true")).json()["data"]["items"] if p["id"] == str(s.product.id))
        assert seen["stock"] == 3 and seen["unavailable_reason"] is None
        res = await refused(s, lambda: c.post(ORDERS, json=cart(s, 4)))
        assert res.status_code == 422 and "Batch OLD" in res.json()["message"] and "Only 3 can be sold" in res.json()["message"], res.text
        batches = await held(s)
        old = str(batches["OLD"].id)
        res = await refused(s, lambda: c.post(ORDERS, json=cart(s, 1, batch_id=old)))
        assert res.status_code == 422 and "expired" in res.json()["message"], res.text
        assert await stock(s) == 13 and await left(s) == {"OLD": (10, 0), "GOOD": (3, 0)}
        assert (await c.post(ORDERS, json=cart(s, 3))).status_code == 201  # the last day is still a good day
        seen = next(p for p in (await c.get(f"{INV}/products?for_sale=true")).json()["data"]["items"] if p["id"] == str(s.product.id))
        assert seen["stock"] == 0 and seen["unavailable_reason"] == "All of it has expired" and seen["all_expired"] is True
        res = await refused(s, lambda: c.post(ORDERS, json=cart(s, 1)))
        assert res.status_code == 422 and "no other stock" in res.json()["message"], res.text
    assert await left(s) == {"OLD": (10, 0), "GOOD": (0, 0)}


@pytest.mark.db
async def test_a_batch_picked_by_hand_is_the_one_sold(pharmacy):
    s = pharmacy
    await shelf(s, ("A", 5, 30), ("B", 5, 300))
    b = (await held(s))["B"].id
    async with s.client(s.owner) as c:
        await refused(s, lambda: c.post(ORDERS, json=cart(s, 6, batch_id=str(b))))
        assert (await c.post(ORDERS, json=cart(s, 2, batch_id=str(b)))).status_code == 201
    assert await left(s) == {"A": (5, 0), "B": (3, 0)}


@pytest.mark.db
async def test_a_corrected_sale_moves_the_batches_with_it(pharmacy):
    s = pharmacy
    await shelf(s, ("A", 5, 30), ("B", 5, 300), ("X", 2, -5))
    async with s.client(s.owner) as c:
        sale = (await c.post(ORDERS, json=cart(s, 7))).json()["data"]
        assert await left(s) == {"A": (0, 0), "B": (3, 0), "X": (2, 0)}
        line = {"product_id": str(s.product.id), "product_name": s.product.name, "unit_price": 100}
        body = {"reason": "typed wrong", "items": [{**line, "quantity": 4, "line_total": 400}, {**line, "quantity": 6, "line_total": 600}]}
        res = await c.post(f"{ORDERS}/{sale['id']}/correct", json=body)
        assert res.status_code == 200, res.text
        assert await left(s) == {"A": (0, 0), "B": (0, 0), "X": (2, 0)} and await stock(s) == 2


@pytest.mark.db
async def test_a_customer_return_goes_back_to_its_batch(pharmacy):
    s = pharmacy
    await shelf(s, ("A", 2, 30), ("B", 5, 300))
    async with s.client(s.owner) as c:
        sale = (await c.post(ORDERS, json=cart(s, 4))).json()["data"]
        body = {"order_id": sale["id"], "return_date": str(s.today), "reason": "Not needed", "status": "Approved",
                "items": [{"order_item_id": sale["items"][0]["id"], "product_id": str(s.product.id), "product_name": s.product.name, "quantity": 3, "refund_per_unit": 100,
                           "line_refund": 300}]}
        res = await c.post(f"{API}/sales/returns", json=body)
        assert res.status_code == 201, res.text
    assert await left(s) == {"A": (1, 0), "B": (5, 0)} and await stock(s) == 6


@pytest.mark.db
async def test_variants_are_sold_by_batch_too(pharmacy):
    s = pharmacy
    syrup = Product(tenant_id=s.tenant.id, name="Syrup", price=100, cost=50, stock=0, has_variants=True, tracks_expiry=True)
    s.db.add(syrup)
    await s.db.flush()
    small = ProductVariant(product_id=syrup.id, attributes={"Size": "60 ml"}, price=100, cost=50, stock=0)
    s.db.add(small)
    await s.db.flush()
    await shelf(s, ("V1", 3, 10), ("V0", 3, -10), product=syrup, variant=small)
    line = {"product_id": str(syrup.id), "variant_id": str(small.id), "product_name": "Syrup"}
    async with s.client(s.owner) as c:
        seen = next(p for p in (await c.get(f"{INV}/products?for_sale=true")).json()["data"]["items"] if p["id"] == str(syrup.id))
        assert seen["variants"][0]["stock"] == 3
        await refused(s, lambda: c.post(ORDERS, json=cart(s, 4, **line)))
        assert (await c.post(ORDERS, json=cart(s, 2, **line))).status_code == 201
    assert await left(s) == {"V0": (3, 0), "V1": (1, 0)}


@pytest.mark.db
async def test_other_businesses_sell_as_before(db, monkeypatch):
    s = await _shop(db, monkeypatch, "Retail")
    try:
        s.product.stock = 5
        await shelf(s, ("OLD", 5, -1))
        async with s.client(s.owner) as c:
            assert (await c.post(ORDERS, json=cart(s, 8))).status_code == 201
            for path in ("", "/summary", "/suppliers", "/expiry-report", f"/product/{s.product.id}", f"/{(await held(s))['OLD'].id}"):
                assert (await c.get(LOTS + path)).status_code == 403, path
            assert (await c.post(f"{LOTS}/{(await held(s))['OLD'].id}/quarantine", json={"reason": "expired"})).status_code == 403
        assert await left(s) == {"OLD": (5, 0)}
    finally:
        app.dependency_overrides.clear()


# ── Other ways stock goes down, comes back and moves ─────────────────────────

@pytest.mark.db
async def test_stock_corrections_take_loose_stock_then_the_earliest_batch(pharmacy):
    s = pharmacy
    await shelf(s, ("A", 5, 30), ("OLD", 4, -3), loose=2)
    url = f"{INV}/products/{s.product.id}/restock"
    async with s.client(s.owner) as c:
        assert (await c.post(url, json={"qty": 9, "mode": "adjust"})).status_code == 200  # 11 -> 9: the loose ones
        assert await left(s) == {"A": (5, 0), "OLD": (4, 0)}
        res = await c.post(f"{INV}/stock-adjustments", json={"product_id": str(s.product.id), "direction": "decrease", "quantity": 3, "reason": "expired"})
        assert res.status_code in (200, 201), res.text
        assert await left(s) == {"A": (5, 0), "OLD": (1, 0)}
        assert (await c.post(url, json={"qty": 0, "mode": "adjust"})).status_code == 200
    assert await left(s) == {"A": (0, 0), "OLD": (0, 0)}


@pytest.mark.db
async def test_a_supplier_return_takes_that_purchases_batch_and_cancelling_brings_it_back(pharmacy):
    s = pharmacy
    first, second = await order(s, quantity=10), await order(s, quantity=10)
    assert (await receive(s, first, 10, [lot(s, "P-1", 10, days=30)])).status_code == 200
    assert (await receive(s, second, 10, [lot(s, "P-2", 10, days=300)])).status_code == 200
    async with s.client(s.owner) as c:
        res = await c.post(f"{API}/procurement/purchase-returns", json={"purchase_order_id": str(second.id), "product_id": str(s.product.id), "product_name": s.product.name,
                                                                        "quantity": 4, "reason": "Damaged boxes", "client_reference": uuid.uuid4().hex})
        assert res.status_code in (200, 201), res.text
        assert await left(s) == {"P-1": (10, 0), "P-2": (6, 0)}
        assert (await c.delete(f"{API}/procurement/purchase-returns/{res.json()['data']['id']}")).status_code == 200
    assert await left(s) == {"P-1": (10, 0), "P-2": (10, 0)} and await stock(s) == 20


async def two_branches(s):
    """Main and Remera, each with its warehouse; the stock starts in Main's."""
    remera = Branch(tenant_id=s.tenant.id, name="Remera")
    s.db.add(remera)
    await s.db.flush()
    async with s.client(s.owner) as c:
        res = await c.post(f"{INV}/warehouses", json={"name": "Extra", "code": "WH-9", "branch_id": str(s.branch.id)})
        assert res.status_code == 201, res.text
    places = (await s.db.execute(select(Warehouse).where(Warehouse.tenant_id == s.tenant.id))).unique().scalars().all()
    return remera, next(w for w in places if w.is_default), next(w for w in places if w.branch_id == remera.id)


@pytest.mark.db
async def test_a_transfer_takes_its_batches_along(pharmacy):
    s = pharmacy
    await shelf(s, ("A", 5, 30), ("B", 5, 300), ("OLD", 2, -3))
    remera, main_store, remera_store = await two_branches(s)
    body = {"from_warehouse_id": str(main_store.id), "to_warehouse_id": str(remera_store.id),
            "items": [{"product_id": str(s.product.id), "product_name": s.product.name, "quantity": 7}]}

    async def by_branch():
        rows = (await s.db.execute(select(InventoryBatch).where(InventoryBatch.tenant_id == s.tenant.id).execution_options(populate_existing=True))).unique().scalars().all()
        return {("Remera" if b.branch_id == remera.id else "Main", b.batch_number): float(b.quantity_remaining) for b in rows}

    start = {("Main", "A"): 5, ("Main", "B"): 5, ("Main", "OLD"): 2}
    async with s.client(s.owner) as c:
        one = (await c.post(f"{INV}/transfers", json=body)).json()["data"]
        assert (await c.patch(f"{INV}/transfers/{one['id']}", json={"status": "in_transit"})).status_code == 200
        assert await by_branch() == {("Main", "A"): 0, ("Main", "B"): 3, ("Main", "OLD"): 2}
        assert (await c.patch(f"{INV}/transfers/{one['id']}", json={"status": "cancelled"})).status_code == 200
        assert await by_branch() == start
        two = (await c.post(f"{INV}/transfers", json=body)).json()["data"]
        sent = (await s.db.execute(select(StockTransferItem.id).where(StockTransferItem.transfer_id == uuid.UUID(two["id"])))).scalar_one()
        res = await c.patch(f"{INV}/transfers/{two['id']}", json={"status": "completed", "discrepancy_reason": "One box broke",
                                                                  "received": [{"item_id": str(sent), "received_qty": 6}]})
        assert res.status_code == 200, res.text
        assert await by_branch() == {**start, ("Main", "A"): 0, ("Main", "B"): 3, ("Remera", "A"): 5, ("Remera", "B"): 1}
        # Remera sells its own batch only, and Main its own
        there = {"X-Branch-Id": str(remera.id)}
        sale = await c.post(ORDERS, json={**cart(s, 2), "branch_id": str(remera.id)}, headers=there)
        assert sale.status_code == 201, sale.text
        assert (await by_branch())[("Remera", "A")] == 3
        assert [r["batch_number"] for r in (await c.get(LOTS, headers=there)).json()["data"]["items"]] == ["A", "B"]
        only_remera = await person(s, "Stock keeper", "stock:read", "stock:update", "items:read", branch=remera)
        main_b = next(b for b in (await s.db.execute(select(InventoryBatch).where(InventoryBatch.tenant_id == s.tenant.id, InventoryBatch.branch_id == s.branch.id))
                                  ).unique().scalars() if b.batch_number == "B")
    async with s.client(only_remera) as c:
        assert (await c.get(f"{LOTS}/{main_b.id}", headers=there)).status_code == 404
        assert (await c.post(f"{LOTS}/{main_b.id}/quarantine", json={"reason": "damaged"}, headers=there)).status_code == 404
        assert (await c.get(LOTS, headers={"X-Branch-Id": str(s.branch.id)})).status_code == 403


@pytest.mark.db
async def test_counting_a_warehouse_down_takes_from_that_branchs_batches(pharmacy):
    s = pharmacy
    await shelf(s, ("A", 5, 30), ("B", 5, 300))
    _, main_store, _ = await two_branches(s)
    async with s.client(s.owner) as c:
        res = await c.post(f"{INV}/stock-counts", json={"warehouse_id": str(main_store.id), "lines": [{"product_id": str(s.product.id), "counted_quantity": 7}]})
        assert res.status_code in (200, 201), res.text
        if res.json()["data"]["status"] == "Submitted":
            assert (await c.post(f"{INV}/stock-counts/{res.json()['data']['id']}/approve", json={})).status_code == 200
    assert await stock(s) == 7 and await left(s) == {"A": (2, 0), "B": (5, 0)}


# ── Quarantine and disposal ──────────────────────────────────────────────────

@pytest.mark.db
async def test_quarantine_takes_stock_off_the_shelf_and_a_manager_can_return_it(pharmacy):
    s = pharmacy
    await shelf(s, ("A", 10, 200))
    one = f"{LOTS}/{(await held(s))['A'].id}"
    before = await balance(s, "1200")
    async with s.client(s.owner) as c:
        assert (await c.post(f"{one}/quarantine", json={"reason": "expired"})).status_code == 422  # it has not expired
        assert (await c.post(f"{one}/quarantine", json={"reason": "other"})).status_code == 422
        res = await c.post(f"{one}/quarantine", json={"reason": "damaged", "quantity": 11})
        assert res.status_code == 422 and "quantity" in res.json()["field_errors"], res.text
        res = await c.post(f"{one}/quarantine", json={"reason": "damaged", "quantity": 4, "note": "Wet box"})
        assert res.status_code == 200, res.text
        got = res.json()["data"]
        assert (got["remaining"], got["on_hold"], got["state"], got["hold_reason_label"]) == (6, 4, "active", "Damaged")
        assert await stock(s) == 6
        assert (await balance(s, "1200") - before, await balance(s, "1230")) == (-200, 200)
        await refused(s, lambda: c.post(ORDERS, json=cart(s, 7)))
        res = await c.post(f"{one}/release", json={"note": "Checked, only the carton was wet"})
        assert res.status_code == 200 and res.json()["data"]["on_hold"] == 0, res.text
    assert await stock(s) == 10 and await left(s) == {"A": (10, 0)}
    assert (await balance(s, "1200") - before, await balance(s, "1230")) == (0, 0)


@pytest.mark.db
async def test_disposal_waits_for_a_manager_and_is_recorded_with_who_and_when(pharmacy):
    s = pharmacy
    await shelf(s, ("OLD", 10, -5))
    keeper = await person(s, "Stock keeper", "stock:read", "stock:update", "items:read")
    manager = await person(s, "Inventory Manager", "stock:read", "stock:approve", "items:read")
    cashier = await person(s, "Cashier", "pos:create", "orders:create", "orders:read", "items:read")
    one = f"{LOTS}/{(await held(s))['OLD'].id}"
    async with s.client(cashier) as c:
        assert (await c.post(f"{one}/quarantine", json={"reason": "expired"})).status_code == 403
        assert (await c.get(LOTS)).status_code == 403
    async with s.client(keeper) as c:
        ask = {"method": "destroyed", "note": "Burnt at the district hospital"}
        assert (await c.post(f"{one}/disposal", json=ask)).status_code == 409  # quarantine first
        assert (await c.post(f"{one}/quarantine", json={"reason": "expired"})).status_code == 200
        res = await c.post(f"{one}/disposal", json=ask)
        assert res.status_code == 200 and res.json()["message"] == "Sent for approval" and res.json()["data"]["disposal_requested_by"] == "Stock keeper", res.text
        assert res.json()["data"]["unit_cost"] is None and res.json()["data"]["cost_value"] is None  # no right to see costs
        for action in ("disposal/approve", "disposal/refuse", "release"):
            assert (await c.post(f"{one}/{action}", json={"note": "ok then"})).status_code == 403, action
        assert (await c.post(f"{one}/disposal", json=ask)).status_code == 409
    assert await balance(s, "5800") == 0
    async with s.client(manager) as c:
        assert (await c.get(f"{LOTS}/summary")).json()["data"]["disposal"]["batches"] == 1
        assert (await c.post(f"{one}/disposal/refuse", json={})).status_code == 422
        assert (await c.post(f"{one}/disposal/refuse", json={"note": "Send the form first"})).status_code == 200
        assert (await c.post(f"{one}/release", json={"note": "back please"})).status_code == 409  # expired never goes back
    async with s.client(keeper) as c:
        assert (await c.post(f"{one}/disposal", json=ask)).status_code == 200
    async with s.client(manager) as c:
        res = await c.post(f"{one}/disposal/approve", json={})
        assert res.status_code == 200, res.text
        got = res.json()["data"]
        assert (got["state"], got["disposed"], got["disposal_requested_at"]) == ("finished", 10, None)
        assert [(m["kind"], m["by"]) for m in got["movements"]] == [
            ("dispose", "Inventory Manager"), ("dispose_request", "Stock keeper"), ("dispose_refused", "Inventory Manager"), ("dispose_request", "Stock keeper"),
            ("hold", "Stock keeper")]
        assert (await c.post(f"{one}/disposal/approve", json={})).status_code == 409
    assert (await balance(s, "5800"), await balance(s, "1230")) == (500, 0) and await stock(s) == 0


# ── The pages' figures, the report and the alerts ────────────────────────────

@pytest.mark.db
async def test_the_list_filters_and_the_figures_agree(pharmacy):
    s = pharmacy
    await shelf(s, ("W30", 1, 30), ("W31", 2, 31), ("W90", 3, 90), ("FAR", 4, 91), ("OLD", 5, -1), ("BAD", 6, 50), loose=7)
    batches = await held(s)
    async with s.client(s.owner) as c:
        assert (await c.post(f"{LOTS}/{batches['BAD'].id}/quarantine", json={"reason": "damaged"})).status_code == 200

        async def numbers(**query):
            res = await c.get(LOTS, params=query)
            assert res.status_code == 200, res.text
            return [r["batch_number"] for r in res.json()["data"]["items"]]

        assert await numbers() == ["OLD", "W30", "W31", "BAD", "W90", "FAR"]
        assert await numbers(window="30") == ["W30"] and await numbers(window="60", status="active") == ["W31"] and await numbers(window="90") == ["W90"]
        assert await numbers(window="watch") == ["OLD", "W30", "W31", "BAD", "W90"] and await numbers(status="expired") == ["OLD"]
        assert await numbers(status="quarantined") == ["BAD"] and await numbers(search="w3") == ["W30", "W31"] and await numbers(search="%") == []
        assert await numbers(page=2, page_size=4) == ["W90", "FAR"]
        assert await numbers(supplier_id=str(uuid.uuid4())) == []
        got = (await c.get(f"{LOTS}/summary")).json()["data"]
        assert {k: (v["batches"], v["cost_value"]) for k, v in got.items() if k != "medicines"} == {
            "active": (4, 500), "near": (3, 300), "within_30": (1, 50), "within_60": (1, 100), "within_90": (1, 150), "expired": (1, 250), "quarantined": (1, 300),
            "past": (1, 250), "hold_expired": (0, 0), "hold_damaged": (1, 300), "disposal": (0, 0)}
        assert got["medicines"] == 1
        one = (await c.get(f"{LOTS}/product/{s.product.id}")).json()["data"]
        assert (one["on_hand"], one["sellable"], one["expired"], one["quarantined"], one["no_batch"], one["nearest_days"]) == (22, 17, 5, 6, 7, 30)
        report = await c.get(f"{LOTS}/expiry-report")
        assert report.status_code == 200 and report.content[:4] == b"%PDF", report.text[:200]


@pytest.mark.db
async def test_expired_and_expiring_batches_are_announced_once(pharmacy, monkeypatch):
    s = pharmacy
    await shelf(s, ("OLD", 1, -1), ("SOON", 1, 10), ("FAR", 1, 200))

    async def told():
        return sorted((await s.db.execute(select(UserNotification.kind).where(UserNotification.tenant_id == s.tenant.id, UserNotification.user_id == s.owner.id))).scalars().all())

    for _ in range(2):
        assert await check_expiry(s.db, s.tenant.id)
        assert await told() == ["inventory.expired", "inventory.expiring"]
    s.tenant.industry = "Retail"
    await s.db.flush()
    assert await check_expiry(s.db, s.tenant.id) == 0
    async with s.client(s.owner) as c:
        events = {e["event"] for e in (await c.get(f"{API}/notifications/admin")).json()["data"]["events"]}
    assert "inventory.low_stock" in events and "inventory.expired" not in events


@pytest.mark.db
async def test_correcting_an_expiry_date_is_written_down_and_tracking_stops_only_when_nothing_is_wrong(pharmacy):
    s = pharmacy
    await shelf(s, ("OLD", 5, -1))
    batch = (await held(s))["OLD"].id
    async with s.client(s.owner) as c:
        url = f"{INV}/products/{s.product.id}"
        off = await refused(s, lambda: c.patch(url, json={"tracks_expiry": False}))
        assert off.status_code == 409 and "tracks_expiry" in off.json()["field_errors"], off.text
        res = await c.patch(f"{INV}/batches/{batch}", json={"expiry_date": str(s.today + timedelta(days=9))})
        assert res.status_code == 200, res.text
        assert (await s.db.execute(select(BatchEvent.kind).where(BatchEvent.batch_id == batch))).scalars().all() == ["date_change"]
        off = await c.patch(f"{INV}/products/{s.product.id}", json={"tracks_expiry": False})
        assert off.status_code == 200, off.text
    assert await left(s) == {"OLD": (0, 0)} and await stock(s) == 5


@pytest.mark.db
async def test_the_medicine_page_says_how_it_sold_and_how_long_it_lasts(pharmacy):
    s = pharmacy
    await shelf(s, ("A", 30, 100), ("OLD", 5, -1))
    async with s.client(s.owner) as c:
        async def month():
            return (await c.get(f"{LOTS}/product/{s.product.id}")).json()["data"]["last_30"]
        assert await month() == {"sold": 0, "received": 0, "daily": 0, "days_of_stock": None, "last_purchase": None, "price_change": None}
        sold = await c.post(ORDERS, json=cart(s, 6))
        assert sold.status_code == 201, sold.text
        got = await month()
        assert (got["sold"], got["daily"], got["days_of_stock"]) == (6, 0.2, 120)  # 24 can be sold: the 5 expired don't count


@pytest.mark.db
async def test_the_medicine_page_compares_the_last_purchase_price_with_the_one_before(pharmacy):
    s = pharmacy
    first, second = await order(s, quantity=10, cost=500), await order(s, quantity=10, cost=530)
    async with s.client(s.owner) as c:
        async def month():
            return (await c.get(f"{LOTS}/product/{s.product.id}")).json()["data"]["last_30"]
        assert (await receive(s, first, 10, [lot(s, "P-1", 10, days=30)])).status_code == 200
        assert (await month())["price_change"] is None  # nothing to compare with yet
        await s.db.execute(update(GoodsReceipt).where(GoodsReceipt.purchase_order_id == first.id).values(received_at=GoodsReceipt.received_at - timedelta(days=40)))
        assert (await receive(s, second, 10, [lot(s, "P-2", 10, days=300)])).status_code == 200
        got = await month()
    assert got["last_purchase"]["unit_cost"] == 530 and got["price_change"]["percent"] == 6


@pytest.mark.db
async def test_the_till_is_told_which_batches_the_sale_will_take(pharmacy):
    s = pharmacy
    await shelf(s, ("LATE", 5, 300), ("OLD", 4, -1), ("SOON", 2, 20))
    cashier = await person(s, "Cashier", "pos:create", "orders:create", "orders:read", "items:read")
    async with s.client(cashier) as c:
        async def told():
            res = await c.get(f"{LOTS}/till", params={"product_id": [str(s.product.id)]})
            assert res.status_code == 200, res.text
            return [(b["batch_number"], b["remaining"], b["days_left"]) for b in res.json()["data"]]
        assert await told() == [("SOON", 2, 20), ("LATE", 5, 300)]  # never the expired one
        assert (await c.post(ORDERS, json=cart(s, 3))).status_code == 201
        assert await told() == [("LATE", 4, 300)]  # and the sale took them in that order
