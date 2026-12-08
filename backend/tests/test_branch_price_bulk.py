"""Branch prices: the price list's variant rows, bulk changes with a preview, and the price history. Real database, rolled back.

Covers: variants appear under their product with their own branch cells; a fixed price, a percentage and a reset across
products, variants and chosen branches; the preview saves nothing; one bad cell (below cost, another person's branch) saves
nothing; unrelated branches stay unchanged; History names the source; one business never sees another's history."""
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.exceptions import ValidationError
from app.modules.inventory.models.branch_setting import ProductBranchSetting, VariantBranchSetting
from app.modules.inventory.schemas.branch_pricing import BulkPriceChange, VariantBranchChange
from app.modules.inventory.service import branch_pricing
from app.modules.sales.service import order as order_service
from tests.test_branch_pricing import API, client, sale, setup  # noqa: F401  (the client fixture)
from tests.test_variant_branch_pricing import sell, with_variants

pytestmark = pytest.mark.db


def bulk(products=(), variants=(), branches=(), **kw):
    return BulkPriceChange(product_ids=[p.id for p in products], variant_ids=[v.id for v in variants], branch_ids=[b.id for b in branches], **kw)


async def test_the_price_list_shows_variants_under_their_product(db):
    s = await setup(db)
    shirt, m, _lg = await with_variants(db, s)
    await branch_pricing.set_variant_branches(db, s.owner, shirt.id, [VariantBranchChange(variant_id=m.id, branch_id=s.huye.id, price=D(2600))])
    data = await branch_pricing.price_list(db, s.owner, 0, 50, "QA-", "all")
    row = next(i for i in data["items"] if i["id"] == str(shirt.id))
    assert row["has_variants"] and {v["label"] for v in row["variants"]} == {"M", "L"}
    m_row = next(v for v in row["variants"] if v["id"] == str(m.id))
    assert [c["effective_price"] for c in m_row["branches"]] == [2500, 2600] and m_row["branches"][1]["price"] == 2600
    paper = next(i for i in data["items"] if i["id"] == str(s.paper.id))
    assert paper["variants"] == []
    assert data["summary"]["with_own_price"] == 1  # the T-shirt, through its variant
    only = await branch_pricing.price_list(db, s.owner, 0, 50, "QA-", "differences")
    assert [i["id"] for i in only["items"]] == [str(shirt.id)]


async def test_preview_saves_nothing_then_a_fixed_price_and_a_percentage_are_saved(db):
    s = await setup(db)
    shirt, m, lg = await with_variants(db, s)
    preview = await branch_pricing.bulk_change(db, s.owner, bulk([s.paper, shirt], branches=[s.huye], action="increase_pct", value=D(10)))
    assert preview["saved"] is False and preview["changes"] == 3 and preview["errors"] == 0  # paper + both sizes, in Huye only
    assert (await db.execute(select(ProductBranchSetting).where(ProductBranchSetting.tenant_id == s.t.id))).first() is None
    by = {(r["product"], r["variant"]): r for r in preview["rows"]}
    assert by[("QA-A4 paper", None)]["after"]["price"] == 5500 and by[("QA-T-shirt", "L")]["after"]["price"] == 3080
    saved = await branch_pricing.bulk_change(db, s.owner, bulk([s.paper, shirt], branches=[s.huye], action="increase_pct", value=D(10), preview=False))
    assert saved["saved"] is True
    view = await branch_pricing.product_variant_branches(db, s.owner, shirt.id)
    m_row = next(v for v in view["variants"] if v["id"] == str(m.id))
    assert m_row["branches"][1]["price"] == 2750 and m_row["branches"][0]["price"] is None  # Kigali untouched
    # One variant only, a fixed price; then back to the default.
    await branch_pricing.bulk_change(db, s.owner, bulk(variants=[lg], branches=[s.kigali], action="set", value=D(3000), preview=False))
    assert await branch_pricing.variant_branch_prices(db, s.t.id, s.kigali.id, {m.id, lg.id}) == {lg.id: D(3000)}
    await branch_pricing.bulk_change(db, s.owner, bulk(variants=[lg], branches=[s.kigali], action="reset", preview=False))
    assert await branch_pricing.variant_branch_prices(db, s.t.id, s.kigali.id, {lg.id}) == {}
    # The till charges what was saved.
    sold = await order_service.create_order(db, s.t.id, s.owner.id, sell(shirt, m, 2500).model_copy(update={"amount_paid": 2750}), active_branch_id=s.huye.id)
    assert float(sold.items[0].unit_price) == 2750


async def test_one_bad_cell_saves_nothing(db, client):  # noqa: F811
    s = await setup(db)
    shirt, _m, _ = await with_variants(db, s)
    request = bulk([s.paper, shirt], branches=[s.kigali, s.huye], action="set", value=D(2000))  # below paper's cost (3,600)
    preview = await branch_pricing.bulk_change(db, s.owner, request)
    assert preview["errors"] == 2 and all(r["error"].startswith("Below cost") for r in preview["rows"] if r["product"] == "QA-A4 paper")
    with pytest.raises(ValidationError, match="2 of the changes can't be saved.*Nothing was saved"):
        await branch_pricing.bulk_change(db, s.owner, request.model_copy(update={"preview": False}))
    assert (await db.execute(select(VariantBranchSetting).where(VariantBranchSetting.tenant_id == s.t.id))).first() is None
    # A manager limited to Huye can't include Kigali.
    async with client(s.store) as c:
        r = await c.post(f"{API}/branch-prices/bulk", json={"product_ids": [str(s.paper.id)], "branch_ids": [str(s.kigali.id), str(s.huye.id)], "action": "unavailable"})
        assert r.status_code == 200, r.text
        assert [x["error"] for x in r.json()["data"]["rows"]] == ["You can't change prices in QA-Kigali", None]


async def test_availability_in_bulk_and_the_history(db, client):  # noqa: F811
    s = await setup(db)
    shirt, _m, lg = await with_variants(db, s)
    await branch_pricing.bulk_change(db, s.owner, bulk(variants=[lg], branches=[s.huye], action="unavailable", preview=False))
    with pytest.raises(ValidationError, match=r"Not sold in this branch: QA-T-shirt \(L\)"):
        await order_service.create_order(db, s.t.id, s.owner.id, sell(shirt, lg, 2800), active_branch_id=s.huye.id)
    await branch_pricing.bulk_change(db, s.owner, bulk([s.paper], branches=[s.huye], action="set", value=D(5600), preview=False))
    history = await branch_pricing.price_history(db, s.owner, None, 0, 20)
    assert history["total"] == 2
    latest, first = history["items"]
    assert latest["product"] == "QA-A4 paper" and latest["source"] == "Bulk change" and latest["by"] == "QA-Owner"
    assert latest["changes"] == [{"variant": None, "branch": "QA-Huye", "before": {"sold": True, "price": "default", "wholesale": "default"}, "after": {"sold": True, "price": 5600.0, "wholesale": "default"}}]
    assert first["changes"][0]["variant"] == "L" and first["changes"][0]["after"]["sold"] is False
    only_shirt = await branch_pricing.price_history(db, s.owner, shirt.id, 0, 20)
    assert [i["product"] for i in only_shirt["items"]] == ["QA-T-shirt"]
    other = await setup(db)
    assert (await branch_pricing.price_history(db, other.owner, None, 0, 20))["total"] == 0
    async with client(s.cashier) as c:
        assert (await c.get(f"{API}/branch-prices/history")).status_code == 403
        assert (await c.post(f"{API}/branch-prices/bulk", json={"product_ids": [str(s.paper.id)], "branch_ids": [str(s.huye.id)], "action": "reset"})).status_code == 403
    async with client(s.owner) as c:
        r = await c.post(f"{API}/branch-prices/bulk", json={"product_ids": [str(s.paper.id)], "branch_ids": [str(s.kigali.id)], "action": "set", "value": 5200})
        assert r.status_code == 200 and r.json()["data"]["changes"] == 1 and r.json()["data"]["saved"] is False


def test_names_are_plain():
    assert branch_pricing.variant_label(SimpleNamespace(attributes={"Power": "65W", "Colour": ""}, sku="X")) == "65W"
    assert branch_pricing.variant_label(SimpleNamespace(attributes={}, sku=None)) == "Variant"


async def test_costs_stay_hidden_from_people_without_see_cost_prices(db, client):  # noqa: F811
    """The Store Manager manages branch prices but may not see costs: every branch-price answer carries no cost, and a price
    below cost is refused without saying what the cost is."""
    s = await setup(db)
    shirt, m, _ = await with_variants(db, s)
    async with client(s.store) as c:
        listing = (await c.get(f"{API}/branch-prices", params={"search": "QA-"})).json()["data"]["items"]
        assert listing and all(i["cost"] is None and all(v["cost"] is None for v in i["variants"]) for i in listing)
        assert (await c.get(f"{API}/products/{s.paper.id}/branches")).json()["data"]["cost"] is None
        assert all(v["cost"] is None for v in (await c.get(f"{API}/products/{shirt.id}/variant-branches")).json()["data"]["variants"])
        below = await c.put(f"{API}/products/{shirt.id}/variant-branches",
                            json={"changes": [{"variant_id": str(m.id), "branch_id": str(s.huye.id), "price": 1000}]})
        assert below.status_code == 422 and below.json()["message"].endswith("is below cost.") and "1,500" not in below.json()["message"]
        r = await c.post(f"{API}/branch-prices/bulk", json={"product_ids": [str(s.paper.id)], "branch_ids": [str(s.huye.id)], "action": "set", "value": 1000})
        assert r.status_code == 200, r.text
        preview = r.json()["data"]
        assert preview["rows"][0]["error"] == "Below cost" and "3,600" not in str(preview)
    async with client(s.owner) as c:  # the owner sees them
        assert (await c.get(f"{API}/products/{s.paper.id}/branches")).json()["data"]["cost"] == 3600
