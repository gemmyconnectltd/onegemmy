"""Adjusting or restocking a product acts on the stock the person is looking at. Working in one branch, "adjust to 5" leaves that
branch holding 5 and no other branch changes; the company total, the branch reports and the audit trail all follow. Books from
test_stock_by_branch: Kigali's Main warehouse holds 22 widgets, Kayonza 3 (company total 25)."""
import pytest
from sqlalchemy import select

from app.main import app
from app.modules.audit.models import AuditLog
from tests.test_stock_by_branch import API, INV, _books, _held

pytestmark = pytest.mark.db


async def test_adjusting_in_a_branch_changes_only_that_branch(db, monkeypatch):
    s = await _books(db, monkeypatch)
    w = s["widget"].id
    try:
        async with s["client"](s["owner"], s["kayonza"]) as c:
            assert (await c.get(f"{INV}/products/{w}")).json()["data"]["stock"] == 3
            r = await c.post(f"{INV}/products/{w}/restock", json={"qty": 5, "mode": "adjust", "reason": "Recount"})
            assert r.status_code == 200 and r.json()["data"]["stock"] == 5  # answered with the branch's own figure
            assert (await c.get(f"{INV}/products/{w}")).json()["data"]["stock"] == 5
        assert await _held(db, s["wh"]["kayonza"], w) == 5 and await _held(db, s["wh"]["kigali"], w) == 22  # Kigali untouched
        async with s["client"](s["owner"], s["kigali"]) as c:
            assert (await c.post(f"{INV}/products/{w}/restock", json={"qty": 30, "mode": "adjust", "reason": "Recount"})).status_code == 200
            assert (await c.post(f"{INV}/products/{w}/restock", json={"qty": 4, "mode": "restock", "reason": "Delivery"})).json()["data"]["stock"] == 34
        assert await _held(db, s["wh"]["kigali"], w) == 34 and await _held(db, s["wh"]["kayonza"], w) == 5
        async with s["client"](s["owner"]) as c:  # every report shows the same numbers
            assert (await c.get(f"{INV}/products/{w}")).json()["data"]["stock"] == 39
            summary = {r["name"]: r["units"] for r in (await c.get(f"{INV}/branches/summary")).json()["data"]["items"]}
            assert summary["Main"] == 34 and summary["Kayonza"] == 5
            by_wh = (await c.get(f"{INV}/warehouses")).json()["data"]["items"]
            assert {x["id"]: x["units_on_hand"] for x in by_wh}[s["wh"]["kayonza"]] == 5
            moves = (await c.get(f"{API}/inventory/stock-movements", params={"movement_type": "adjustment", "page_size": 5})).json()["data"]["items"]
        kayonza = next(m for m in moves if m["warehouse_id"] == s["wh"]["kayonza"])
        assert (kayonza["balance_before"], kayonza["balance_after"]) == (3, 5) and kayonza["user"] == s["owner"].full_name and kayonza["created_at"]
        audit = (await db.scalars(select(AuditLog).where(AuditLog.entity_id == str(w), AuditLog.action == "product.adjusted").order_by(AuditLog.created_at))).all()
        assert [(float(a.changes["before"]["stock"]), float(a.changes["after"]["stock"])) for a in audit] == [(3, 5), (22, 30)]
        assert all(a.actor_user_id == s["owner"].id for a in audit)
    finally:
        app.dependency_overrides.clear()


async def test_on_all_branches_a_warehouse_must_be_chosen(db, monkeypatch):
    s = await _books(db, monkeypatch)
    w = s["widget"].id
    try:
        async with s["client"](s["owner"]) as c:
            r = await c.post(f"{INV}/products/{w}/restock", json={"qty": 20, "mode": "adjust", "reason": "Year-end count"})
            assert r.status_code == 422 and "branch" in r.json()["message"]
            r = await c.post(f"{INV}/products/{w}/restock", json={"qty": 20, "mode": "adjust", "reason": "Count", "warehouse_id": s["wh"]["kayonza"]})
            assert r.status_code == 200 and r.json()["data"]["stock"] == 42  # the company total: Kigali 22 + Kayonza 20
        assert (await _held(db, s["wh"]["kigali"], w), await _held(db, s["wh"]["kayonza"], w)) == (22, 20)
    finally:
        app.dependency_overrides.clear()


async def test_a_branch_user_adjusts_only_their_own_branch(db, monkeypatch):
    s = await _books(db, monkeypatch)
    w = s["widget"].id
    try:
        async with s["client"](s["keeper"]) as c:  # limited to Kayonza
            r = await c.post(f"{INV}/products/{w}/restock", json={"qty": 9, "mode": "adjust", "reason": "Recount"})
            assert r.status_code == 200, r.text
            assert r.json()["data"]["stock"] == 9
            r = await c.post(f"{INV}/products/{w}/restock", json={"qty": 1, "mode": "restock", "reason": "Delivery", "warehouse_id": s["wh"]["kayonza"]})
            assert r.status_code == 200 and r.json()["data"]["stock"] == 10
            stolen = await c.post(f"{INV}/products/{w}/restock", json={"qty": 0, "mode": "adjust", "reason": "Recount", "warehouse_id": s["wh"]["kigali"]})
            assert stolen.status_code == 403
            # the shared product's minimum is every branch's: a branch user sets their own branch's reorder level instead
            assert (await c.patch(f"{INV}/products/{w}", json={"min_stock": 2})).status_code == 403
            assert (await c.put(f"{INV}/products/{w}/stock-by-branch/{s['kayonza'].id}", json={"reorder_level": 2})).status_code == 200
            mine = (await c.get(f"{INV}/products/{w}/stock-by-branch")).json()["data"]["items"]
        assert (await _held(db, s["wh"]["kayonza"], w), await _held(db, s["wh"]["kigali"], w)) == (10, 22)
        assert [(r["name"], r["on_hand"], r["reorder_level"], [x["on_hand"] for x in r["warehouses"]]) for r in mine] == [("Kayonza", 10, 2, [10])]
    finally:
        app.dependency_overrides.clear()


async def test_saving_the_product_form_never_changes_stock(db, monkeypatch):
    s = await _books(db, monkeypatch)
    w = s["widget"].id
    try:
        async with s["client"](s["owner"], s["kayonza"]) as c:
            # the form shows Kayonza's 3: sending that back must not make 3 the company total
            r = await c.patch(f"{INV}/products/{w}", json={"price": 120, "stock": 3})
            assert r.status_code == 422 and "Adjust stock" in r.json()["message"]
            assert (await c.patch(f"{INV}/products/{w}", json={"price": 120})).status_code == 200
        async with s["client"](s["owner"]) as c:
            assert (await c.patch(f"{INV}/products/{w}", json={"price": 130, "stock": 25})).status_code == 200  # unchanged total: ignored
        assert (await _held(db, s["wh"]["kigali"], w), await _held(db, s["wh"]["kayonza"], w)) == (22, 3)
    finally:
        app.dependency_overrides.clear()


async def test_the_product_list_shows_each_branch_warehouse_value_and_last_movement(db, monkeypatch):
    s = await _books(db, monkeypatch)
    w = str(s["widget"].id)
    try:
        async with s["client"](s["owner"], s["kayonza"]) as c:
            assert (await c.post(f"{INV}/products/{w}/restock", json={"qty": 5, "mode": "adjust", "reason": "Recount"})).status_code == 200
        async with s["client"](s["keeper"]) as c:
            listed = (await c.get(f"{INV}/products", params={"per_branch": True, "page_size": 100})).json()["data"]["items"]
        cells = next(p["branch_stock"] for p in listed if p["id"] == w)
        assert len(cells) == 1  # a branch user sees only their own branch
        cell = cells[0]
        assert (cell["quantity"], cell["value"], cell["status"]) == (5, 5 * 50, "ok")
        assert cell["warehouses"] == [{"id": s["wh"]["kayonza"], "name": "Kayonza warehouse", "quantity": 5}]
        assert (cell["last_movement"]["type"], cell["last_movement"]["quantity"], cell["last_movement"]["by"]) == ("adjustment", 2, s["owner"].full_name)
    finally:
        app.dependency_overrides.clear()
