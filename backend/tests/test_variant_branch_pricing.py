"""Variants per branch: each variant can have its own price in a branch and be switched off there on its own, on a real
database in a rolled-back transaction. Reuses the businesses, branches and people of test_branch_pricing.

Covers: the variants × branches view (global values apart from branch ones), saving prices and switching a variant off in one
branch only, the price rules, who may change which branch, the till list, the barcode scan, the server price on a sale,
refusing a switched-off variant on a sale, that changing the variant's own price leaves branch prices alone, History, and
that one business never affects another."""
import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.modules.audit.models import AuditLog
from app.modules.inventory.models.branch_setting import VariantBranchSetting
from app.modules.inventory.models.variant import ProductVariant
from app.modules.inventory.schemas.branch_pricing import BranchSettingIn, VariantBranchChange
from app.modules.inventory.service import branch_pricing
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import order as order_service
from tests.test_branch_pricing import API, client, setup  # noqa: F401  (the client fixture)

pytestmark = pytest.mark.db


async def with_variants(db, s):
    """QA-T-shirt with two sizes: M (2,500, cost 1,500) and L (2,800, cost 1,700)."""
    shirt = s.banner
    shirt.name, shirt.has_variants, shirt.price, shirt.cost = "QA-T-shirt", True, 2500, 1500
    m = ProductVariant(product_id=shirt.id, sku=f"QA-M-{uuid.uuid4().hex[:6]}", barcode=f"QAM{uuid.uuid4().hex[:8]}",
                       attributes={"Size": "M"}, price=2500, cost=1500, stock=10)
    lg = ProductVariant(product_id=shirt.id, sku=f"QA-L-{uuid.uuid4().hex[:6]}", attributes={"Size": "L"}, price=2800, cost=1700, stock=5)
    db.add_all([m, lg])
    await db.flush()
    return shirt, m, lg


def sell(product, variant, price):
    return OrderCreate(status="Completed", amount_paid=price, payment_method="cash",
                       items=[OrderItemCreate(product_id=product.id, variant_id=variant.id, product_name=product.name, unit_price=price, quantity=1)])


async def test_the_view_keeps_global_and_branch_values_apart(db):
    s = await setup(db)
    shirt, m, lg = await with_variants(db, s)
    view = await branch_pricing.product_variant_branches(db, s.owner, shirt.id)
    assert [b["name"] for b in view["branches"]] == ["QA-Kigali", "QA-Huye"]
    by_label = {v["label"]: v for v in view["variants"]}
    assert set(by_label) == {"M", "L"}
    first = by_label["M"]
    assert first["price"] == 2500 and first["sku"] == m.sku and first["attributes"] == {"Size": "M"}  # global
    assert first["branches"][1] == {"branch_id": str(s.huye.id), "is_available": True, "price": None, "effective_price": 2500, "stock": None, "wholesale_price": None, "effective_wholesale": None}


async def test_a_variant_gets_its_own_price_and_is_switched_off_in_one_branch_only(db):
    s = await setup(db)
    shirt, m, lg = await with_variants(db, s)
    view = await branch_pricing.set_variant_branches(db, s.owner, shirt.id, [
        VariantBranchChange(variant_id=m.id, branch_id=s.huye.id, price=D(2600)),
        VariantBranchChange(variant_id=lg.id, branch_id=s.huye.id, is_available=False),
    ])
    by_id = {v["id"]: v for v in view["variants"]}
    m_row, l_row = by_id[str(m.id)], by_id[str(lg.id)]
    assert m_row["branches"][1]["price"] == 2600 and m_row["branches"][1]["effective_price"] == 2600
    assert m_row["branches"][0]["effective_price"] == 2500  # Kigali keeps the variant's own price
    assert l_row["branches"][1]["is_available"] is False and l_row["branches"][0]["is_available"] is True  # off in Huye only
    # The same as the variant's own price follows it (no row), so changing the variant's price later moves that branch too.
    await branch_pricing.set_variant_branches(db, s.owner, shirt.id, [VariantBranchChange(variant_id=m.id, branch_id=s.huye.id, price=D(2500))])
    rows = (await db.execute(select(VariantBranchSetting).where(VariantBranchSetting.tenant_id == s.t.id))).scalars().all()
    assert [(r.variant_id, r.is_available) for r in rows] == [(lg.id, False)]
    log = (await db.execute(select(AuditLog).where(AuditLog.tenant_id == s.t.id, AuditLog.action == "product.variant_branch_price")
                            .order_by(AuditLog.created_at))).scalars().first()
    assert log.entity_id == str(shirt.id) and "M · QA-Huye: price default → 2600.0" in log.summary


async def test_price_rules_and_unknown_variants(db):
    s = await setup(db)
    shirt, m, _ = await with_variants(db, s)
    with pytest.raises(ValidationError, match=r"^Price of QA-T-shirt \(M\) in QA-Huye \(RWF 1,000\) is below cost \(RWF 1,500\)\.$"):
        await branch_pricing.set_variant_branches(db, s.owner, shirt.id, [VariantBranchChange(variant_id=m.id, branch_id=s.huye.id, price=D(1000))])
    with pytest.raises(ValidationError, match="must be more than RWF 0"):
        await branch_pricing.set_variant_branches(db, s.owner, shirt.id, [VariantBranchChange(variant_id=m.id, branch_id=s.huye.id, price=D(0))])
    with pytest.raises(NotFoundError, match="A variant was not found on this product"):
        await branch_pricing.set_variant_branches(db, s.owner, s.paper.id, [VariantBranchChange(variant_id=m.id, branch_id=s.huye.id, price=D(3000))])


async def test_people_change_only_what_they_may(db, client):  # noqa: F811
    s = await setup(db)
    shirt, m, _ = await with_variants(db, s)
    huye = {"changes": [{"variant_id": str(m.id), "branch_id": str(s.huye.id), "price": 2700}]}
    kigali = {"changes": [{"variant_id": str(m.id), "branch_id": str(s.kigali.id), "price": 2700}]}
    async with client(s.store) as c:  # limited to Huye
        assert (await c.put(f"{API}/products/{shirt.id}/variant-branches", json=huye)).status_code == 200
        other = await c.put(f"{API}/products/{shirt.id}/variant-branches", json=kigali)
        assert other.status_code == 403 and other.json()["message"] == "You can only change prices for QA-Huye"
        editable = {b["name"]: b["editable"] for b in (await c.get(f"{API}/products/{shirt.id}/variant-branches")).json()["data"]["branches"]}
        assert editable == {"QA-Kigali": False, "QA-Huye": True}
    async with client(s.cashier) as c:
        assert (await c.get(f"{API}/products/{shirt.id}/variant-branches")).status_code == 403
        assert (await c.put(f"{API}/products/{shirt.id}/variant-branches", json=huye)).status_code == 403
    with pytest.raises(ForbiddenError):
        await branch_pricing.set_variant_branches(db, s.cashier, shirt.id, [VariantBranchChange(variant_id=m.id, branch_id=s.huye.id, price=D(2700))])


async def test_the_till_sale_and_scan_use_the_branch_settings(db, client):  # noqa: F811
    s = await setup(db)
    shirt, m, lg = await with_variants(db, s)
    await branch_pricing.set_variant_branches(db, s.owner, shirt.id, [
        VariantBranchChange(variant_id=m.id, branch_id=s.huye.id, price=D(2600)),
        VariantBranchChange(variant_id=lg.id, branch_id=s.huye.id, is_available=False),
    ])
    async with client(s.cashier) as c:  # works in Huye
        till = (await c.get(f"{API}/products", params={"for_sale": True, "search": "QA-T-shirt"})).json()["data"]["items"]
        assert [(v["attributes"]["Size"], v["price"]) for v in till[0]["variants"]] == [("M", 2600)]  # L is off here
        scan = (await c.get(f"{API}/products/barcode/{m.barcode}")).json()["data"]
        assert scan["price"] == 2600
    # The server's price, not the one sent; L is refused in Huye but sells in Kigali at its own price.
    sold = await order_service.create_order(db, s.t.id, s.owner.id, sell(shirt, m, 2000).model_copy(update={"amount_paid": 2600}), active_branch_id=s.huye.id)
    assert float(sold.items[0].unit_price) == 2600
    with pytest.raises(ValidationError, match=r"Not sold in this branch: QA-T-shirt \(L\)"):
        await order_service.create_order(db, s.t.id, s.owner.id, sell(shirt, lg, 2800), active_branch_id=s.huye.id)
    kigali = await order_service.create_order(db, s.t.id, s.owner.id, sell(shirt, lg, 2800), active_branch_id=s.kigali.id)
    assert float(kigali.items[0].unit_price) == 2800


async def test_hiding_the_product_still_hides_every_variant(db):
    s = await setup(db)
    shirt, m, _ = await with_variants(db, s)
    await branch_pricing.set_product_branches(db, s.owner, shirt.id, [BranchSettingIn(branch_id=s.huye.id, is_available=False)])
    view = await branch_pricing.product_variant_branches(db, s.owner, shirt.id)
    assert {b["name"]: b["product_hidden"] for b in view["branches"]} == {"QA-Kigali": False, "QA-Huye": True}
    with pytest.raises(ValidationError, match="Not sold in this branch: QA-T-shirt"):
        await order_service.create_order(db, s.t.id, s.owner.id, sell(shirt, m, 2500), active_branch_id=s.huye.id)


async def test_changing_the_variant_itself_leaves_branch_prices_alone(db):
    s = await setup(db)
    shirt, m, _ = await with_variants(db, s)
    await branch_pricing.set_variant_branches(db, s.owner, shirt.id, [VariantBranchChange(variant_id=m.id, branch_id=s.huye.id, price=D(2600))])
    m.price, m.attributes = 2550, {"Size": "Medium"}  # a global change
    await db.flush()
    view = await branch_pricing.product_variant_branches(db, s.owner, shirt.id)
    row = next(v for v in view["variants"] if v["id"] == str(m.id))
    assert row["label"] == "Medium" and row["branches"][1]["price"] == 2600 and row["branches"][0]["effective_price"] == 2550


async def test_one_business_never_affects_another(db):
    a, b = await setup(db), await setup(db)
    shirt, m, _ = await with_variants(db, a)
    await branch_pricing.set_variant_branches(db, a.owner, shirt.id, [VariantBranchChange(variant_id=m.id, branch_id=a.huye.id, is_available=False)])
    with pytest.raises(NotFoundError):
        await branch_pricing.product_variant_branches(db, b.owner, shirt.id)
    with pytest.raises(NotFoundError):
        await branch_pricing.set_variant_branches(db, b.owner, shirt.id, [VariantBranchChange(variant_id=m.id, branch_id=b.huye.id, price=D(3000))])
    assert await branch_pricing.hidden_variants(db, b.t.id, b.huye.id, {m.id}) == set()
