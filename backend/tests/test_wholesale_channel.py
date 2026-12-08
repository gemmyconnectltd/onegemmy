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


async def world(db):
    s = await setup(db)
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


async def test_wholesale_rules_are_enforced_on_the_server(db):
    s, eggs, shop, walkin = await world(db)
    for bad, why in ((sale(eggs, 20, 4000, "wholesale"), "needs a wholesale customer"),
                     (sale(eggs, 20, 4000, "wholesale", walkin), "isn't a wholesale customer"),
                     (sale(eggs, 9, 4000, "wholesale", shop), "wholesale minimum is 10")):
        with pytest.raises(ValidationError, match=why):
            await order_service.create_order(db, s.t.id, s.owner.id, bad, active_branch_id=s.kigali.id)
    with pytest.raises(ValidationError, match="has no wholesale price"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(s.paper, 20, 5000, "wholesale", shop), active_branch_id=s.kigali.id)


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
