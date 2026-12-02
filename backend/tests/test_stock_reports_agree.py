"""One check across the whole system: after a transfer moves stock and after a quantity is adjusted, every screen and report that shows
stock tells the same story, on "All branches" and inside each branch. Books from test_stock_by_branch: Kigali (Main) 22 widgets,
Kayonza 3, Huye 0, cost 50 each; the widget's reorder level is 4."""
from datetime import UTC, datetime

import pytest

from app.main import app
from tests.test_stock_by_branch import API, INV, _books, _held

pytestmark = pytest.mark.db
PERIOD = {"from_date": "2020-01-01", "to_date": datetime.now(UTC).date().isoformat()}


async def _reports(c, w) -> dict:
    """The stock figure each screen shows for the widget, in the branch this client works in."""
    def data(r):
        return r.json()["data"]
    product = data(await c.get(f"{INV}/products/{w}"))["stock"]
    listed = next(p["stock"] for p in data(await c.get(f"{INV}/products", params={"page_size": 100}))["items"] if p["id"] == w)
    details = data(await c.get(f"{INV}/products/{w}/details"))["current_stock"]
    valuation = data(await c.get(f"{INV}/reports/valuation"))["summary"]
    overview = data(await c.get(f"{INV}/reports/overview", params=PERIOD))["kpis"]
    by_warehouse = sum(r["on_hand"] for r in data(await c.get(f"{INV}/stock-by-warehouse", params={"page_size": 100}))["items"] if r["product_id"] == w)
    return {"product": product, "list": listed, "details": details, "valuation": valuation["total_units"], "valuation_value": valuation["cost_value"],
            "overview": overview["units"], "overview_value": overview["value"], "stock_by_warehouse": by_warehouse}


async def _check(s, kigali: float, kayonza: float, on_truck: float = 0) -> None:
    w = str(s["widget"].id)
    assert (await _held(s["db"], s["wh"]["kigali"], s["widget"].id), await _held(s["db"], s["wh"]["kayonza"], s["widget"].id)) == (kigali, kayonza)
    total = kigali + kayonza + on_truck  # the company still owns what is on the truck
    async with s["client"](s["owner"]) as c:
        everywhere = await _reports(c, w)
        branches = {r["name"]: r for r in (await c.get(f"{INV}/branches/summary")).json()["data"]["items"]}
        warehouses = {r["id"]: r for r in (await c.get(f"{INV}/warehouses")).json()["data"]["items"]}
        by_branch = {r["name"]: r["on_hand"] for r in (await c.get(f"{INV}/products/{w}/stock-by-branch")).json()["data"]["items"]}
    assert everywhere == {"product": total, "list": total, "details": total, "valuation": total, "valuation_value": total * 50,
                          "overview": total, "overview_value": total * 50, "stock_by_warehouse": kigali + kayonza}
    assert (branches["Main"]["units"], branches["Kayonza"]["units"], branches["Kayonza"]["incoming_units"]) == (kigali, kayonza, on_truck)
    assert (warehouses[s["wh"]["kigali"]]["units_on_hand"], warehouses[s["wh"]["kayonza"]]["units_on_hand"]) == (kigali, kayonza)
    assert warehouses[s["wh"]["kayonza"]]["stock_value"] == kayonza * 50
    assert (by_branch["Main"], by_branch["Kayonza"]) == (kigali, kayonza)
    for branch, held in (("kigali", kigali), ("kayonza", kayonza)):
        async with s["client"](s["owner"], s[branch]) as c:
            mine = await _reports(c, w)
            dashboard = (await c.get(f"{API}/reports/branch-dashboard", params=PERIOD)).json()["data"]["stock"]
            low = [r["name"] for r in (await c.get(f"{INV}/products/low-stock")).json()["data"]["items"]]
        assert mine == {k: held if "value" not in k else held * 50 for k in mine}, branch
        assert (dashboard["units"], dashboard["value"]) == (held, held * 50), branch
        assert (low == ["Widget"]) == (held < 4), branch  # reorder level 4


async def test_moving_and_adjusting_stock_shows_the_same_numbers_everywhere(db, monkeypatch):
    s = await _books(db, monkeypatch)
    s["db"] = db
    w = s["widget"].id
    try:
        await _check(s, kigali=22, kayonza=3)
        async with s["client"](s["owner"], s["kigali"]) as c:
            t = (await c.post(f"{INV}/transfers", json={"from_warehouse_id": s["wh"]["kigali"], "to_warehouse_id": s["wh"]["kayonza"],
                                                        "items": [{"product_id": str(w), "product_name": "Widget", "quantity": 4}]})).json()["data"]
            await _check(s, kigali=22, kayonza=3)  # a pending transfer moves nothing
            assert (await c.patch(f"{INV}/transfers/{t['id']}", json={"status": "in_transit"})).status_code == 200
        await _check(s, kigali=18, kayonza=3, on_truck=4)  # dispatched: out of Kigali, not yet in Kayonza
        async with s["client"](s["owner"], s["kayonza"]) as c:
            assert (await c.patch(f"{INV}/transfers/{t['id']}", json={"status": "completed"})).status_code == 200
        await _check(s, kigali=18, kayonza=7)  # received
        async with s["client"](s["owner"], s["kayonza"]) as c:
            assert (await c.post(f"{INV}/products/{w}/restock", json={"qty": 10, "mode": "adjust", "reason": "Recount"})).status_code == 200
            history = (await c.get(f"{INV}/products/{w}/history")).json()["data"]["items"]
            moves = (await c.get(f"{INV}/stock-movements", params={"page_size": 10})).json()["data"]["items"]
        await _check(s, kigali=18, kayonza=10)  # adjusted in Kayonza only
        # Kayonza's own trail shows both the transfer in and the adjustment, with before, after and who
        assert next(h["status"] for h in history if h["type"] == "transfer") == "completed"
        adjusted = next(h for h in history if h["type"] == "product_event")
        assert (adjusted["quantity_change"], adjusted["actor"]) == (3, s["owner"].full_name)
        assert [(m["movement_type"], m["balance_before"], m["balance_after"]) for m in moves][:2] == [("adjustment", 7, 10), ("transfer_in", 3, 7)]
        async with s["client"](s["owner"], s["kigali"]) as c:  # and Kigali's trail never shows Kayonza's adjustment
            assert all(h["type"] != "product_event" for h in (await c.get(f"{INV}/products/{w}/history")).json()["data"]["items"])
    finally:
        app.dependency_overrides.clear()
