"""Retail and wholesale on one catalogue and one stock, priced on the server (real database, rolled back)."""
import uuid

import pytest

from app.core.exceptions import ValidationError
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.variant import ProductVariant
from app.modules.sales.models.customer import Customer
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import order as order_service
from tests.test_branch_pricing import setup

pytestmark = pytest.mark.db


def sale(product, qty, price, channel="retail", customer=None, variant=None):
    return OrderCreate(status="Completed", amount_paid=price * qty, payment_method="cash", sales_channel=channel, customer_id=customer.id if customer else None,
                       items=[OrderItemCreate(product_id=product.id, variant_id=variant.id if variant else None, product_name=product.name, unit_price=price, quantity=qty)])


async def world(db, wholesale=True):
    s = await setup(db)
    s.t.wholesale = wholesale  # Pesaa's per-business switch; off by default
    eggs = Product(tenant_id=s.t.id, name="QA-Eggs tray", sku=f"QA-E-{uuid.uuid4().hex[:6]}", price=4500, cost=3000, stock=200,
                   wholesale_price=4000, wholesale_min_qty=10)
    shop = Customer(tenant_id=s.t.id, name="QA-Shop", customer_type="wholesale")
    walkin = Customer(tenant_id=s.t.id, name="QA-Walk", customer_type="individual")
    db.add_all([eggs, shop, walkin])
    await db.flush()
    return s, eggs, shop, walkin


async def test_both_channels_share_one_stock_and_each_has_its_price(db):
    s, eggs, shop, _ = await world(db)
    retail = await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 5, 4500), active_branch_id=s.kigali.id)
    whole = await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 20, 1, "wholesale", shop).model_copy(update={"amount_paid": 80000}), active_branch_id=s.kigali.id)  # the screen's 1 is ignored
    assert (retail.sales_channel, float(retail.items[0].unit_price)) == ("retail", 4500)
    assert (whole.sales_channel, float(whole.items[0].unit_price), float(whole.total)) == ("wholesale", 4000, 80000)
    await db.refresh(eggs)
    assert float(eggs.stock) == 175  # 200 − 5 − 20: one physical stock


async def test_wholesale_only_changes_the_price(db):
    s, eggs, shop, walkin = await world(db)
    # Any customer, of any type, or none at all, may buy at wholesale.
    for who in (None, walkin, shop):
        done = await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 10, 1, "wholesale", who).model_copy(update={"amount_paid": 40000}), active_branch_id=s.kigali.id)
        assert float(done.items[0].unit_price) == 4000
    # The minimum quantity still applies to the wholesale price: below it the line sells at its retail price.
    below = await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 9, 4000, "wholesale", shop).model_copy(update={"amount_paid": 40500}),
                                             active_branch_id=s.kigali.id)
    assert float(below.items[0].unit_price) == 4500
    # A product with no wholesale price sells at its retail price.
    done = await order_service.create_order(db, s.t.id, s.owner.id, sale(s.paper, 2, 5000, "wholesale", shop), active_branch_id=s.kigali.id)
    assert float(done.items[0].unit_price) == 5000


async def test_wholesale_is_refused_until_pesaa_switches_it_on(db):
    s, eggs, shop, _ = await world(db, wholesale=False)
    with pytest.raises(ValidationError, match="Wholesale isn't switched on"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 20, 4000, "wholesale", shop).model_copy(update={"amount_paid": 80000}), active_branch_id=s.kigali.id)
    # Retail still sells as always.
    await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 1, 4500), active_branch_id=s.kigali.id)


async def test_a_variant_wholesale_price_wins_over_the_product_one(db):
    s, eggs, shop, _ = await world(db)
    eggs.has_variants = True
    crate = ProductVariant(product_id=eggs.id, sku=f"QA-C-{uuid.uuid4().hex[:6]}", attributes={"Pack": "Crate"}, price=13000, cost=9000, stock=50,
                           wholesale_price=12000, wholesale_min_qty=2)
    db.add(crate)
    await db.flush()
    done = await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 3, 13000, "wholesale", shop, crate), active_branch_id=s.kigali.id)
    assert float(done.items[0].unit_price) == 12000


async def test_the_sales_report_splits_retail_and_wholesale(db):
    from app.modules.reporting.service.breakdowns import sales_breakdown
    from tests.test_request_lifecycle import fresh
    s, eggs, shop, _ = await world(db)
    await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 5, 4500), active_branch_id=s.kigali.id)
    await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 20, 4000, "wholesale", shop).model_copy(update={"amount_paid": 80000}), active_branch_id=s.kigali.id)
    report = await sales_breakdown(db, await fresh(db, s.owner), None, None, None, "channel")
    by = {r["name"]: (r["orders"], r["quantity"], r["sales"]) for r in report["rows"]}
    assert by == {"Retail": (1, 5.0, 22500.0), "Wholesale": (1, 20.0, 80000.0)}


async def test_each_branch_can_have_its_own_wholesale_price(db):
    from decimal import Decimal as D

    from app.modules.inventory.schemas.branch_pricing import BranchSettingIn, BulkPriceChange
    from app.modules.inventory.service import branch_pricing
    s, eggs, shop, _ = await world(db)
    view = await branch_pricing.set_product_branches(db, s.owner, eggs.id, [BranchSettingIn(branch_id=s.huye.id, wholesale_price=D(3800))])
    huye = next(b for b in view["branches"] if b["branch_id"] == str(s.huye.id))
    assert (huye["wholesale_price"], huye["effective_wholesale"], huye["price"]) == (3800, 3800, None)
    # A retail-only change leaves the wholesale price alone.
    await branch_pricing.set_product_branches(db, s.owner, eggs.id, [BranchSettingIn(branch_id=s.huye.id, price=D(4700))])
    huye = next(b for b in (await branch_pricing.product_branches(db, s.owner, eggs.id))["branches"] if b["branch_id"] == str(s.huye.id))
    assert (huye["price"], huye["wholesale_price"]) == (4700, 3800)
    # Checkout: Huye charges its own wholesale price, Kigali the product's.
    pay = {"amount_paid": 20 * 3800}
    in_huye = await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 20, 1, "wholesale", shop).model_copy(update=pay), active_branch_id=s.huye.id)
    in_kigali = await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 20, 1, "wholesale", shop).model_copy(update={"amount_paid": 80000}), active_branch_id=s.kigali.id)
    assert (float(in_huye.items[0].unit_price), float(in_kigali.items[0].unit_price)) == (3800, 4000)
    # Bulk on the wholesale list: retail branch prices stay as they are.
    await branch_pricing.bulk_change(db, s.owner, BulkPriceChange(product_ids=[eggs.id], branch_ids=[s.kigali.id, s.huye.id], channel="wholesale",
                                                                  action="increase_amount", value=D(100), preview=False))
    rows = {b["branch_id"]: b for b in (await branch_pricing.product_branches(db, s.owner, eggs.id))["branches"]}
    assert (rows[str(s.kigali.id)]["wholesale_price"], rows[str(s.huye.id)]["wholesale_price"], rows[str(s.huye.id)]["price"]) == (4100, 3900, 4700)
    # Below cost is refused.
    with pytest.raises(ValidationError, match="below cost"):
        await branch_pricing.set_product_branches(db, s.owner, eggs.id, [BranchSettingIn(branch_id=s.huye.id, wholesale_price=D(1000))])


async def test_a_branch_can_sell_at_wholesale_with_no_product_wide_wholesale_price(db):
    from decimal import Decimal as D

    from app.modules.inventory.schemas.branch_pricing import BranchSettingIn
    from app.modules.inventory.service import branch_pricing
    s, _eggs, shop, _ = await world(db)
    assert s.paper.wholesale_price is None
    wholesale = D(str(s.paper.cost)) + 100
    view = await branch_pricing.set_product_branches(db, s.owner, s.paper.id, [BranchSettingIn(branch_id=s.huye.id, wholesale_price=wholesale)])
    huye = next(b for b in view["branches"] if b["branch_id"] == str(s.huye.id))
    assert (huye["wholesale_price"], huye["effective_wholesale"]) == (float(wholesale), float(wholesale))
    s.paper.stock = 100
    await db.flush()
    done = await order_service.create_order(db, s.t.id, s.owner.id, sale(s.paper, 2, float(wholesale), "wholesale", shop), active_branch_id=s.huye.id)
    assert float(done.items[0].unit_price) == float(wholesale)
    # Kigali has no wholesale price for it: a wholesale sale there charges the retail price.
    there = await order_service.create_order(db, s.t.id, s.owner.id, sale(s.paper, 2, 5000, "wholesale", shop), active_branch_id=s.kigali.id)
    assert float(there.items[0].unit_price) == 5000


async def test_the_receipt_qr_link_opens_that_receipt_without_signing_in(db):
    from httpx import ASGITransport, AsyncClient

    from app.core.database import get_db
    from app.main import app
    from app.modules.sales.public_receipt import receipt_token
    s, eggs, _shop, _ = await world(db)
    done = await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 1, 4500), active_branch_id=s.kigali.id)

    async def _db():
        yield db
    app.dependency_overrides[get_db] = _db
    try:
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t") as client:
            ok = await client.get(f"/api/v1/public/receipts/{done.id}.pdf", params={"t": receipt_token(s.t.id, done.id)})
            assert ok.status_code == 200 and ok.content.startswith(b"%PDF")
            forged = await client.get(f"/api/v1/public/receipts/{done.id}.pdf", params={"t": "0" * 24})
            assert forged.status_code == 404
    finally:
        app.dependency_overrides.clear()


async def test_a_wholesale_sale_may_go_below_cost_but_retail_never_does(db):
    """The business's choice: a wholesale price under cost still sells (the till warns of the loss); retail is refused."""
    s, eggs, shop, _ = await world(db)
    eggs.cost = 4200  # wholesale 4,000 is now below cost; retail 4,500 isn't
    eggs.price = 4100
    await db.flush()
    whole = await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 10, 4000, "wholesale", shop).model_copy(update={"amount_paid": 40000}),
                                             active_branch_id=s.kigali.id)
    assert (whole.status, float(whole.items[0].unit_price)) == ("Completed", 4000)
    with pytest.raises(ValidationError, match="below unit cost"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(eggs, 1, 4100), active_branch_id=s.kigali.id)
