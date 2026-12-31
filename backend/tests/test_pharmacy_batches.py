"""A pharmacy receives medicine with its batch number and expiry date, on every way stock comes in; other businesses don't."""
import uuid
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.main import app
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.supplier import Supplier
from app.modules.inventory.service import lots
from app.modules.manufacturing.models.quality import BatchEvent
from app.modules.procurement.models import PurchaseItem, PurchaseOrder
from app.modules.tenants.models import Branch
from app.modules.tenants.models.feature import TenantFeatureRestriction
from tests.test_sales_team import API, team

INV = f"{API}/inventory"


async def _shop(db, monkeypatch, industry):
    tenant, ann, _ben, owner, client, _sale = await team(db, monkeypatch)
    tenant.industry = industry
    product = (await db.execute(select(Product).where(Product.tenant_id == tenant.id))).scalar_one()
    product.stock, product.tracks_expiry = 0, industry == "Pharmacy"
    supplier = Supplier(tenant_id=tenant.id, name="Depot")
    db.add(supplier)
    await db.flush()
    return SimpleNamespace(db=db, tenant=tenant, owner=owner, ann=ann, client=client, product=product, supplier=supplier,
                           branch=(await db.execute(select(Branch).where(Branch.tenant_id == tenant.id))).scalar_one(),
                           today=await lots.business_today(db, tenant.id))


@pytest.fixture
async def pharmacy(db, monkeypatch):
    yield await _shop(db, monkeypatch, "Pharmacy")
    app.dependency_overrides.clear()


def lot(s, number="B-1", quantity=10, days=400, **extra):
    return {"batch_number": number, "expiry_date": str(s.today + timedelta(days=days)), "quantity": quantity, **extra}


async def order(s, quantity=10, factor=1, cost=600, status="Approved"):
    purchase = PurchaseOrder(tenant_id=s.tenant.id, reference=f"PO-{uuid.uuid4().hex[:8]}", status=status, supplier_id=s.supplier.id, branch_id=s.branch.id,
                             created_by=s.owner.id,                             subtotal=cost * quantity, total=cost * quantity)
    purchase.items = [PurchaseItem(product_id=s.product.id, product_name=s.product.name, unit_cost=cost, quantity=quantity, stock_factor=factor,
                                        line_total=cost * quantity)]
    s.db.add(purchase)
    await s.db.flush()
    return purchase


async def receive(s, purchase, quantity, batches=None, **extra):
    line = {"purchase_item_id": str(purchase.items[0].id), "quantity": str(quantity), **({} if batches is None else {"batches": batches})}
    async with s.client(s.owner) as c:
        return await c.post(f"{API}/procurement/purchase-orders/{purchase.id}/receipts", json={"client_reference": uuid.uuid4().hex, "lines": [line], **extra})


async def held(s):
    rows = (await s.db.execute(select(InventoryBatch).where(InventoryBatch.tenant_id == s.tenant.id).order_by(InventoryBatch.batch_number)
                               .execution_options(populate_existing=True))).unique().scalars().all()
    return {b.batch_number: b for b in rows}


async def stock(s):
    return (await s.db.execute(select(Product.stock).where(Product.id == s.product.id))).scalar_one()


@pytest.mark.db
async def test_a_delivery_with_two_batches_creates_both_in_base_units(pharmacy):
    s = pharmacy
    purchase = await order(s, quantity=10, factor=6, cost=600)
    async with s.client(s.owner) as c:
        assert (await c.get(f"{API}/procurement/purchase-orders/{purchase.id}")).json()["data"]["items"][0]["needs_batch"] is True
    res = await receive(s, purchase, 5, [lot(s, "A-1", 3), lot(s, "A-2", 2, days=60)])
    assert res.status_code == 200, res.text
    got = await held(s)
    assert {n: (D(str(b.quantity_remaining)), D(str(b.unit_cost)), b.supplier_id, b.purchase_order_id, b.status) for n, b in got.items()} == {
        "A-1": (18, 100, s.supplier.id, purchase.id, "released"), "A-2": (12, 100, s.supplier.id, purchase.id, "released")}
    assert all(b.branch_id is not None and b.is_lot for b in got.values())
    assert await stock(s) == 30
    assert (await s.db.execute(select(func.count()).select_from(BatchEvent).where(BatchEvent.tenant_id == s.tenant.id, BatchEvent.kind == "receive",
                                                                                 BatchEvent.reference_type == "goods_receipt"))).scalar_one() == 2


@pytest.mark.db
@pytest.mark.parametrize(("batches", "field", "words"), [
    (lambda s: None, "lines.0.batches", "Enter the batch number and expiry date"),
    (lambda s: [], "lines.0.batches", "Enter the batch number and expiry date"),
    (lambda s: [lot(s, quantity=5, days=-1)], "lines.0.batches.0.expiry_date", "already expired"),
    (lambda s: [lot(s, quantity=4)], "lines.0.batches", "add up to 4, but 5"),
    (lambda s: [lot(s, "X", 2), lot(s, "x", 3)], "lines.0.batches.1.batch_number", "entered twice"),
    (lambda s: [lot(s, " ", 5)], "lines.0.batches.0.batch_number", "batch number"),
    (lambda s: [{"batch_number": "X", "quantity": 5}], "lines.0.batches.0.expiry_date", ""),
    (lambda s: [lot(s, quantity=5, manufactured_date=str(s.today + timedelta(days=900)))], "lines.0.batches.0.manufactured_date", "after it expires"),
])
async def test_nothing_is_received_without_valid_batches(pharmacy, batches, field, words):
    s = pharmacy
    purchase = await order(s)
    res = await receive(s, purchase, 5, batches(s))
    assert res.status_code == 422, res.text
    body = res.json()
    assert field in body["field_errors"], body
    assert words in body["field_errors"][field][0]
    assert await stock(s) == 0 and await held(s) == {}


@pytest.mark.db
async def test_medicine_expiring_today_is_still_accepted(pharmacy):
    res = await receive(pharmacy, await order(pharmacy), 5, [lot(pharmacy, quantity=5, days=0)])
    assert res.status_code == 200, res.text


@pytest.mark.db
async def test_the_same_batch_again_adds_up_and_another_expiry_date_is_refused(pharmacy):
    s = pharmacy
    assert (await receive(s, await order(s, cost=100), 10, [lot(s, "LOT-9", 10)])).status_code == 200
    assert (await receive(s, await order(s, cost=200), 10, [lot(s, "lot-9", 10)])).status_code == 200
    got = await held(s)
    assert list(got) == ["LOT-9"] and got["LOT-9"].quantity_remaining == 20 and got["LOT-9"].unit_cost == 150
    res = await receive(s, await order(s), 10, [lot(s, "LOT-9", 10, days=30)])
    assert res.status_code == 409 and "lines.0.batches.0.expiry_date" in res.json()["field_errors"], res.text
    assert await stock(s) == 20


@pytest.mark.db
async def test_one_press_receiving_sends_the_person_to_enter_the_batches(pharmacy):
    s = pharmacy
    purchase = await order(s, status="Approved")
    async with s.client(s.owner) as c:
        res = await c.post(f"{API}/procurement/purchase-orders/{purchase.id}/receive")
    assert res.status_code == 422 and "choose Receive" in res.json()["message"], res.text
    assert await stock(s) == 0


@pytest.mark.db
async def test_restock_opening_stock_and_warehouse_deliveries_ask_for_the_batch_too(pharmacy):
    s = pharmacy
    async with s.client(s.owner) as c:
        url = f"{INV}/products/{s.product.id}/restock"
        assert (await c.post(url, json={"qty": 5, "mode": "restock"})).status_code == 422
        assert (await c.post(url, json={"qty": 5, "mode": "restock", "batches": [lot(s, "R-1", 5)]})).status_code == 200
        made = await c.post(f"{INV}/products", json={"name": "Syrup", "price": 500, "cost": 300, "stock": 8})
        assert made.status_code == 422 and "batches" in made.json()["field_errors"], made.text
        made = await c.post(f"{INV}/products", json={"name": "Syrup", "price": 500, "cost": 300, "stock": 8, "batches": [lot(s, "S-1", 8)]})
        assert made.status_code == 201 and made.json()["data"]["tracks_expiry"] is True, made.text
        # counting stock down (or up) needs no batch
        assert (await c.post(url, json={"qty": 3, "mode": "adjust"})).status_code == 200
        place = await c.post(f"{INV}/warehouses", json={"name": "Store room", "code": "WH-9"})
        assert place.status_code == 201, place.text
        url = f"{INV}/warehouses/{place.json()['data']['id']}/receive"
        line = {"product_id": str(s.product.id), "quantity": 4}
        res = await c.post(url, json={"lines": [line]})
        assert res.status_code == 422 and "lines.0.batches" in res.json()["field_errors"], res.text
        res = await c.post(url, json={"lines": [{**line, "batches": [lot(s, "W-1", 4)]}]})
        assert res.status_code == 201, res.text
    got = await held(s)
    assert {n: b.source for n, b in got.items()} == {"R-1": "restock", "S-1": "opening", "W-1": "receipt"}


@pytest.mark.db
async def test_an_import_carries_the_batch_and_names_a_missing_expiry_date(pharmacy):
    s = pharmacy
    row = {"price": 500, "cost": 300, "stock": 8}
    async with s.client(s.owner) as c:
        res = await c.post(f"{INV}/products/bulk", json={"items": [
            {**row, "name": "Old box", "batch_number": "I-1", "expiry_date": str(s.today - timedelta(days=5))},
            {**row, "name": "Same number", "batch_number": "I-1", "expiry_date": str(s.today + timedelta(days=500))},
            {**row, "name": "No date", "batch_number": "I-2"}]})
    data = res.json()["data"]
    assert data["created"] == 2 and len(data["errors"]) == 1 and "expiry date" in data["errors"][0], res.text


@pytest.mark.db
async def test_stock_already_here_can_be_given_its_batch_but_never_more_than_there_is(pharmacy):
    s = pharmacy
    s.product.stock = 10
    await s.db.flush()
    body = {"product_id": str(s.product.id), "batch_number": "OLD-1", "expiry_date": str(s.today + timedelta(days=20))}
    async with s.client(s.owner) as c:
        assert (await c.post(f"{INV}/batches", json={**body, "quantity": 11})).status_code == 422
        made = await c.post(f"{INV}/batches", json={**body, "quantity": 7})
        assert made.status_code == 201, made.text
        assert (await c.post(f"{INV}/batches", json={**body, "batch_number": "OLD-2", "quantity": 4})).status_code == 422
        one = f"{INV}/batches/{made.json()['data']['id']}"
        assert (await c.patch(one, json={"quantity_remaining": 1})).status_code in (405, 422)
        assert (await c.delete(one)).status_code == 409
        assert (await c.post(f"{one}/void", json={"reason": "typo"})).status_code == 409
    assert await stock(s) == 10


@pytest.mark.db
async def test_a_product_can_be_switched_off_and_then_needs_no_batch(pharmacy):
    s = pharmacy
    async with s.client(s.owner) as c:
        res = await c.patch(f"{INV}/products/{s.product.id}", json={"tracks_expiry": False})
        if res.status_code == 405:
            res = await c.put(f"{INV}/products/{s.product.id}", json={"tracks_expiry": False})
        assert res.status_code == 200 and res.json()["data"]["tracks_expiry"] is False, res.text
        assert (await c.post(f"{INV}/products/{s.product.id}/restock", json={"qty": 5, "mode": "restock"})).status_code == 200
    assert await held(s) == {}


@pytest.mark.db
async def test_other_businesses_and_a_pharmacy_switched_off_by_pesaa_work_as_before(db, monkeypatch):
    s = await _shop(db, monkeypatch, "Retail")
    try:
        async with s.client(s.owner) as c:
            assert (await c.get(f"{API}/me/entitlements")).json()["data"]["features"]["batch_expiry"] is False
            made = await c.post(f"{INV}/products", json={"name": "Rice", "price": 500, "cost": 300, "stock": 8, "tracks_expiry": True})
            assert made.status_code == 201 and made.json()["data"]["tracks_expiry"] is False, made.text
            s.tenant.industry = "Pharmacy"
            await db.flush()
            assert (await c.get(f"{API}/me/entitlements")).json()["data"]["features"]["batch_expiry"] is True
            db.add(TenantFeatureRestriction(tenant_id=s.tenant.id, feature_key=lots.PART))
            s.product.tracks_expiry = True
            await db.flush()
            assert (await c.get(f"{API}/me/entitlements")).json()["data"]["features"]["batch_expiry"] is False
        assert (await receive(s, await order(s), 5)).status_code == 200
        assert await held(s) == {}
    finally:
        app.dependency_overrides.clear()
