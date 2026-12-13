"""One rule prices every sale line (app/modules/sales/service/unit_price.py, mirrored in frontend/src/lib/pricing.ts).

Found on production at Depot Technologies, 13 Dec 2026: switching Wholesale → Retail priced a Bundle of 30 kg as one kg
(RWF 4,100 shown for a RWF 42,100 sale). The pure cases are shared with the frontend tests (tests/fixtures/unit_price_cases.json);
the checkout cases run on a real database, rolled back."""
import json
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.exceptions import PriceChangedError
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.unit import Unit
from app.modules.inventory.service import packaging
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import order as orders
from app.modules.sales.service.unit_price import PriceRow, resolve, to_money

CASES = json.loads((Path(__file__).parent / "fixtures" / "unit_price_cases.json").read_text())["cases"]


def _when(value):
    return None if value is None else datetime.fromisoformat(value)


def _resolve(case):
    """Ids, branches, packages and variants are plain names in the fixture; the resolver only compares them."""
    rows = [PriceRow(id=r["id"], mode=r["mode"], amount=r["amount"], variant_id=r.get("variant"), packaging_id=r.get("pkg"),
                     branch_id=r.get("branch"), wholesale_min_qty=None if r.get("min") is None else Decimal(str(r["min"])),
                     valid_from=_when(r.get("valid_from")), valid_to=_when(r.get("valid_to"))) for r in case["rows"]]
    return resolve(rows, mode=case["mode"], qty=case["qty"], branch_id=case["branch"], variant_id=case["variant"],
                   packaging_id=case["packaging"], units_per_package=case["units_per_package"], at=_when(case["at"]),
                   branch_prices=case["branch_prices"])


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_resolver_cases_shared_with_the_frontend(case):
    got = _resolve(case)
    expected = case["expected"]
    if expected is None:
        assert got is None
    else:
        assert (got.amount, got.source, got.price_id) == (expected["amount"], expected["source"], expected["price_id"])
        assert isinstance(got.amount, int)


def test_every_source_is_covered():
    assert {c["expected"]["source"] for c in CASES if c["expected"]} == {"branch", "default", "derived"}


def test_a_package_is_never_priced_as_one_base_unit():
    rows = [PriceRow(id="kg", mode="retail", amount=1000), PriceRow(id="b", mode="wholesale", amount=27000, packaging_id="bundle")]
    for mode in ("retail", "wholesale"):
        assert resolve(rows, mode=mode, packaging_id="bundle", units_per_package=30).amount >= 27000


def test_to_money_keeps_minor_units():
    assert to_money(11000, 0) == Decimal(11000) and str(to_money(1250, 2)) == "12.50"


# ── checkout: the server is the authority ───────────────────────────────────────────────────────────────────────────────────
class Depot:
    pass


async def depot(db) -> Depot:
    """The production test items: Paper (kg) 1,000 with Bundle = 30 kg at 27,000 wholesale; Foil 2,000 with Carton = 6 at 11,000
    (and 10,000 wholesale here); Cups 100 with Pack = 50 at 4,500."""
    from app.modules.accounting.service.account import seed_default_accounts
    from app.modules.inventory.schemas.product import ProductCreate
    from app.modules.inventory.service import product as products
    from app.modules.tenants.models import Branch, Tenant, User
    d = Depot()
    d.t = Tenant(name=f"QA-Depot-{uuid.uuid4().hex[:6]}", slug=uuid.uuid4().hex, currency="RWF", is_active=True, subscription_status="active", wholesale=True)
    db.add(d.t)
    await db.flush()
    d.owner = User(tenant_id=d.t.id, email=f"{uuid.uuid4().hex}@example.test", full_name="QA-Owner", role="owner", hashed_password="x", is_superuser=True)
    d.branch = Branch(tenant_id=d.t.id, name="QA-Main", is_main=True)
    kg, piece, bundle, carton, pack = (Unit(tenant_id=d.t.id, name=n) for n in ("kg", "Piece", "Bundle", "Carton", "Pack"))
    db.add_all([d.owner, d.branch, kg, piece, bundle, carton, pack])
    await db.flush()
    await seed_default_accounts(db, d.t.id)

    async def item(name, price, unit, pack_unit, size, **prices):
        made = await products.create_product(db, d.t.id, ProductCreate(name=name, price=price, cost=price / 2, stock=0, unit_id=unit.id), d.owner)
        listed = await packaging.create(db, d.t.id, d.owner, made.id, {"name": pack_unit.name, "unit_id": pack_unit.id, "units_per_package": size, **prices})
        row = await db.get(Product, made.id)
        row.stock = 600
        await db.flush()
        return made, next(p for p in listed["packages"] if p["name"] == pack_unit.name)

    d.paper, d.bundle = await item("TEST Paper (kg)", 1000, kg, bundle, 30, wholesale_price=27000, wholesale_min_qty=1)
    d.foil, d.carton = await item("TEST Aluminium Foil", 2000, piece, carton, 6, retail_price=11000, wholesale_price=10000, wholesale_min_qty=1)
    d.cups, d.cup_pack = await item("TEST Paper Cup", 100, piece, pack, 50, retail_price=4500)
    return d


def cart(d, *, sent=1.0, cups=11) -> list[OrderItemCreate]:
    """1 Bundle, 1 Carton and 11 loose cups, with whatever price the screen sent (the server ignores it)."""
    return [
        OrderItemCreate(product_id=d.paper.id, product_name=d.paper.name, unit_price=sent, quantity=1, packaging_id=d.bundle["id"], package_quantity=1),
        OrderItemCreate(product_id=d.foil.id, product_name=d.foil.name, unit_price=sent, quantity=1, packaging_id=d.carton["id"], package_quantity=1),
        OrderItemCreate(product_id=d.cups.id, product_name=d.cups.name, unit_price=sent, quantity=cups),
    ]


def checkout(d, mode, expected, **kw):
    return OrderCreate(status="Completed", payment_method="cash", sales_channel=mode, pricing_channel="pos", items=cart(d, **kw),
                       expected_lines_total=expected)


@pytest.mark.db
async def test_the_till_total_is_the_resolver_total_in_both_modes(db):
    d = await depot(db)
    retail = await orders.create_order(db, d.t.id, d.owner.id, checkout(d, "retail", 42100), active_branch_id=d.branch.id)
    assert float(retail.total) == 42100  # 30,000 + 11,000 + 11 × 100: the bundle is 30 kg, never one
    wholesale = await orders.create_order(db, d.t.id, d.owner.id, checkout(d, "wholesale", 38100), active_branch_id=d.branch.id)
    assert float(wholesale.total) == 38100  # 27,000 + 10,000 + 1,100
    assert wholesale.sales_channel == "wholesale"
    line = next(i for i in wholesale.items if i.product_id == d.paper.id)
    assert (line.packaging_id is not None, line.units_per_package, line.package_quantity, line.base_qty) == (True, 30, 1, 30)


@pytest.mark.db
async def test_a_tampered_total_is_refused_with_the_corrected_cart(db):
    d = await depot(db)
    with pytest.raises(PriceChangedError) as refused:
        # The production bug: retail with the bundle and carton priced as one kg and one piece (4,100).
        await orders.create_order(db, d.t.id, d.owner.id, checkout(d, "retail", 4100), active_branch_id=d.branch.id)
    err = refused.value
    assert err.status_code == 409
    assert err.errors["lines_total"] == 42100 and err.errors["sale_mode"] == "retail"
    lines = {(line["packaging_id"] is not None, line["unit_name"]): line for line in err.errors["lines"]}
    assert lines[(True, "Bundle")]["unit_price"] == 30000 and lines[(True, "Bundle")]["base_qty"] == 30
    assert lines[(True, "Carton")]["unit_price"] == 11000
    assert lines[(False, None)]["unit_price"] == 100 and lines[(False, None)]["quantity"] == 11


@pytest.mark.db
async def test_a_tampered_total_is_refused_over_the_api_with_409(db):
    """The same refusal as the till sees it: HTTP 409 with the corrected lines in `errors`."""
    from fastapi import Request

    from app.core.exceptions import app_error_handler
    d = await depot(db)
    try:
        await orders.create_order(db, d.t.id, d.owner.id, checkout(d, "wholesale", 41000), active_branch_id=d.branch.id)
    except PriceChangedError as exc:
        response = await app_error_handler(Request({"type": "http", "method": "POST", "path": "/api/v1/tenants/orders", "headers": []}), exc)
    else:
        pytest.fail("a wrong total was charged")
    body = json.loads(response.body)
    assert response.status_code == 409 and body["errors"]["lines_total"] == 38100 and len(body["errors"]["lines"]) == 3


@pytest.mark.db
async def test_below_the_wholesale_minimum_a_package_sells_at_retail_and_loose_paper_never_at_900(db):
    d = await depot(db)
    await packaging.update(db, d.t.id, d.owner, d.paper.id, d.bundle["id"], {"wholesale_min_qty": 2})
    sale = await orders.create_order(db, d.t.id, d.owner.id, OrderCreate(status="Completed", payment_method="cash", sales_channel="wholesale", pricing_channel="pos",
        items=[OrderItemCreate(product_id=d.paper.id, product_name="Paper", unit_price=1, quantity=1, packaging_id=d.bundle["id"], package_quantity=1),
               OrderItemCreate(product_id=d.paper.id, product_name="Paper", unit_price=900, quantity=2)]), active_branch_id=d.branch.id)
    bundle = next(i for i in sale.items if i.packaging_id)
    loose = next(i for i in sale.items if not i.packaging_id)
    assert bundle.line_total == 30000      # rule c: 30 × 1,000
    assert loose.unit_price == 1000        # rule e: no loose wholesale price, so retail; never 27,000 / 30
    assert all(Decimal(str(i.line_total)) == Decimal(str(i.line_total)).to_integral_value() for i in sale.items)


@pytest.mark.db
async def test_a_manual_price_is_kept_and_counted(db):
    d = await depot(db)
    items = cart(d)
    items[2] = items[2].model_copy(update={"unit_price": 120, "manual_price": True, "line_total": 1320})
    sale = await orders.create_order(db, d.t.id, d.owner.id, OrderCreate(status="Completed", payment_method="cash", pricing_channel="pos", items=items,
                                                                       expected_lines_total=42320), active_branch_id=d.branch.id)
    assert float(sale.total) == 42320
