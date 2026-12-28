"""Hospitality on a real database: a table order sent to the kitchen and bar, prepared, split and paid as ordinary sales."""
import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.hospitality import service as hs
from app.modules.hospitality.models import HospitalityOrder
from app.modules.hospitality.schemas import (
    AddItemsIn,
    ItemIn,
    ModifierGroupIn,
    OpenIn,
    OptionIn,
    PayIn,
    PayLine,
    StationIn,
    TableIn,
)
from app.modules.inventory.models.category import Category
from app.modules.inventory.models.product import Product
from app.modules.sales.models.order import Order
from app.modules.tenants.models import Tenant, User
from app.modules.tenants.models.branch import Branch

pytestmark = pytest.mark.db


async def setup(db):
    t = Tenant(name=f"T-{uuid.uuid4().hex[:6]}", slug=f"t-{uuid.uuid4().hex[:10]}", currency="RWF", industry="Hospitality",
               business_kind="hospitality-bar-restaurant", features={"hospitality": True}, debt_limit_per_client=10**11)
    db.add(t)
    await db.flush()
    branch = Branch(tenant_id=t.id, name="Main", is_main=True)
    u = User(email=f"{uuid.uuid4().hex[:8]}@test.local", hashed_password="x", full_name="Waiter", tenant_id=t.id, role="owner")
    db.add_all([branch, u])
    await db.flush()
    await seed_default_accounts(db, t.id)
    food = Category(tenant_id=t.id, name="Main Courses")
    drinks = Category(tenant_id=t.id, name="Beer")
    db.add_all([food, drinks])
    await db.flush()
    burger = Product(tenant_id=t.id, name="Burger", sku=f"B-{uuid.uuid4().hex[:6]}", price=6000, cost=2000, stock=50, category_id=food.id)
    beer = Product(tenant_id=t.id, name="Primus", sku=f"P-{uuid.uuid4().hex[:6]}", price=1500, cost=900, stock=100, category_id=drinks.id)
    cheese = Product(tenant_id=t.id, name="Cheese slice", sku=f"C-{uuid.uuid4().hex[:6]}", price=500, cost=200, stock=40)
    db.add_all([burger, beer, cheese])
    await db.flush()
    kitchen = await hs.save_station(db, t.id, u, StationIn(name="Kitchen", kind="kitchen", category_ids=[food.id]))
    bar = await hs.save_station(db, t.id, u, StationIn(name="Bar", kind="bar", category_ids=[drinks.id]))
    group = await hs.save_modifier_group(db, t.id, u, ModifierGroupIn(
        name="Burger extras", min_choices=0, max_choices=2, product_ids=[burger.id],
        options=[OptionIn(name="Extra cheese", price=500, product_id=cheese.id), OptionIn(name="No onions", price=0)]))
    table = await hs.save_table(db, t.id, u, branch.id, TableIn(name="T1", seats=4))
    return {"t": t, "u": u, "branch": branch, "burger": burger, "beer": beer, "cheese": cheese, "kitchen": kitchen, "bar": bar,
            "group": group, "table": table}


def opts(group, *names):
    return [uuid.UUID(o["id"]) for o in group["options"] if o["name"] in names]


async def order_with_food_and_drinks(db, s):
    t, u = s["t"], s["u"]
    order = await hs.open_order(db, t.id, u, s["branch"].id, None, OpenIn(table_id=uuid.UUID(s["table"]["id"]), guests=2))
    return await hs.add_items(db, t.id, u, None, uuid.UUID(order["id"]), AddItemsIn(items=[
        ItemIn(product_id=s["burger"].id, quantity=2, option_ids=opts(s["group"], "Extra cheese", "No onions"), notes="medium"),
        ItemIn(product_id=s["beer"].id, quantity=4)]))


async def test_items_route_to_their_station_with_the_ordered_price(db):
    s = await setup(db)
    order = await order_with_food_and_drinks(db, s)
    burger, beer = order["items"]
    assert (burger["station"], burger["status"], burger["unit_price"]) == ("Kitchen", "sent", 6000)
    assert [m["name"] for m in burger["modifiers"]] == ["Extra cheese", "No onions"]
    assert (beer["station"], beer["unit_price"]) == ("Bar", 1500)
    assert order["total"] == 2 * 6500 + 4 * 1500
    floor = await hs.floor(db, s["t"].id, None)
    assert next(t for t in floor["tables"] if t["name"] == "T1")["status"] == "occupied"
    kitchen = await hs.kitchen(db, s["t"].id, None, None, "kitchen")
    assert [i["name"] for tk in kitchen["tickets"] for i in tk["items"]] == ["Burger"]
    assert kitchen["tickets"][0]["table"] == "T1"


async def test_a_table_can_have_only_one_open_order(db):
    s = await setup(db)
    await order_with_food_and_drinks(db, s)
    with pytest.raises(ConflictError):
        await hs.open_order(db, s["t"].id, s["u"], s["branch"].id, None, OpenIn(table_id=uuid.UUID(s["table"]["id"])))


async def test_kitchen_moves_items_on_in_order(db):
    s = await setup(db)
    order = await order_with_food_and_drinks(db, s)
    burger = uuid.UUID(order["items"][0]["id"])
    with pytest.raises(ConflictError):  # not ready yet, so it can't be served
        await hs.set_status(db, s["t"].id, s["u"], None, [burger], "served")
    await hs.set_status(db, s["t"].id, s["u"], None, [burger], "preparing")
    await hs.set_status(db, s["t"].id, s["u"], None, [burger], "ready")
    await hs.set_status(db, s["t"].id, s["u"], None, [burger], "served")
    got = await hs.get_order(db, s["t"].id, None, uuid.UUID(order["id"]))
    assert got["items"][0]["status"] == "served"


async def test_a_sent_item_needs_a_manager_and_a_reason_to_cancel(db):
    s = await setup(db)
    order = await order_with_food_and_drinks(db, s)
    beer = uuid.UUID(order["items"][1]["id"])
    with pytest.raises(ForbiddenError):
        await hs.cancel_item(db, s["t"].id, s["u"], None, beer, "Wrong order", may_void=False)
    with pytest.raises(ValidationError):
        await hs.cancel_item(db, s["t"].id, s["u"], None, beer, None, may_void=True)
    got = await hs.cancel_item(db, s["t"].id, s["u"], None, beer, "Wrong order", may_void=True)
    assert got["total"] == 2 * 6500


async def test_split_bill_becomes_two_sales_and_moves_stock_once(db):
    s = await setup(db)
    t, u = s["t"], s["u"]
    order = await order_with_food_and_drinks(db, s)
    order_id = uuid.UUID(order["id"])
    burger, beer = (uuid.UUID(i["id"]) for i in order["items"])
    # First guest: one burger (with its extras) and two beers.
    first = await hs.pay(db, t.id, u, None, order_id, PayIn(request_key="split-1-aaaa", lines=[PayLine(item_id=burger, quantity=1), PayLine(item_id=beer, quantity=2)],
                                                         payment_method="cash"), can_sell_credit=True, can_approve_credit=True, can_approve_sale=True)
    sale1 = await db.get(Order, uuid.UUID(first["sales_order_id"]))
    assert (sale1.status, D(sale1.total), first["order"]["status"]) == ("Completed", D(9500), "open")
    assert first["order"]["due"] == 9500
    # A retry of the same payment returns the first sale, never a second one.
    again = await hs.pay(db, t.id, u, None, order_id, PayIn(request_key="split-1-aaaa", payment_method="cash"),
                         can_sell_credit=True, can_approve_credit=True, can_approve_sale=True)
    assert again["repeated"] and again["sales_order_id"] == first["sales_order_id"]
    with pytest.raises(ConflictError):  # more than is left
        await hs.pay(db, t.id, u, None, order_id, PayIn(request_key="split-2-over", lines=[PayLine(item_id=beer, quantity=3)], payment_method="cash"),
                     can_sell_credit=True, can_approve_credit=True, can_approve_sale=True)
    # Second guest pays the rest; the order closes and the table is free again.
    second = await hs.pay(db, t.id, u, None, order_id, PayIn(request_key="split-2-bbbb", payment_method="mobile"),
                          can_sell_credit=True, can_approve_credit=True, can_approve_sale=True)
    sale2 = await db.get(Order, uuid.UUID(second["sales_order_id"]))
    assert D(sale2.total) == D(9500) and second["order"]["status"] == "closed"
    floor = await hs.floor(db, t.id, None)
    assert next(x for x in floor["tables"] if x["name"] == "T1")["status"] == "available"
    for p in ("burger", "beer", "cheese"):
        await db.refresh(s[p])
    assert (D(s["burger"].stock), D(s["beer"].stock), D(s["cheese"].stock)) == (D(48), D(96), D(38))


async def test_paying_the_whole_bill_without_lines_and_nothing_left_after(db):
    s = await setup(db)
    order = await order_with_food_and_drinks(db, s)
    order_id = uuid.UUID(order["id"])
    paid = await hs.pay(db, s["t"].id, s["u"], None, order_id, PayIn(request_key="all-at-once-1", payment_method="card"),
                        can_sell_credit=True, can_approve_credit=True, can_approve_sale=True)
    assert paid["order"]["status"] == "closed" and paid["order"]["due"] == 0
    with pytest.raises(ConflictError):
        await hs.pay(db, s["t"].id, s["u"], None, order_id, PayIn(request_key="all-at-once-2", payment_method="card"),
                     can_sell_credit=True, can_approve_credit=True, can_approve_sale=True)


async def test_bar_tab_counter_items_without_a_station_are_handed_over_at_once(db):
    s = await setup(db)
    tab = await hs.open_order(db, s["t"].id, s["u"], s["branch"].id, None, OpenIn(channel="bar_tab", name="Eric"))
    got = await hs.add_items(db, s["t"].id, s["u"], None, uuid.UUID(tab["id"]), AddItemsIn(items=[ItemIn(product_id=s["cheese"].id)]))
    assert got["items"][0]["status"] == "served"  # nothing to prepare
    with pytest.raises(ValidationError):
        await hs.open_order(db, s["t"].id, s["u"], s["branch"].id, None, OpenIn(channel="bar_tab"))  # a tab needs a name


async def test_moving_and_merging_tables(db):
    s = await setup(db)
    t, u = s["t"], s["u"]
    t2 = await hs.save_table(db, t.id, u, s["branch"].id, TableIn(name="T2"))
    first = await order_with_food_and_drinks(db, s)
    moved = await hs.move_order(db, t.id, u, None, uuid.UUID(first["id"]), uuid.UUID(t2["id"]))
    assert moved["table"] == "T2"
    second = await hs.open_order(db, t.id, u, s["branch"].id, None, OpenIn(table_id=uuid.UUID(s["table"]["id"])))
    merged = await hs.merge_orders(db, t.id, u, None, uuid.UUID(second["id"]), uuid.UUID(first["id"]))
    assert merged["id"] == first["id"]
    source = await db.get(HospitalityOrder, uuid.UUID(second["id"]))
    assert source.status == "cancelled" and source.table_id is None


async def test_required_choice_and_sold_out_items(db):
    s = await setup(db)
    t, u = s["t"], s["u"]
    await hs.save_modifier_group(db, t.id, u, ModifierGroupIn(name="Cooking", min_choices=1, max_choices=1, product_ids=[s["burger"].id],
                                                               options=[OptionIn(name="Medium"), OptionIn(name="Well done")]))
    order = await hs.open_order(db, t.id, u, s["branch"].id, None, OpenIn(channel="takeaway"))
    with pytest.raises(ValidationError):
        await hs.add_items(db, t.id, u, None, uuid.UUID(order["id"]), AddItemsIn(items=[ItemIn(product_id=s["burger"].id)]))
    await hs.set_menu_item(db, t.id, u, s["beer"].id, None, False)
    with pytest.raises(ConflictError):
        await hs.add_items(db, t.id, u, None, uuid.UUID(order["id"]), AddItemsIn(items=[ItemIn(product_id=s["beer"].id)]))
    menu = await hs.menu(db, t.id, s["branch"].id)
    beer = next(i for i in menu["items"] if i["name"] == "Primus")
    assert beer["available"] is False and beer["station"] == "Bar" and beer["price"] == 1500


async def test_other_branches_orders_are_not_visible(db):
    s = await setup(db)
    order = await order_with_food_and_drinks(db, s)
    with pytest.raises(NotFoundError):
        await hs.get_order(db, s["t"].id, [uuid.uuid4()], uuid.UUID(order["id"]))
    orders = (await db.execute(select(HospitalityOrder).where(HospitalityOrder.tenant_id == s["t"].id))).scalars().all()
    assert len(orders) == 1


async def test_a_dish_made_when_sold_uses_its_recipe_when_the_bill_is_paid(db):
    from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem
    from app.modules.manufacturing.schemas import SkuProfileCreate
    from app.modules.manufacturing.service import sku_profile as profiles

    s = await setup(db)
    t, u = s["t"], s["u"]
    chicken = Product(tenant_id=t.id, name="Chicken (kg)", sku=f"CH-{uuid.uuid4().hex[:6]}", price=0, cost=8000, stock=10, item_type="raw_material")
    bun = Product(tenant_id=t.id, name="Burger bun", sku=f"BU-{uuid.uuid4().hex[:6]}", price=0, cost=300, stock=20, item_type="raw_material")
    dish = Product(tenant_id=t.id, name="Chicken burger", sku=f"CB-{uuid.uuid4().hex[:6]}", price=7000, cost=0, stock=0,
                   category_id=s["burger"].category_id)
    db.add_all([chicken, bun, dish])
    await db.flush()
    bom = BillOfMaterial(tenant_id=t.id, name="Chicken burger", version=1, status="Approved", product_id=dish.id, product_name=dish.name)
    db.add(bom)
    await db.flush()
    db.add_all([BillOfMaterialItem(bom_id=bom.id, component_product_id=chicken.id, component_product_name=chicken.name, quantity_required=0.15),
                BillOfMaterialItem(bom_id=bom.id, component_product_id=bun.id, component_product_name=bun.name, quantity_required=1)])
    await db.flush()
    await profiles.create_sku_profile(db, t.id, SkuProfileCreate(product_id=dish.id, batch_tracking=False, make_mode="at_sale"))
    order = await hs.open_order(db, t.id, u, s["branch"].id, None, OpenIn(channel="takeaway"))
    order = await hs.add_items(db, t.id, u, None, uuid.UUID(order["id"]), AddItemsIn(items=[ItemIn(product_id=dish.id, quantity=2)]))
    assert order["items"][0]["station"] == "Kitchen"
    await db.refresh(chicken)
    assert D(str(chicken.stock)) == D(10)  # sending to the kitchen moves no stock
    await hs.pay(db, t.id, u, None, uuid.UUID(order["id"]), PayIn(request_key="recipe-paid-1", payment_method="cash"),
                 can_sell_credit=True, can_approve_credit=True, can_approve_sale=True)
    await db.refresh(chicken)
    await db.refresh(bun)
    assert (D(str(chicken.stock)), D(str(bun.stock))) == (D("9.7"), D(18))
