"""Super Admin can add, edit, hide and remove industries and kinds; signup and module rules follow the catalogue."""
import uuid
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core.database import get_db
from app.core.deps import get_current_active_superuser
from app.main import app
from app.modules.currency.models.currency import PlatformSetting
from app.modules.tenants.industry_catalogue import SETTING_KEY, load_catalogue
from app.modules.tenants.industry_rules import RULES_KEY, load_rules
from app.modules.tenants.models import Tenant
from app.modules.tenants.onboarding import options

pytestmark = pytest.mark.db


@pytest.fixture
async def client(db):
    await db.execute(delete(PlatformSetting).where(PlatformSetting.key.in_([SETTING_KEY, RULES_KEY])))

    async def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_active_superuser] = lambda: SimpleNamespace(id=None, full_name="Admin", email="a@example.com")
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_active_superuser, None)


async def test_add_an_industry_with_kinds_and_it_is_offered(client, db):
    r = await client.post("/api/v1/admin/industries", json={"name": "Logistics", "label": "Logistics (Courier, Transport)",
                                                           "kinds": [{"label": "Courier", "template": "general-merchandise"}]})
    assert r.status_code == 200, r.text
    cat = await load_catalogue(db)
    assert cat.industries[-1]["value"] == "Other" and cat.industry("Logistics")
    opts = options(cat)
    assert {"value": "Logistics", "label": "Logistics (Courier, Transport)"} in opts["industries"]
    assert opts["business_kinds"]["Logistics"][0]["value"] == "logistics-courier"
    assert (await load_rules(db)).industries["Logistics"] == (await load_rules(db)).industries["Other"]

    dup = await client.post("/api/v1/admin/industries", json={"name": "logistics", "kinds": [{"label": "Xpress", "template": "general-merchandise"}]})
    assert dup.status_code == 409
    bad = await client.post("/api/v1/admin/industries/Logistics/kinds", json={"label": "Moving", "template": "nope"})
    assert bad.status_code == 422
    ok = await client.post("/api/v1/admin/industries/Logistics/kinds", json={"label": "Moving", "template": "furniture-store"})
    assert ok.status_code == 200
    assert len((await load_catalogue(db)).kinds["Logistics"]) == 2


async def test_hide_and_remove_keep_businesses_safe(client, db):
    await client.post("/api/v1/admin/industries", json={"name": "Events", "kinds": [{"label": "Wedding planner", "template": "general-merchandise"}]})
    n = uuid.uuid4().hex[:8]
    db.add(Tenant(name=f"E {n}", slug=f"e-{n}", industry="Events", business_kind="events-wedding-planner"))
    await db.flush()

    assert (await client.delete("/api/v1/admin/industries/Events")).status_code == 409  # a business uses it
    assert (await client.delete("/api/v1/admin/industries/Retail")).status_code == 409  # built in
    hidden = await client.patch("/api/v1/admin/industries/Retail", json={"active": False})
    assert hidden.status_code == 200
    cat = await load_catalogue(db)
    assert "Retail" not in [i["value"] for i in options(cat)["industries"]]
    assert cat.kinds_for("Retail")  # businesses already in Retail keep their kinds
    assert (await client.patch("/api/v1/admin/industries/Other", json={"active": False})).status_code == 422

    listing = (await client.get("/api/v1/admin/industries")).json()["data"]
    events = next(i for i in listing["industries"] if i["value"] == "Events")
    assert events["businesses"] == 1 and not events["builtin"] and listing["templates"]
