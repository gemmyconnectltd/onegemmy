"""Stock locations have a kind. A branch sells from its own store first, so stock moved from the branch's warehouse to its shop floor is
what the till sells. Existing locations stay warehouses: nothing changes until someone adds a store. Books from test_stock_by_branch:
Kigali's Main warehouse holds 22 widgets, Kayonza 3."""
import pytest

from app.main import app
from tests.test_stock_by_branch import API, INV, _books, _held

pytestmark = pytest.mark.db


async def test_a_branch_sells_from_its_store_and_locations_show_kind_and_value(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        async with s["client"](s["owner"], s["kigali"]) as c:
            assert (await c.post(f"{INV}/warehouses", json={"name": "Kigali shelf", "branch_id": str(s["kigali"].id), "kind": "shelf"})).status_code == 422
            store = (await c.post(f"{INV}/warehouses", json={"name": "Kigali shop floor", "branch_id": str(s["kigali"].id), "kind": "store"})).json()["data"]
            assert store["kind"] == "store" and store["stock_value"] == 0
            t = (await c.post(f"{INV}/transfers", json={"from_warehouse_id": s["wh"]["kigali"], "to_warehouse_id": store["id"],
                                                        "items": [{"product_id": str(s["widget"].id), "product_name": "Widget", "quantity": 5}]})).json()["data"]
            assert t["created_by_name"] == s["owner"].full_name
            assert (await c.patch(f"{INV}/transfers/{t['id']}", json={"status": "completed"})).status_code == 200
            assert (await c.patch(f"{INV}/transfers/{t['id']}", json={"status": "in_transit"})).status_code == 422  # a finished transfer never moves again
            assert (await c.post(f"{API}/sales/orders", json=s["sale"](2))).status_code == 201
            listed = {w["name"]: w for w in (await c.get(f"{INV}/warehouses")).json()["data"]["items"]}
        assert await _held(db, store["id"], s["widget"].id) == 3 and await _held(db, s["wh"]["kigali"], s["widget"].id) == 17
        assert listed["Kigali shop floor"]["kind"] == "store" and listed["Kigali shop floor"]["stock_value"] == 3 * 50
        assert all(w["kind"] == "warehouse" for n, w in listed.items() if n != "Kigali shop floor")
    finally:
        app.dependency_overrides.clear()


async def test_a_backroom_never_sells_and_editing_keeps_its_kind(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        async with s["client"](s["owner"], s["kigali"]) as c:
            store = (await c.post(f"{INV}/warehouses", json={"name": "Backroom", "branch_id": str(s["kigali"].id), "kind": "storage"})).json()["data"]
            assert (await c.patch(f"{INV}/warehouses/{store['id']}", json={"description": "Behind the counter"})).json()["data"]["kind"] == "storage"
            assert (await c.post(f"{API}/sales/orders", json=s["sale"](1))).status_code == 201  # storage never sells: Main does
        assert await _held(db, s["wh"]["kigali"], s["widget"].id) == 21
    finally:
        app.dependency_overrides.clear()


async def test_a_branch_keeper_can_pick_any_destination_location_but_sees_no_quantities(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        async with s["client"](s["keeper"]) as c:
            own = (await c.get(f"{INV}/warehouses")).json()["data"]["items"]
            every = (await c.get(f"{INV}/transfers/destinations", params={"locations": True})).json()["data"]
        assert [w["id"] for w in own] == [s["wh"]["kayonza"]]
        assert {w["id"] for w in every} == set(s["wh"].values()) and all(set(w) == {"id", "name", "branch_id", "branch_name", "kind"} for w in every)
    finally:
        app.dependency_overrides.clear()
