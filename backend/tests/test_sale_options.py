"""Manufacturing sale options: one product (20 L drinking water) sold as a Refill, an Exchange or with a New container, each with its own
price. A Refill or an Exchange sells its contents only (raw water, cap, seal: Raw Materials 1210), never the full product; an Exchange counts
the customer's empty in Containers › Awaiting inspection. A New container takes the product (Inventory 1200) and its packaging (1210). Voids,
returns and corrections reverse all of it; past sales keep their snapshot; a business without Manufacturing can't use any of it (real
database, rolled back)."""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ForbiddenError, ValidationError
from app.modules.accounting.models import Account, Transaction, TransactionLine
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.service import sale_options
from app.modules.sales.schemas import OrderCreate, OrderItemCreate, ReturnCreate, ReturnUpdate
from app.modules.sales.schemas.return_item import ReturnItemCreate
from app.modules.sales.service import order as order_service
from app.modules.sales.service import return_ as returns
from app.modules.tenants.models import Branch, Tenant, User
from tests.test_request_lifecycle import fresh

pytestmark = pytest.mark.db


class Shop:
    pass


async def shop(db, *, manufacturing=True, switched_on=True, water=100, jerrycans=10, caps=100, seals=100, raw=1000) -> Shop:
    """Full jerrycans made ahead (200 a unit); raw water 2 a litre, a new jerrycan 3,000, a cap 50, a seal 20. Refill and Exchange 1,000
    (20 L raw water + cap + seal = 110); New container 4,500 (the full product + jerrycan + cap + seal = 3,270)."""
    s = Shop()
    s.t = Tenant(name=f"QA-Opt-{uuid.uuid4().hex[:6]}", slug=f"qa-{uuid.uuid4().hex[:10]}", currency="RWF", is_active=True,
                 subscription_status="active", features={"manufacturing": manufacturing}, debt_limit_per_client=10**11,
                 sale_options=True)
    db.add(s.t)
    await db.flush()
    s.main = Branch(tenant_id=s.t.id, name="QA-Plant", status="active", is_main=True)
    s.other = Branch(tenant_id=s.t.id, name="QA-Depot", status="active")
    db.add_all([s.main, s.other])
    await db.flush()
    owner = User(email=f"qa-{uuid.uuid4().hex[:8]}@test.local", hashed_password="x", full_name="QA-Owner", tenant_id=s.t.id, is_active=True,
                 role="owner", is_superuser=True)
    db.add(owner)
    await db.flush()
    s.owner = await fresh(db, owner)
    await seed_default_accounts(db, s.t.id)

    def item(name, cost, stock, kind, price=0):
        return Product(tenant_id=s.t.id, name=name, sku=f"{name[:3]}{uuid.uuid4().hex[:5]}", price=price, cost=cost, stock=stock, item_type=kind)
    s.water = item("QA Drinking water 20L", 200, water, "finished_good", price=1000)
    s.jerrycan = item("QA Jerrycan 20L", 3000, jerrycans, "packaging")
    s.cap = item("QA Cap", 50, caps, "packaging")
    s.seal = item("QA Seal", 20, seals, "packaging")
    s.raw = item("QA Raw water", 2, raw, "raw_material")
    db.add_all([s.water, s.jerrycan, s.cap, s.seal, s.raw])
    await db.flush()
    if manufacturing:
        contents = [{"material_id": s.raw.id, "quantity": 20}, {"material_id": s.cap.id, "quantity": 1}, {"material_id": s.seal.id, "quantity": 1}]
        await sale_options.create_option(db, s.owner, s.water.id, {"name": "20L Refill", "kind": "refill", "price": 1000, "materials": contents})
        await sale_options.create_option(db, s.owner, s.water.id, {"name": "20L Exchange", "kind": "exchange", "price": 1000, "materials": contents})
        listing = await sale_options.create_option(db, s.owner, s.water.id, {
            "name": "20L New container", "kind": "new_container", "price": 4500,
            "materials": [{"material_id": s.jerrycan.id, "quantity": 1}, {"material_id": s.cap.id, "quantity": 1},
                          {"material_id": s.seal.id, "quantity": 1}]})
        by_kind = {o["kind"]: o for o in listing["items"]}
        s.refill, s.exchange, s.new = by_kind["refill"]["id"], by_kind["exchange"]["id"], by_kind["new_container"]["id"]
    s.t.sale_options = switched_on  # Pesaa's per-business switch (set up first, then switched as the test asks)
    await db.flush()
    return s


def sale(s, *lines, discount=0):
    """lines: (option id, quantity, unit price sent)."""
    items = [OrderItemCreate(product_id=s.water.id, product_name=s.water.name, unit_price=price, quantity=qty, sale_option_id=option, discount=discount)
             for option, qty, price in lines]
    paid = sum(i.line_total for i in items)
    return OrderCreate(status="Completed", amount_paid=paid, payment_method="cash", items=items)


async def stock(db, *products):
    out = []
    for p in products:
        await db.refresh(p)
        out.append(Decimal(str(p.stock)))
    return out


async def journal(db, s, **where) -> dict[str, Decimal]:
    stmt = (select(Account.code, TransactionLine.type, TransactionLine.amount).join(Account, Account.id == TransactionLine.account_id)
            .join(Transaction, Transaction.id == TransactionLine.transaction_id).where(Transaction.tenant_id == s.t.id))
    for key, value in where.items():
        stmt = stmt.where(getattr(Transaction, key) == value)
    out: dict[str, Decimal] = {}
    for code, kind, amount in (await db.execute(stmt)).all():
        out[f"{code}:{kind}"] = out.get(f"{code}:{kind}", Decimal(0)) + Decimal(str(amount))
    return out


def net(lines: dict, code: str) -> Decimal:
    return lines.get(f"{code}:debit", Decimal(0)) - lines.get(f"{code}:credit", Decimal(0))


# ── Selling ──────────────────────────────────────────────────────────────────

async def test_a_refill_takes_only_its_contents_never_the_full_product(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 3, 1000)), active_branch_id=s.main.id)
    assert await stock(db, s.water, s.raw, s.jerrycan, s.cap, s.seal) == [100, 940, 10, 97, 97]  # full jerrycans untouched
    line = order.items[0]
    assert (float(line.unit_price), line.price_source, line.sale_option_name, line.sale_option_kind) == (1000, "option", "20L Refill", "refill")
    assert (float(line.cost_at_sale), float(line.materials_cost_at_sale)) == (110, 110)  # 40 water + 50 cap + 20 seal, nothing else
    assert line.sale_option_materials["contents_only"] is True
    j = await journal(db, s, order_id=order.id, type="sale")
    assert (j["5000:debit"], j["1210:credit"], j.get("1200:credit")) == (Decimal("330.00"), Decimal("330.00"), None)


async def test_a_refill_costs_only_its_contents_whatever_the_full_product_costs(db):
    """Fly: a full bottle recorded at 19,500 no longer blocks a 1,000 refill: its cost is the contents (110)."""
    s = await shop(db)
    s.water.cost = 19500
    await db.flush()
    listing = await sale_options.list_for_product(db, s.t.id, s.water.id)
    refill = next(o for o in listing["items"] if o["kind"] == "refill")
    assert (refill["cost"], refill["margin"], refill["product_cost"], refill["contents_only"]) == (110, 890, 0, True)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 1, 1000), (s.exchange, 1, 1000)), active_branch_id=s.main.id)
    assert [float(i.cost_at_sale) for i in order.items] == [110, 110]
    await sale_options.update_option(db, s.owner, s.refill, {"price": 100})
    with pytest.raises(ValidationError, match="below unit cost"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 1, 100)), active_branch_id=s.main.id)


async def test_a_new_container_takes_the_jerrycan_too_at_its_own_price(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.new, 2, 4500)), active_branch_id=s.main.id)
    assert await stock(db, s.water, s.jerrycan, s.cap, s.seal) == [98, 8, 98, 98]
    line = order.items[0]
    assert (float(line.unit_price), float(line.line_total), float(line.cost_at_sale)) == (4500, 9000, 3270)
    j = await journal(db, s, order_id=order.id, type="sale")
    assert (j["5000:debit"], j["1200:credit"], j["1210:credit"]) == (Decimal("6540.00"), Decimal("400.00"), Decimal("6140.00"))
    assert [m["name"] for m in line.sale_option_materials["materials"]] == ["QA Jerrycan 20L", "QA Cap", "QA Seal"]


async def test_refill_and_new_container_in_one_sale_share_one_stock_of_water(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 2, 1000), (s.new, 1, 4500)), active_branch_id=s.main.id)
    assert await stock(db, s.water, s.raw, s.jerrycan, s.cap) == [99, 960, 9, 97]  # only the New container took a full jerrycan
    assert float(order.total) == 6500
    j = await journal(db, s, order_id=order.id, type="sale")
    assert j["5000:debit"] == j["1200:credit"] + j["1210:credit"] == Decimal("3490.00")  # 2 × 110 + 3270: debited once, credited once
    assert j["1200:credit"] == Decimal("200.00")


async def test_the_server_sets_the_option_price_whatever_is_sent(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.new, 1, 4500)), active_branch_id=s.main.id)
    assert float(order.items[0].unit_price) == 4500
    data = sale(s, (s.refill, 1, 1000))
    data.items[0].unit_price = 9999  # sent without "typed by hand": the option's price stands
    data.items[0].line_total = 9999
    data.amount_paid = 9999
    order = await order_service.create_order(db, s.t.id, s.owner.id, data, active_branch_id=s.main.id)
    assert (float(order.items[0].unit_price), order.items[0].price_source) == (1000, "option")


async def test_a_line_discount_applies_to_the_option_price(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 2, 1000), discount=100), active_branch_id=s.main.id)
    assert (float(order.items[0].line_total), float(order.total)) == (1900, 1900)


async def test_not_enough_jerrycans_refuses_the_new_container_but_not_the_refill(db):
    s = await shop(db, jerrycans=1)
    with pytest.raises(ValidationError, match="Not enough QA Jerrycan 20L — 1 on hand, 2 needed for 2 × QA Drinking water 20L \\(20L New container\\) \\(1 can be sold\\)"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.new, 2, 4500)), active_branch_id=s.main.id)
    await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 2, 1000)), active_branch_id=s.main.id)


async def test_short_water_blocks_a_refill_by_default(db):
    s = await shop(db, raw=50)
    with pytest.raises(ValidationError, match="Not enough QA Raw water — 50 on hand, 60 needed for 3 × QA Drinking water 20L \\(20L Refill\\) \\(2 can be sold\\)"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 3, 1000)), active_branch_id=s.main.id)
    s2 = await shop(db, water=2)  # a New container still needs the full product
    with pytest.raises(ValidationError, match="Insufficient stock for 'QA Drinking water 20L'"):
        await order_service.create_order(db, s2.t.id, s2.owner.id, sale(s2, (s2.new, 3, 4500)), active_branch_id=s2.main.id)


async def test_short_water_sells_when_the_business_allows_it_and_is_flagged(db):
    from app.modules.manufacturing.service.settings import update_settings
    s = await shop(db, raw=50)
    await update_settings(db, s.t.id, {"refills_allow_short": True}, s.owner.id)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 3, 1000)), active_branch_id=s.main.id)
    assert await stock(db, s.raw) == [-10]
    short = order.items[0].sale_option_materials["short"]
    assert [(x["name"], Decimal(x["short_by"])) for x in short] == [("QA Raw water", 10)]
    report = await sale_options.short_sales(db, s.t.id)
    assert [(r["order_number"], r["short"][0]["short_by"]) for r in report["lines"]] == [(order.order_number, 10)]
    assert [(r["name"], r["stock"]) for r in report["negative_stock"]] == [("QA Raw water", -10)]


async def test_retail_never_sells_an_option_below_its_own_cost(db):
    s = await shop(db)
    await sale_options.update_option(db, s.owner, s.new, {"price": 3000})  # below 3,270 (water + jerrycan + cap + seal)
    with pytest.raises(ValidationError, match="below unit cost"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.new, 1, 3000)), active_branch_id=s.main.id)


async def test_an_option_of_another_product_or_switched_off_is_refused(db):
    s = await shop(db)
    other = Product(tenant_id=s.t.id, name="QA Juice", sku=f"J{uuid.uuid4().hex[:5]}", price=900, cost=100, stock=10, item_type="finished_good")
    db.add(other)
    await db.flush()
    data = OrderCreate(status="Completed", amount_paid=900, payment_method="cash",
                       items=[OrderItemCreate(product_id=other.id, product_name=other.name, unit_price=900, quantity=1, sale_option_id=s.refill)])
    with pytest.raises(ValidationError, match="sale option of another product"):
        await order_service.create_order(db, s.t.id, s.owner.id, data, active_branch_id=s.main.id)
    await sale_options.update_option(db, s.owner, s.refill, {"is_active": False})
    with pytest.raises(ValidationError, match="switched off"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 1, 1000)), active_branch_id=s.main.id)


async def test_a_branch_sells_only_the_packaging_in_its_own_warehouse(db):
    from app.modules.inventory.models.warehouse import Warehouse
    s = await shop(db)
    await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 1, 1000)), active_branch_id=s.main.id)  # opens the ledger
    depot = Warehouse(tenant_id=s.t.id, code="DEP", name="Depot", branch_id=s.other.id, is_active=True)
    db.add(depot)
    await db.flush()
    with pytest.raises(ValidationError, match="QA Depot|this branch's stock|Not enough"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.new, 1, 4500)), active_branch_id=s.other.id)


# ── Reversals ────────────────────────────────────────────────────────────────

async def test_a_void_puts_back_the_water_and_the_packaging_and_nets_both_accounts_to_zero(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 2, 1000), (s.new, 1, 4500)), active_branch_id=s.main.id)
    await order_service.void_order(db, s.t.id, order.id, s.owner.id, "QA", "Wrong customer")
    assert await stock(db, s.water, s.jerrycan, s.cap, s.seal) == [100, 10, 100, 100]
    j = await journal(db, s, order_id=order.id)
    assert (net(j, "1200"), net(j, "1210"), net(j, "5000")) == (0, 0, 0)


async def test_returning_one_new_container_puts_back_water_and_packaging_at_their_sale_cost(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.new, 2, 4500)), active_branch_id=s.main.id)
    line = ReturnItemCreate(order_item_id=order.items[0].id, product_id=s.water.id, product_name=s.water.name, quantity=1, refund_per_unit=4500)
    ret = await returns.create_return(db, s.t.id, s.owner.id, ReturnCreate(order_id=order.id, return_date=datetime.now(UTC).date(), items=[line]))
    await returns.update_return(db, s.t.id, ret.id, s.owner.id, ReturnUpdate(status="Approved"), actor=s.owner)
    assert await stock(db, s.water, s.jerrycan, s.cap, s.seal) == [99, 9, 99, 99]
    j = await journal(db, s, type="return")
    assert (j["1200:debit"], j["1210:debit"], j["5000:credit"]) == (Decimal("200.00"), Decimal("3070.00"), Decimal("3270.00"))


async def test_correcting_a_sale_from_new_container_to_refill_swaps_the_packaging(db):
    from app.modules.sales.schemas.order import OrderCorrection
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.new, 1, 4500)), active_branch_id=s.main.id)
    fixed = OrderCorrection(reason="Customer brought a jerrycan", items=[OrderItemCreate(
        product_id=s.water.id, product_name=s.water.name, unit_price=4500, quantity=1, sale_option_id=s.refill)])
    await order_service.correct_order(db, s.t.id, order.id, fixed, s.owner.id, "QA")
    assert await stock(db, s.water, s.raw, s.jerrycan, s.cap, s.seal) == [100, 980, 10, 99, 99]  # the full jerrycan is back
    j = await journal(db, s, order_id=order.id)
    assert (net(j, "1200"), net(j, "1210")) == (Decimal("0.00"), Decimal("-110.00"))  # only the refill's contents stay out


# ── History and access ───────────────────────────────────────────────────────

async def test_changing_an_option_never_rewrites_a_past_sale(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.new, 1, 4500)), active_branch_id=s.main.id)
    await sale_options.update_option(db, s.owner, s.new, {"name": "Jerrycan + water", "price": 5000, "materials": [{"material_id": s.jerrycan.id, "quantity": 1}]})
    from app.modules.sales.models.order_item import OrderItem
    row = await db.get(OrderItem, order.items[0].id)
    await db.refresh(row)
    assert (row.sale_option_name, float(row.unit_price), float(row.cost_at_sale)) == ("20L New container", 4500, 3270)
    assert len(row.sale_option_materials["materials"]) == 3
    result = await sale_options.delete_option(db, s.owner, s.new)
    assert result["outcome"] == "archived"  # sold before: kept, switched off


async def test_option_cost_and_margin_and_a_blended_average_is_flagged(db):
    from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem
    s = await shop(db)
    listing = await sale_options.list_for_product(db, s.t.id, s.water.id)
    new = next(o for o in listing["items"] if o["kind"] == "new_container")
    assert (new["cost"], new["margin"], new["cost_estimated"]) == (3270, 1230, False)
    # A water-only recipe now makes it for 10 a unit, while the stock on hand still averages 200: shown as blended, never rewritten.
    raw = Product(tenant_id=s.t.id, name="QA Treated water", sku=f"TW{uuid.uuid4().hex[:4]}", price=0, cost=Decimal("0.5"), stock=10**6,
                  item_type="raw_material")
    db.add(raw)
    await db.flush()
    bom = BillOfMaterial(tenant_id=s.t.id, name="Water only", version=2, status="Approved", product_id=s.water.id, product_name=s.water.name)
    db.add(bom)
    await db.flush()
    db.add(BillOfMaterialItem(bom_id=bom.id, component_product_id=raw.id, component_product_name=raw.name, quantity_required=20))
    await db.flush()
    listing = await sale_options.list_for_product(db, s.t.id, s.water.id)
    new = next(o for o in listing["items"] if o["kind"] == "new_container")
    assert (new["product_cost"], new["recipe_unit_cost"], new["cost_estimated"]) == (200, 10, True)
    assert "Blended" in new["cost_note"]
    refill = next(o for o in listing["items"] if o["kind"] == "refill")
    assert (refill["cost"], refill["cost_estimated"]) == (110, False)  # contents only: never blended
    await db.refresh(s.water)
    assert Decimal(str(s.water.cost)) == 200


async def test_a_business_without_manufacturing_cannot_use_sale_options(db):
    s = await shop(db, manufacturing=False)
    with pytest.raises(ForbiddenError, match="switched on"):
        await sale_options.create_option(db, s.owner, s.water.id, {"name": "Refill", "kind": "refill", "price": 1000, "materials": []})
    with pytest.raises(ForbiddenError, match="switched on"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (uuid.uuid4(), 1, 1000)), active_branch_id=s.main.id)
    assert await sale_options.for_till(db, s.t.id, None) == []
    order = await order_service.create_order(db, s.t.id, s.owner.id, OrderCreate(status="Completed", amount_paid=1000, payment_method="cash", items=[
        OrderItemCreate(product_id=s.water.id, product_name=s.water.name, unit_price=1000, quantity=1)]), active_branch_id=s.main.id)
    assert order.items[0].sale_option_id is None and float(order.items[0].cost_at_sale) == 200  # sold exactly as before


async def test_a_manufacturer_pesaa_has_not_switched_on_cannot_use_sale_options(db):
    """Sale options are a per-business switch: Manufacturing alone is not enough. Switching them off later keeps past option sales
    reversible."""
    s = await shop(db, switched_on=False)
    with pytest.raises(ForbiddenError, match="switched on"):
        await sale_options.create_option(db, s.owner, s.water.id, {"name": "Refill", "kind": "refill", "price": 1000, "materials": []})
    assert await sale_options.for_till(db, s.t.id, None) == []
    s.t.sale_options = True
    await db.flush()
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.new, 1, 4500)), active_branch_id=s.main.id)
    s.t.sale_options = False
    await db.flush()
    with pytest.raises(ForbiddenError, match="switched on"):
        await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.refill, 1, 1000)), active_branch_id=s.main.id)
    assert await sale_options.for_till(db, s.t.id, None) == []
    await order_service.void_order(db, s.t.id, order.id, s.owner.id, "QA", "Wrong item")  # the past sale still reverses
    assert await stock(db, s.water, s.jerrycan, s.cap, s.seal) == [100, 10, 100, 100]


async def test_the_till_checkout_with_discounts_on_agrees_with_its_preview(db):
    """The till previews the cart (with the sale option) and sends the preview's fingerprint; the server prices it the same way."""
    from app.modules.discounts import settings as discount_settings
    from app.modules.discounts.schemas import PriceIn, PriceItem
    from app.modules.discounts.service import pricing_hash, quote
    s = await shop(db)
    await discount_settings.save(db, s.t.id, {"enabled": True})
    preview = PriceIn(items=[PriceItem(product_id=s.water.id, unit_price=Decimal(1000), quantity=Decimal(1), sale_option_id=s.refill),
                             PriceItem(product_id=s.water.id, unit_price=Decimal(4500), quantity=Decimal(1), sale_option_id=s.new)],
                      channel="pos", branch_id=s.main.id)
    priced = (await quote(db, s.owner, preview, s.main.id))[0]
    data = sale(s, (s.refill, 1, 1000), (s.new, 1, 4500))
    data = data.model_copy(update={"pricing_channel": "pos", "expected_pricing_hash": pricing_hash(priced), "expected_lines_total": 5500})
    order = await order_service.create_order(db, s.t.id, s.owner.id, data, active_branch_id=s.main.id)
    assert float(order.total) == 5500


async def test_a_new_container_option_may_take_nothing_when_the_product_already_includes_its_container(db):
    """A product stocked as a full bottle (its cost includes the bottle) sells New with no extra material."""
    s = await shop(db)
    listing = await sale_options.create_option(db, s.owner, s.water.id, {"name": "Full bottle", "kind": "new_container", "price": 1500, "materials": []})
    full = next(o for o in listing["items"] if o["name"] == "Full bottle")
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (full["id"], 1, 1500)), active_branch_id=s.main.id)
    assert float(order.items[0].cost_at_sale) == 200
    assert await stock(db, s.water, s.jerrycan, s.cap, s.seal) == [99, 10, 100, 100]


async def pool(db, s) -> dict:
    from app.modules.sales.service.containers import pool as container_pool
    rows = await container_pool(db, s.t.id)
    return {k: v for k, v in rows[0].items() if k in ("asset_type", "awaiting_inspection", "ready_for_filling", "rejected", "outstanding")} if rows else {}


async def test_an_exchange_takes_contents_only_and_the_empty_waits_for_inspection(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.exchange, 2, 1000)), active_branch_id=s.main.id)
    assert await stock(db, s.water, s.raw, s.cap, s.seal) == [100, 960, 98, 98]
    line = order.items[0]
    assert (line.sale_option_kind, float(line.cost_at_sale)) == ("exchange", 110)
    j = await journal(db, s, order_id=order.id, type="sale")
    assert (j["5000:debit"], j["1210:credit"], j.get("1200:credit")) == (Decimal("220.00"), Decimal("220.00"), None)
    assert await pool(db, s) == {"asset_type": "QA Drinking water 20L", "awaiting_inspection": 2, "ready_for_filling": 0, "rejected": 0, "outstanding": 2}


async def test_an_inspected_exchange_empty_is_accepted_back_or_rejected_as_a_loss(db):
    from app.modules.sales.models.container import ContainerLedgerEntry
    from app.modules.sales.service import containers
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.exchange, 2, 1000)), active_branch_id=s.main.id)
    entry = (await db.execute(select(ContainerLedgerEntry).where(ContainerLedgerEntry.order_id == order.id,
                                                                 ContainerLedgerEntry.kind == "empty_returned"))).scalar_one()
    await containers.inspect_empty(db, s.t.id, entry.id, s.owner.id, {"reusable": 1, "rejected": 1})
    # One empty back with the empties; the rejected one is a bottle loss: the customer still holds one of ours.
    assert await pool(db, s) == {"asset_type": "QA Drinking water 20L", "awaiting_inspection": 0, "ready_for_filling": 1, "rejected": 1, "outstanding": 1}


async def test_returning_or_voiding_an_exchange_puts_back_contents_and_the_container_count(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.exchange, 2, 1000)), active_branch_id=s.main.id)
    line = ReturnItemCreate(order_item_id=order.items[0].id, product_id=s.water.id, product_name=s.water.name, quantity=1, refund_per_unit=1000)
    ret = await returns.create_return(db, s.t.id, s.owner.id, ReturnCreate(order_id=order.id, return_date=datetime.now(UTC).date(), items=[line]))
    await returns.update_return(db, s.t.id, ret.id, s.owner.id, ReturnUpdate(status="Approved"), actor=s.owner)
    assert await stock(db, s.water, s.raw, s.cap) == [100, 980, 99]
    j = await journal(db, s, type="return")
    assert (j["1210:debit"], j["5000:credit"], j.get("1200:debit")) == (Decimal("110.00"), Decimal("110.00"), None)
    assert (await pool(db, s))["awaiting_inspection"] == 1
    second = await order_service.create_order(db, s.t.id, s.owner.id, sale(s, (s.exchange, 1, 1000)), active_branch_id=s.main.id)
    await order_service.void_order(db, s.t.id, second.id, s.owner.id, "QA", "Wrong customer")
    assert await stock(db, s.water, s.raw, s.cap) == [100, 980, 99]
    j = await journal(db, s, order_id=second.id)
    assert (net(j, "1210"), net(j, "5000")) == (0, 0)
    assert (await pool(db, s))["awaiting_inspection"] == 1


async def test_a_bottle_can_no_longer_come_back_on_a_material_line(db):
    s = await shop(db)
    with pytest.raises(ValidationError, match="choose the Exchange type"):
        await sale_options.create_option(db, s.owner, s.water.id, {"name": "Swap", "kind": "refill", "price": 500,
                                                                   "materials": [{"material_id": s.jerrycan.id, "quantity": 1, "comes_back": True}]})


async def test_made_ahead_sales_without_an_option_are_unchanged(db):
    s = await shop(db)
    order = await order_service.create_order(db, s.t.id, s.owner.id, OrderCreate(status="Completed", amount_paid=1000, payment_method="cash", items=[
        OrderItemCreate(product_id=s.water.id, product_name=s.water.name, unit_price=1000, quantity=1)]), active_branch_id=s.main.id)
    assert await stock(db, s.water, s.raw) == [99, 1000]
    j = await journal(db, s, order_id=order.id, type="sale")
    assert (j["5000:debit"], j["1200:credit"]) == (Decimal("200.00"), Decimal("200.00"))
