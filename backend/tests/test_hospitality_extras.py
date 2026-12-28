"""Hospitality recipes, wastage, reservations, the starter stations and the reports, on a real database."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.core.exceptions import ConflictError, ValidationError
from app.modules.hospitality import extras as hx
from app.modules.hospitality import service as hs
from app.modules.hospitality.schemas import (
    AddItemsIn,
    ItemIn,
    OpenIn,
    PayIn,
    RecipeIn,
    RecipeLineIn,
    ReservationIn,
    WasteIn,
)
from app.modules.inventory.models.product import Product
from tests.test_hospitality import setup

pytestmark = pytest.mark.db


async def dish_with_recipe(db, s):
    t, u = s["t"], s["u"]
    chicken = Product(tenant_id=t.id, name="Chicken (kg)", sku=f"CH-{uuid.uuid4().hex[:6]}", price=0, cost=8000, stock=10, item_type="raw_material")
    bun = Product(tenant_id=t.id, name="Burger bun", sku=f"BU-{uuid.uuid4().hex[:6]}", price=0, cost=300, stock=20, item_type="raw_material")
    dish = Product(tenant_id=t.id, name="Chicken burger", sku=f"CB-{uuid.uuid4().hex[:6]}", price=7000, cost=0, stock=0,
                   category_id=s["burger"].category_id)
    db.add_all([chicken, bun, dish])
    await db.flush()
    row = await hx.save_recipe(db, t.id, u, dish.id, RecipeIn(lines=[RecipeLineIn(product_id=chicken.id, quantity=D("0.15")),
                                                                    RecipeLineIn(product_id=bun.id, quantity=1)]))
    return chicken, bun, dish, row


async def test_a_recipe_saved_in_hospitality_costs_the_dish_and_is_used_when_paid(db):
    s = await setup(db)
    t, u = s["t"], s["u"]
    chicken, bun, dish, row = await dish_with_recipe(db, s)
    assert row["made_to_order"] is True
    assert row["cost"] == 0.15 * 8000 + 300  # 1,500
    assert (row["margin"], row["margin_percent"]) == (5500, 78.6)
    # A new version replaces it; the old one is archived, never edited.
    row = await hx.save_recipe(db, t.id, u, dish.id, RecipeIn(lines=[RecipeLineIn(product_id=chicken.id, quantity=D("0.2")),
                                                                    RecipeLineIn(product_id=bun.id, quantity=1)]))
    assert row["cost"] == 1900
    order = await hs.open_order(db, t.id, u, s["branch"].id, None, OpenIn(channel="takeaway"))
    order = await hs.add_items(db, t.id, u, None, uuid.UUID(order["id"]), AddItemsIn(items=[ItemIn(product_id=dish.id, quantity=1)]))
    await hs.pay(db, t.id, u, None, uuid.UUID(order["id"]), PayIn(request_key=f"r-{uuid.uuid4().hex}", payment_method="cash"),
                 can_sell_credit=True, can_approve_credit=True, can_approve_sale=True)
    await db.refresh(chicken)
    assert D(str(chicken.stock)) == D("9.8")


async def test_a_recipe_cannot_use_the_dish_itself(db):
    s = await setup(db)
    with pytest.raises(ValidationError):
        await hx.save_recipe(db, s["t"].id, s["u"], s["burger"].id, RecipeIn(lines=[RecipeLineIn(product_id=s["burger"].id, quantity=1)]))


async def test_waste_takes_stock_out_and_a_wasted_dish_takes_its_ingredients(db):
    s = await setup(db)
    t, u = s["t"], s["u"]
    staff = await hx.record_waste(db, t.id, u, s["branch"].id, WasteIn(product_id=s["beer"].id, quantity=1, reason="spillage"))
    assert staff["adjustments"][0]["status"] == "pending"  # the business's adjustment approval rule still applies
    await db.refresh(s["beer"])
    assert D(str(s["beer"].stock)) == D(100)
    u.is_superuser = True  # someone who may approve adjustments: posted at once
    result = await hx.record_waste(db, t.id, u, s["branch"].id, WasteIn(product_id=s["beer"].id, quantity=2, reason="spillage", note="Dropped"))
    assert result["adjustments"][0]["status"] == "posted"
    await db.refresh(s["beer"])
    assert D(str(s["beer"].stock)) == D(98)
    chicken, bun, dish, _ = await dish_with_recipe(db, s)
    await hx.record_waste(db, t.id, u, s["branch"].id, WasteIn(product_id=dish.id, quantity=2, reason="returned_food"))
    await db.refresh(chicken)
    await db.refresh(bun)
    assert (D(str(chicken.stock)), D(str(bun.stock))) == (D("9.7"), D(18))
    listed = await hx.wastage(db, t.id, None, None, None)
    assert {i["reason"] for i in listed["items"]} == {"spillage", "returned_food"}
    assert listed["total_value"] == 2 * 900 + 0.3 * 8000 + 2 * 300


async def test_a_cancelled_dish_can_be_recorded_as_waste(db):
    s = await setup(db)
    t, u = s["t"], s["u"]
    order = await hs.open_order(db, t.id, u, s["branch"].id, None, OpenIn(channel="takeaway"))
    order = await hs.add_items(db, t.id, u, None, uuid.UUID(order["id"]), AddItemsIn(items=[ItemIn(product_id=s["burger"].id, quantity=1)]))
    item = order["items"][0]
    assert item["status"] == "sent"
    await hs.cancel_item(db, t.id, u, None, uuid.UUID(item["id"]), "Burnt", True)
    u.is_superuser = True
    await hx.record_waste(db, t.id, u, s["branch"].id, WasteIn(product_id=s["burger"].id, quantity=1, reason="preparation_waste"))
    await db.refresh(s["burger"])
    assert D(str(s["burger"].stock)) == D(49)


async def test_reservations_refuse_a_double_booking_and_seat_into_an_order(db):
    s = await setup(db)
    t, u = s["t"], s["u"]
    table_id = uuid.UUID(s["table"]["id"])
    at = datetime.now(UTC) + timedelta(hours=1)
    r = await hx.save_reservation(db, t.id, u, s["branch"].id, None, ReservationIn(name="Aline", guests=4, starts_at=at, table_id=table_id))
    assert r["status"] == "booked"
    with pytest.raises(ConflictError):
        await hx.save_reservation(db, t.id, u, s["branch"].id, None, ReservationIn(name="Eric", starts_at=at + timedelta(minutes=30), table_id=table_id))
    later = await hx.save_reservation(db, t.id, u, s["branch"].id, None,
                                      ReservationIn(name="Eric", starts_at=at + timedelta(minutes=90), table_id=table_id))
    assert later["status"] == "booked"
    waiting = await hx.save_reservation(db, t.id, u, s["branch"].id, None, ReservationIn(name="Walk-in", guests=2))
    assert waiting["status"] == "waiting"
    floor = await hs.floor(db, t.id, None)
    assert next(x for x in floor["tables"] if x["name"] == "T1")["reservation"]["name"] == "Aline"
    order = await hx.seat_reservation(db, t.id, u, s["branch"].id, None, uuid.UUID(r["id"]), None)
    assert (order["table_id"], order["guests"], order["name"]) == (str(table_id), 4, "Aline")
    listed = (await hx.reservations(db, t.id, None, None, None))["items"]
    assert next(x for x in listed if x["name"] == "Aline")["status"] == "seated"
    with pytest.raises(ConflictError):
        await hx.seat_reservation(db, t.id, u, s["branch"].id, None, uuid.UUID(r["id"]), None)
    done = await hx.set_reservation_status(db, t.id, u, None, uuid.UUID(later["id"]), "no_show")
    assert done["status"] == "no_show"


async def test_starter_stations_send_drinks_to_the_bar_once(db):
    s = await setup(db)
    with pytest.raises(ConflictError):  # setup() already made stations
        await hx.starter(db, s["t"].id, s["u"])


async def test_report_counts_sales_covers_waiters_and_best_sellers(db):
    s = await setup(db)
    t, u = s["t"], s["u"]
    order = await hs.open_order(db, t.id, u, s["branch"].id, None, OpenIn(table_id=uuid.UUID(s["table"]["id"]), guests=2))
    order = await hs.add_items(db, t.id, u, None, uuid.UUID(order["id"]), AddItemsIn(items=[ItemIn(product_id=s["burger"].id, quantity=1),
                                                                                         ItemIn(product_id=s["beer"].id, quantity=2)]))
    await hs.set_status(db, t.id, u, None, [uuid.UUID(i["id"]) for i in order["items"]], "ready")
    await hs.pay(db, t.id, u, None, uuid.UUID(order["id"]), PayIn(request_key=f"r-{uuid.uuid4().hex}", payment_method="cash"),
                 can_sell_credit=True, can_approve_credit=True, can_approve_sale=True)
    now = datetime.now(UTC)
    rep = await hx.report(db, t.id, u, None, now - timedelta(hours=1), now + timedelta(hours=1))
    assert (rep["sales"], rep["bills"], rep["orders"], rep["covers"], rep["per_cover"]) == (9000, 1, 1, 2, 4500)
    assert rep["by_waiter"] == [{"name": "Waiter", "total": 9000}]
    assert rep["best_sellers"][0] == {"name": "Burger", "quantity": 1, "revenue": 6000}
    assert {p["station"] for p in rep["prep_times"]} == {"Kitchen", "Bar"}
    with pytest.raises(ValidationError):
        await hx.report(db, t.id, u, None, now, now - timedelta(days=1))
    dash = await hx.dashboard(db, t.id, u, None, now - timedelta(hours=1), now + timedelta(hours=1))
    assert dash["today"]["sales"] == 9000 and dash["live"]["open_orders"] == 0
