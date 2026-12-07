"""Cost prices reach only the owner, administrators and roles granted cost_prices:read."""
import json
import uuid
from types import SimpleNamespace

import pytest

from app.core import cost_visibility as cv
from app.core.response import paginated_response, success_response
from app.modules.inventory.schemas.product import ProductUpdate
from app.modules.tenants.service.role import _EXPLICIT_RESOURCES, default_role_permissions


def person(role="member", grants=(), owner=False, tenant=True):
    return SimpleNamespace(tenant_id=uuid.uuid4() if tenant else None, is_superuser=owner, role=role, permissions_names=list(grants))


def body(response):
    return json.loads(response.body)


@pytest.fixture(autouse=True)
def _fresh_decision():
    token = cv._hide.set(False)
    yield
    cv._hide.reset(token)


def test_who_sees_cost_prices():
    assert cv.can_see_costs(person(owner=True))
    assert cv.can_see_costs(person(role="admin"))
    assert cv.can_see_costs(person(grants=["cost_prices:read"]))
    assert cv.can_see_costs(person(tenant=False))  # Pesaa staff
    assert not cv.can_see_costs(person(role="Cashier", grants=["items:read", "pos:create"]))


def test_costs_are_removed_from_inventory_responses_for_others():
    product = {"id": "p", "name": "Milk", "price": 800, "cost": 600, "variants": [{"id": "v", "price": 900, "cost": 650}]}
    cv.decide_for_request(person(role="Cashier"), "/inventory/products")
    data = body(success_response(data=product))["data"]
    assert data["cost"] is None and data["variants"][0]["cost"] is None
    assert data["price"] == 800 and data["variants"][0]["price"] == 900
    page = body(paginated_response([{"cost": 1, "margin": 2, "margin_pct": 3, "cost_value": 4, "retail_value": 5}], 1, 1, 20))["data"]
    assert page["items"][0] == {"cost": None, "margin": None, "margin_pct": None, "cost_value": None, "retail_value": 5}


def test_costs_stay_for_people_allowed_and_outside_the_scoped_apis():
    cv.decide_for_request(person(grants=["cost_prices:read"]), "/inventory/products")
    assert body(success_response(data={"cost": 600}))["data"]["cost"] == 600
    cv.decide_for_request(person(role="admin"), "/reports/overview")
    assert body(success_response(data={"margin": 5}))["data"]["margin"] == 5
    # Purchasing keeps its figures: recording what a purchase cost is that job.
    cv.decide_for_request(person(role="Purchasing Manager"), "/procurement/purchases")
    assert body(success_response(data={"unit_cost": 40}))["data"]["unit_cost"] == 40


class _Db:
    """Collects audit rows; commit is a no-op."""
    def __init__(self):
        self.rows = []

    def add(self, row):
        self.rows.append(row)

    async def flush(self):
        pass

    async def commit(self):
        pass


@pytest.fixture
def db(monkeypatch):
    fake = _Db()

    async def record_audit(_db, **kw):
        fake.rows.append(kw)
    import app.modules.audit.service as audit
    monkeypatch.setattr(audit, "record_audit", record_audit)
    return fake


async def test_only_people_allowed_can_enter_or_change_a_cost(db):
    from app.core.exceptions import ForbiddenError
    from app.modules.inventory.schemas.product import ProductBulkCreate, ProductCreate
    # An empty or zero cost from someone who may not change costs is ignored: the cost stays as it is.
    stale = ProductUpdate(name="Milk", cost=0)
    await cv.guard_cost_input(db, person(role="Cashier"), stale, "product update")
    assert "cost" not in stale.model_dump(exclude_unset=True) and db.rows == []
    # A real figure is refused and recorded, on an edit, a new product and an import alike.
    for data in (ProductUpdate(cost=650), ProductCreate(name="Milk", price=800, cost=600),
                 ProductBulkCreate(items=[{"name": "Milk", "price": 800}, {"name": "Rice", "price": 900, "cost": 700}])):
        with pytest.raises(ForbiddenError):
            await cv.guard_cost_input(db, person(role="Branch Manager", grants=["cost_prices:read"]), data, "test")
    assert [r["action"] for r in db.rows] == ["cost_prices.change_refused"] * 3
    # Seeing costs is not enough to change them; the change permission, owners and administrators are.
    for who in (person(grants=["cost_prices:update"]), person(role="admin"), person(owner=True)):
        allowed = ProductUpdate(name="Milk", cost=650)
        await cv.guard_cost_input(db, who, allowed, "product update")
        assert allowed.model_dump(exclude_unset=True)["cost"] == 650


async def test_a_refused_cost_screen_is_recorded(db):
    from app.core.exceptions import ForbiddenError
    with pytest.raises(ForbiddenError):
        await cv.refuse_view(db, person(role="Cashier"), "stock valuation export")
    assert db.rows[0]["action"] == "cost_prices.view_refused"
    await cv.refuse_view(db, person(grants=["cost_prices:read"]), "stock valuation export")
    assert len(db.rows) == 1


def test_only_the_people_running_the_business_get_cost_prices_by_default():
    """Seen by Owner/CEO, General Manager and Operations Manager (plus administrators); changed only by Owner/CEO and Operations."""
    assert "cost_prices" in _EXPLICIT_RESOURCES
    catalog = [SimpleNamespace(name=f"{r}:{a}", resource=r, action=a)
               for r, a in [("cost_prices", "read"), ("cost_prices", "update"), ("items", "read"), ("items", "update")]]
    roles = default_role_permissions(catalog)
    holders = lambda name: sorted(role for role, perms in roles.items() if any(p.name == name for p in perms))
    assert holders("cost_prices:read") == ["Admin", "General Manager", "Operations Manager", "Owner/CEO"]
    assert holders("cost_prices:update") == ["Admin", "Operations Manager", "Owner/CEO"]


def test_profit_figures_and_report_downloads_hide_costs():
    """Gross profit and cost of goods reveal the cost, so they are blanked like the cost itself; a report download leaves out
    the cost columns, lines and totals for people who may not see costs."""
    from app.core.cost_visibility import COST_KEYS, _hide, redact
    assert {"gross_profit", "gross_margin", "cogs", "cost_of_goods"} <= COST_KEYS
    token = _hide.set(True)
    try:
        assert redact({"revenue": 10, "cogs": 6, "gross_profit": 4, "net_profit": 1}) == {"revenue": 10, "cogs": None, "gross_profit": None, "net_profit": 1}
    finally:
        _hide.reset(token)


async def test_a_report_download_leaves_costs_out(monkeypatch):
    from app.core.cost_visibility import _hide
    from app.modules.reporting.service import export

    async def fake(*_a, **_k):
        meta = {"columns": [export.col("name", "Name"), export.col("sales", "Sales"), export.col("cost", "Cost"), export.col("gross_profit", "Gross profit")],
                "totals": {"Net sales (no VAT)": 100, "Gross profit": 40, "Stock value at cost (today)": 900}}
        rows = [{"name": "Phones", "sales": 100, "cost": 60, "gross_profit": 40, "margin": 40.0},
                {"name": "Cost of goods sold", "amount": 60}, {"name": "Net profit", "amount": 10}]
        return meta, rows
    monkeypatch.setattr(export, "_build", fake)
    token = _hide.set(True)
    try:
        meta, rows = await export.build(None, None, "sales", None, None, None)
    finally:
        _hide.reset(token)
    assert [c["key"] for c in meta["columns"]] == ["name", "sales"]
    assert meta["totals"] == {"Net sales (no VAT)": 100}
    assert rows == [{"name": "Phones", "sales": 100, "cost": None, "gross_profit": None, "margin": None}, {"name": "Net profit", "amount": 10}]
    shown, _ = await export.build(None, None, "sales", None, None, None)  # someone who may see costs gets everything
    assert "cost" in [c["key"] for c in shown["columns"]]
