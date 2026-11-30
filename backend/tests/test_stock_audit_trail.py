"""Every stock change keeps its audit trail: the quantity the warehouse held before and after, who did it, and when. The database
fills before/after on insert (whatever code writes the movement) and the ledger stays append-only."""
import uuid
from collections import defaultdict

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app.main import app
from app.modules.inventory.models.warehouse import StockMovement
from tests.test_sales_team import API
from tests.test_stock_by_branch import _books

pytestmark = pytest.mark.db


async def test_an_adjustment_records_previous_and_updated_quantity_user_and_time(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        async with s["client"](s["owner"], s["kigali"]) as c:
            r = await c.post(f"{API}/inventory/products/{s['widget'].id}/restock", json={"qty": 30, "mode": "adjust", "reason": "Recount"})
            assert r.status_code == 200, r.text
            listed = (await c.get(f"{API}/inventory/stock-movements", params={"movement_type": "adjustment", "page_size": 5})).json()["data"]["items"]
        last = listed[0]
        assert last["user"] == s["owner"].full_name and last["created_at"]
        assert last["balance_after"] == last["balance_before"] + last["quantity"]
        # the whole product now holds 30, so the adjusted warehouse holds what the trail says it holds
        held = float((await db.execute(select(text("coalesce(sum(quantity),0)")).select_from(StockMovement).where(
            StockMovement.warehouse_id == uuid.UUID(last["warehouse_id"]), StockMovement.product_id == s["widget"].id))).scalar_one())
        assert last["balance_after"] == held
    finally:
        app.dependency_overrides.clear()


async def test_every_movement_chains_before_to_after_per_warehouse(db, monkeypatch):
    """Transfers, sales and adjustments alike: each movement starts where the previous one in that warehouse ended."""
    s = await _books(db, monkeypatch)
    try:
        rows = (await db.execute(select(StockMovement).where(StockMovement.tenant_id == s["tenant"].id)
                                 .order_by(StockMovement.created_at, StockMovement.seq))).scalars().all()
        assert rows and all(m.balance_before is not None and m.balance_after is not None for m in rows)
        running: dict = defaultdict(float)
        for m in rows:
            key = (m.warehouse_id, m.product_id, m.variant_id)
            assert float(m.balance_before) == running[key]
            running[key] += float(m.quantity)
            assert float(m.balance_after) == running[key]
        kayonza = [m for m in rows if m.warehouse_id == uuid.UUID(s["wh"]["kayonza"])]
        assert [float(m.balance_after) for m in kayonza] == [3.0]           # the transfer in: 0 → 3
    finally:
        app.dependency_overrides.clear()


async def test_the_trail_cannot_be_edited(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        movement = (await db.execute(select(StockMovement).where(StockMovement.tenant_id == s["tenant"].id).limit(1))).scalar_one()
        with pytest.raises(DBAPIError, match="append-only"):
            async with db.begin_nested():
                await db.execute(update(StockMovement).where(StockMovement.id == movement.id).values(balance_after=999))
    finally:
        app.dependency_overrides.clear()
