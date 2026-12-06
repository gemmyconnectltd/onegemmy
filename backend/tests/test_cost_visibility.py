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


def test_an_edit_by_someone_who_cannot_see_costs_leaves_the_cost_alone():
    hidden = ProductUpdate(name="Milk", cost=0)
    cv.keep_cost_unchanged(person(role="Cashier"), hidden)
    assert "cost" not in hidden.model_dump(exclude_unset=True)
    allowed = ProductUpdate(name="Milk", cost=650)
    cv.keep_cost_unchanged(person(role="admin"), allowed)
    assert allowed.model_dump(exclude_unset=True)["cost"] == 650


def test_only_roles_that_run_the_business_get_cost_prices_by_default():
    assert "cost_prices" in _EXPLICIT_RESOURCES
    catalog = [SimpleNamespace(name=f"{r}:{a}", resource=r, action=a) for r, a in [("cost_prices", "read"), ("items", "read"), ("items", "update")]]
    roles = default_role_permissions(catalog)
    holders = sorted(name for name, perms in roles.items() if any(p.name == "cost_prices:read" for p in perms))
    assert holders == ["Admin", "General Manager", "Owner/CEO"]
