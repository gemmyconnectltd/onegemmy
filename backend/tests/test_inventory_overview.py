"""Inventory Overview: figures reconcile with the valuation report, follow the branch, count a transfer once across the business,
build the value trend from the ledger, and show only the alerts that apply. Books: 100 opened in Main, 3 moved to Kayonza, 75 sold."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.core.exceptions import ForbiddenError
from app.main import app
from app.modules.inventory.service.overview import grain_for, inventory_overview
from tests.test_stock_by_branch import INV, _books

pytestmark = pytest.mark.db
TODAY = datetime.now(UTC).date()
PERIOD = {"from_date": (TODAY - timedelta(days=6)).isoformat(), "to_date": TODAY.isoformat()}


async def test_all_branches_reconcile_with_the_valuation_report_and_count_a_transfer_once(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        async with s["client"](s["owner"]) as c:
            o = (await c.get(f"{INV}/reports/overview", params=PERIOD)).json()["data"]
            valuation = (await c.get(f"{INV}/reports/valuation", params={"page_size": 100})).json()["data"]["summary"]
        k = o["kpis"]
        assert k["units"] == 25 == valuation["total_units"] and k["value"] == 1250 == valuation["cost_value"]
        assert (k["low"], k["out"]) == (valuation["low_stock_count"], valuation["out_of_stock_count"])
        assert o["ledger"] is True and o["trend"]["end"] == {"units": 25.0, "value": 1250.0}
        m = o["movements"]
        assert m["transferred"]["units"] == 3 and m["transferred"]["in"] == 3   # across the business the move counts once
        assert m["issued"]["units"] == 75 and m["received"]["units"] == 100
        assert o["top"][0]["value"] == 1250 and o["recent"] and o["recent"][0]["branch"]
    finally:
        app.dependency_overrides.clear()


async def test_one_branch_shows_only_its_stock_and_its_side_of_transfers(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        async with s["client"](s["owner"], s["kayonza"]) as c:
            o = (await c.get(f"{INV}/reports/overview", params=PERIOD)).json()["data"]
        assert o["kpis"]["units"] == 3 and o["kpis"]["value"] == 150
        assert o["movements"]["transferred"] == {"units": 3.0, "count": 1, "in": 3.0, "out": 0.0}
        assert o["movements"]["issued"]["units"] == 0 and all(r["branch"] == "Kayonza" for r in o["recent"])
        async with s["client"](s["keeper"], s["kigali"]) as c:   # a Kayonza keeper may not open Kigali
            assert (await c.get(f"{INV}/reports/overview", params=PERIOD)).status_code == 403
        async with s["client"](s["keeper"]) as c:                # and by default sees only Kayonza
            assert (await c.get(f"{INV}/reports/overview", params=PERIOD)).json()["data"]["kpis"]["units"] == 3
    finally:
        app.dependency_overrides.clear()


async def test_alerts_only_when_they_apply(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        async with s["client"](s["owner"], s["huye"]) as c:      # Huye holds nothing: the widget is out there
            o = (await c.get(f"{INV}/reports/overview", params=PERIOD)).json()["data"]
        kinds = {a["kind"]: a for a in o["alerts"]}
        assert kinds["out"]["count"] == o["kpis"]["out"] >= 1 and f"branch={s['huye'].id}" in kinds["out"]["href"]
        assert "negative" not in kinds and "low" not in kinds
        assert o["health"]["out"] == o["kpis"]["out"]
    finally:
        app.dependency_overrides.clear()


async def test_needs_stock_access(db, monkeypatch):
    s = await _books(db, monkeypatch)
    nobody = SimpleNamespace(tenant_id=s["tenant"].id, is_superuser=False, permissions_names=["orders:read"], branch_ids=None, branch_id=None)
    with pytest.raises(ForbiddenError):
        await inventory_overview(db, nobody, TODAY, TODAY, None)
    app.dependency_overrides.clear()


def test_trend_grain():
    assert [grain_for(d) for d in (1, 62, 63, 366, 367)] == ["day", "day", "week", "week", "month"]
