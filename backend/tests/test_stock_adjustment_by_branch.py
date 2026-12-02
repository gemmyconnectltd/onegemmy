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


async def test_on_all_branches_adjusting_sets_the_company_total(db, monkeypatch):
    s = await _books(db, monkeypatch)
    w = s["widget"].id
    try:
        async with s["client"](s["owner"]) as c:
            r = await c.post(f"{INV}/products/{w}/restock", json={"qty": 20, "mode": "adjust", "reason": "Year-end count"})
            assert r.status_code == 200 and r.json()["data"]["stock"] == 20
        assert await _held(db, s["wh"]["kigali"], w) + await _held(db, s["wh"]["kayonza"], w) == 20
    finally:
        app.dependency_overrides.clear()
