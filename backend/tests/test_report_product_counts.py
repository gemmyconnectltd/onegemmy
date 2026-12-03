"""Every stock report says how many products there are, how many are in stock, low and out, for the branches in view.
Books from test_stock_by_branch: one active product (the widget, reorder level 4); Kigali (Main) holds 22, Kayonza 3, Huye 0."""
from datetime import UTC, datetime

import pytest

from app.main import app
from tests.test_stock_by_branch import API, _books

pytestmark = pytest.mark.db
TODAY = datetime.now(UTC).date().isoformat()


async def test_reports_count_products_in_stock_low_and_out_per_branch(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        seen = {}
        for name, branch in (("all", None), ("kigali", s["kigali"]), ("kayonza", s["kayonza"]), ("huye", s["huye"])):
            async with s["client"](s["owner"], branch) as c:
                ops = (await c.get(f"{API}/reports/operations", params={"from_date": TODAY, "to_date": TODAY})).json()["data"]["inventory"]
                params = {"from_date": TODAY, "to_date": TODAY, **({"branch_id": str(branch.id)} if branch else {})}
                daily = (await c.get(f"{API}/reports/daily-branches", params=params)).json()["data"]["products"]
            seen[name] = ((ops["products"], ops["in_stock"], ops["low_stock"], ops["out_of_stock"]), daily)
        assert seen["all"] == ((1, 1, 0, 0), {"products": 1, "in_stock": 1, "low": 0, "out": 0})
        assert seen["kigali"] == ((1, 1, 0, 0), {"products": 1, "in_stock": 1, "low": 0, "out": 0})
        assert seen["kayonza"] == ((1, 1, 1, 0), {"products": 1, "in_stock": 1, "low": 1, "out": 0})  # 3 at or below 4
        assert seen["huye"] == ((1, 0, 0, 1), {"products": 1, "in_stock": 0, "low": 0, "out": 1})
    finally:
        app.dependency_overrides.clear()
