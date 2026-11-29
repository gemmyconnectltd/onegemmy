"""The branch dashboard shows one branch's own figures only, from the same services as the detailed reports, and refuses a branch
the person isn't assigned to. Uses the stock-by-branch books: Kigali (main) sold 75 widgets at 100 and holds 22; Kayonza holds 3
(transferred in, not sold); Huye holds nothing."""
import uuid
from datetime import UTC, datetime

import pytest

from app.main import app
from app.modules.accounting.models.expense import Expense
from tests.test_sales_team import API
from tests.test_stock_by_branch import _books

pytestmark = pytest.mark.db
TODAY = datetime.now(UTC).date().isoformat()
PERIOD = {"from_date": TODAY, "to_date": TODAY}


async def _dash(c):
    r = await c.get(f"{API}/reports/branch-dashboard", params=PERIOD)
    return r.status_code, r.json().get("data")


async def test_each_branch_shows_only_its_own_figures(db, monkeypatch):
    s = await _books(db, monkeypatch)
    db.add(Expense(tenant_id=s["tenant"].id, branch_id=s["kayonza"].id, category="Rent", title="Kayonza rent", reference=f"EXP-{uuid.uuid4().hex[:6]}", amount=40,
                   expense_date=datetime.now(UTC).date(), status="Approved"))
    await db.flush()
    try:
        async with s["client"](s["owner"], s["kigali"]) as c:
            code, kigali = await _dash(c)
        async with s["client"](s["owner"], s["kayonza"]) as c:
            _, kayonza = await _dash(c)
            # the drill-down reports give the same numbers for the same branch
            valuation = (await c.get(f"{API}/inventory/reports/valuation")).json()["data"]["summary"]
        assert code == 200 and kigali["branch"]["name"] == "Main" and kayonza["branch"]["name"] == "Kayonza"

        assert kigali["sales"]["status"] == "ok" and kigali["sales"]["count"] == 1 and kigali["sales"]["total"] == 7500
        assert kayonza["sales"]["count"] == 0 and kayonza["sales"]["total"] == 0          # the transfer in is not a sale
        assert kigali["stock"]["units"] == 22 and kayonza["stock"]["units"] == 3            # the transfer moved stock, nothing doubled
        assert kayonza["stock"]["value"] == valuation["cost_value"] == 150
        assert kayonza["expenses"]["total"] == 40 and kayonza["expenses"]["categories"][0]["name"] == "Rent"
        assert kigali["expenses"]["total"] == 0                                              # Kayonza's rent never shows in Kigali
        assert float(kigali["profit"]["revenue"]) > 0 and float(kayonza["profit"]["revenue"]) == 0
        assert kigali["deposits"] == {"status": "not_tracked"}                               # not tracked in PESAA: no invented number
        assert kigali["debts"]["status"] == "ok" and kigali["cash"]["status"] == "ok"
    finally:
        app.dependency_overrides.clear()


async def test_a_branch_the_person_is_not_assigned_to_is_refused(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        async with s["client"](s["keeper"], s["kigali"]) as c:           # Kayonza's keeper asks for Kigali by changing the header
            code, _ = await _dash(c)
            assert code == 403
        async with s["client"](s["keeper"]) as c:                        # their own branch is fine
            code, data = await _dash(c)
            assert code == 200 and data["branch"]["id"] == str(s["kayonza"].id) and data["sales"]["count"] == 0
    finally:
        app.dependency_overrides.clear()


async def test_without_a_branch_there_is_no_branch_dashboard(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        async with s["client"](s["owner"]) as c:                         # "All branches" is the main dashboard, not a branch
            code, _ = await _dash(c)
            assert code == 422 or code == 400
        async with s["client"](s["owner"], N(id=uuid.uuid4())) as c:     # a branch of no business
            code, _ = await _dash(c)
            assert code in (403, 404)
    finally:
        app.dependency_overrides.clear()


class N:
    def __init__(self, **kw):
        self.__dict__.update(kw)


async def test_sections_the_person_may_not_see_are_marked_not_hidden_as_zero(db, monkeypatch):
    from sqlalchemy import select

    from app.modules.tenants.models import Permission, Role, User

    s = await _books(db, monkeypatch)
    some = (await db.execute(select(Permission).where(Permission.name.in_(["orders:read", "items:read"])))).scalars().all()
    role = Role(tenant_id=s["tenant"].id, name="Shop floor", permissions=list(some))
    db.add(role)
    await db.flush()
    # A shop-floor seller whose owner turned Accounting (and with it Expenses and Debts) off for them in Users → access.
    seller = User(tenant_id=s["tenant"].id, full_name="Seller", email=f"{uuid.uuid4().hex}@example.test", hashed_password="x", is_active=True,
                  role="member", role_id=role.id, branch_id=s["kigali"].id, branch_ids=[str(s["kigali"].id)], disabled_modules=["accounting"])
    db.add(seller)
    await db.flush()
    try:
        async with s["client"](seller) as c:
            code, data = await _dash(c)
        assert code == 200 and data["sales"]["count"] == 1 and data["stock"]["units"] == 22
        assert data["profit"] == {"status": "no_access"} and data["cash"] == {"status": "no_access"}
        assert data["expenses"] == {"status": "no_access"} and data["debts"] == {"status": "no_access"}
    finally:
        app.dependency_overrides.clear()


async def test_a_branch_named_in_the_request_and_only_the_profit_section(db, monkeypatch):
    s = await _books(db, monkeypatch)
    try:
        async with s["client"](s["owner"], s["kayonza"]) as c:   # workspace is Kayonza, the report page asks for Kigali
            r = await c.get(f"{API}/reports/branch-dashboard", params={**PERIOD, "branch_id": str(s["kigali"].id), "sections": "profit"})
            data = r.json()["data"]
            assert r.status_code == 200 and data["branch"]["name"] == "Main" and float(data["profit"]["revenue"]) > 0
            assert data["sales"] == {"status": "skipped"} and data["stock"] == {"status": "skipped"}
        async with s["client"](s["keeper"]) as c:                 # Kayonza's keeper can't name Kigali either
            r = await c.get(f"{API}/reports/branch-dashboard", params={**PERIOD, "branch_id": str(s["kigali"].id), "sections": "profit"})
            assert r.status_code == 403
    finally:
        app.dependency_overrides.clear()
