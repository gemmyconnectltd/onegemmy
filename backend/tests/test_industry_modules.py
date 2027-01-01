"""Modules by industry: Pesaa's rules switch existing businesses, never over a business's own choice or its data."""
import uuid

import pytest
from sqlalchemy import delete

from app.core.exceptions import ValidationError
from app.modules.currency.models.currency import PlatformSetting
from app.modules.tenants.industry_rules import (
    APPLIED_KEY,
    RULES_KEY,
    apply_changes,
    default_rules,
    load_rules,
    move_business,
    plan_changes,
    save_rules,
)
from app.modules.tenants.models import Tenant

pytestmark = pytest.mark.db


async def _tenant(db, industry, kind=None, activation=None):
    n = uuid.uuid4().hex[:8]
    tenant = Tenant(name=f"Shop {n}", slug=f"shop-{n}", industry=industry, business_kind=kind, module_activation=activation or {})
    db.add(tenant)
    await db.flush()
    return tenant


async def _plan(db, tenant, **kw):
    changes, _ = await plan_changes(db, slug=tenant.slug, **kw)
    return changes[0] if changes else None


async def test_rules_switch_a_business_and_an_upgrade_reaches_it(db):
    await db.execute(delete(PlatformSetting).where(PlatformSetting.key.in_([RULES_KEY, APPLIED_KEY])))
    tenant = await _tenant(db, "Pharmacy", "pharmacy-retail")

    change = await _plan(db, tenant)
    assert set(change.on) == default_rules().industries["Pharmacy"] and "manufacturing" in change.off
    await apply_changes(db, [change], actor_id=None, actor_name="test")
    assert await _plan(db, tenant) is None

    # Pesaa adds Services and Queue for pharmacies: the business gets them without --override.
    await save_rules(db, {"Pharmacy": ["crm", "accounting", "hr", "queue"]}, {}, actor_id=None, actor_name="test")
    assert (await load_rules(db)).industries["Pharmacy"] >= {"queue", "services"}  # queue needs services
    change = await _plan(db, tenant)
    assert sorted(change.on) == ["queue", "services"]


async def test_a_business_own_switch_and_its_data_are_kept(db):
    await db.execute(delete(PlatformSetting).where(PlatformSetting.key.in_([RULES_KEY, APPLIED_KEY])))
    tenant = await _tenant(db, "Retail")
    await apply_changes(db, [await _plan(db, tenant)], actor_id=None, actor_name="test")

    tenant.module_activation = {**tenant.module_activation, "crm": False}  # the owner switched CRM off
    await db.flush()
    await save_rules(db, {"Retail": ["crm", "accounting", "hr", "tax"]}, {}, actor_id=None, actor_name="test")
    change = await _plan(db, tenant)
    assert change.on == ["tax"] and change.kept_own == ["crm"]
    assert "crm" in (await _plan(db, tenant, override=True)).on


async def test_only_specialist_modules_can_be_set(db):
    with pytest.raises(ValidationError):
        await save_rules(db, {"Retail": ["sales"]}, {}, actor_id=None, actor_name="test")
    with pytest.raises(ValidationError):
        await save_rules(db, {"Nowhere": ["crm"]}, {}, actor_id=None, actor_name="test")


async def test_super_admin_page_endpoints(db):
    from types import SimpleNamespace

    from httpx import ASGITransport, AsyncClient

    from app.core.database import get_db
    from app.core.deps import get_current_active_superuser
    from app.main import app

    await db.execute(delete(PlatformSetting).where(PlatformSetting.key.in_([RULES_KEY, APPLIED_KEY])))
    tenant = await _tenant(db, "Healthcare", "healthcare-laboratory")
    other = await _tenant(db, "Healthcare", "healthcare-laboratory")

    async def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_active_superuser] = lambda: SimpleNamespace(id=None, full_name="Admin", email="a@example.com")
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            overview = (await client.get("/api/v1/admin/industry-modules")).json()["data"]
            lab = next(k for i in overview["industries"] if i["value"] == "Healthcare" for k in i["kinds"] if k["value"] == "healthcare-laboratory")
            assert lab["modules"] == ["accounting", "discounts", "hr", "queue", "services"]
            assert {m["key"] for m in overview["modules"]} >= {"crm", "repairs"} and overview["core"]

            saved = await client.put("/api/v1/admin/industry-modules", json={"industries": {}, "kinds": {"healthcare-laboratory": ["repairs"]}})
            assert saved.status_code == 200, saved.text
            bad = await client.put("/api/v1/admin/industry-modules", json={"industries": {"Retail": ["pos"]}, "kinds": {}})
            assert bad.status_code == 422

            preview = (await client.get("/api/v1/admin/industry-modules/preview", params={"industry": "Healthcare"})).json()["data"]
            row = next(c for c in preview["changes"] if c["slug"] == tenant.slug)
            assert row["on"] == ["repairs"]
            applied = await client.post("/api/v1/admin/industry-modules/apply", json={"industry": "Healthcare", "override": False, "tenant_ids": [str(tenant.id)]})
            assert applied.status_code == 200 and applied.json()["data"]["changed"] == 1
            await db.refresh(tenant)
            await db.refresh(other)
            assert tenant.module_activation["repairs"] is True and tenant.module_activation["services"] is False
            assert not (other.module_activation or {}).get("repairs")  # not chosen, left alone
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_active_superuser, None)


async def test_moving_a_business_to_another_industry_switches_its_modules(db):
    await db.execute(delete(PlatformSetting).where(PlatformSetting.key.in_([RULES_KEY, APPLIED_KEY])))
    tenant = await _tenant(db, "Retail", "retail-supermarket")
    await apply_changes(db, [await _plan(db, tenant)], actor_id=None, actor_name="test")

    with pytest.raises(ValidationError):
        await move_business(db, tenant, "Pharmacy", "retail-supermarket", update_modules=True, actor_id=None, actor_name="t")
    change = await move_business(db, tenant, "Manufacturing", "manufacturing-food", update_modules=True, actor_id=None, actor_name="t")
    assert (tenant.industry, tenant.business_kind) == ("Manufacturing", "manufacturing-food")
    assert "manufacturing" in change.on and "crm" in change.off
    assert tenant.module_activation["manufacturing"] is True

    await move_business(db, tenant, "Agriculture", "agriculture-crops", update_modules=False, actor_id=None, actor_name="t")
    assert tenant.industry == "Agriculture" and tenant.module_activation["manufacturing"] is True


@pytest.mark.db
async def test_rules_saved_before_a_module_became_manageable_keep_its_default(db):
    """Discounts (and Insurance) became settable by industry later: rules saved before keep them on where the default has them."""
    from app.modules.currency.models.currency import PlatformSetting
    from app.modules.tenants.industry_rules import RULES_KEY, load_rules

    row = await db.get(PlatformSetting, RULES_KEY)
    old = {"industries": {"Pharmacy": ["crm", "hr"]}, "kinds": {}}
    if row:
        row.value = old
    else:
        db.add(PlatformSetting(key=RULES_KEY, value=old))
    await db.flush()
    rules = await load_rules(db)
    assert {"discounts", "insurance", "crm", "hr"} <= set(rules.industries["Pharmacy"])
    assert "accounting" not in rules.industries["Pharmacy"]  # what the old rules turned off stays off


async def test_pos_add_ons_are_set_by_industry_like_modules(db):
    """Wholesale prices, the salesperson picker and sale options are Point of Sale add-ons switched by industry: applying
    writes the business's own switch, a business Pesaa switched on by hand keeps it, and sale options need Manufacturing."""
    await db.execute(delete(PlatformSetting).where(PlatformSetting.key.in_([RULES_KEY, APPLIED_KEY])))
    wholesaler = await _tenant(db, "Wholesale")
    change = await _plan(db, wholesaler)
    assert "pos.wholesale" in change.on and not wholesaler.wholesale
    await apply_changes(db, [change], actor_id=None, actor_name="test")
    assert wholesaler.wholesale is True and "pos.wholesale" not in (wholesaler.module_activation or {})
    assert await _plan(db, wholesaler) is None

    # A retailer Pesaa gave wholesale by hand keeps it; only an override takes it away.
    retailer = await _tenant(db, "Retail")
    retailer.wholesale = True
    await db.flush()
    change = await _plan(db, retailer)
    assert "pos.wholesale" in change.kept_own and "pos.wholesale" not in change.off
    assert "pos.wholesale" in (await _plan(db, retailer, override=True)).off

    # Ticking an add-on for an industry reaches its businesses; sale options bring Manufacturing with them.
    await save_rules(db, {"Retail": ["crm", "accounting", "hr", "discounts", "pos.salesperson_picker", "pos.sale_options"]}, {},
                     actor_id=None, actor_name="test")
    assert {"pos.sale_options", "manufacturing"} <= (await load_rules(db)).industries["Retail"]
    change = await _plan(db, retailer)
    await apply_changes(db, [change], actor_id=None, actor_name="test")
    assert retailer.pos_salesperson_picker is True and retailer.sale_options is True
    assert retailer.module_activation.get("manufacturing") is True and retailer.wholesale is True


async def test_unknown_pos_add_on_is_refused(db):
    with pytest.raises(ValidationError):
        await save_rules(db, {"Retail": ["pos.teleport"]}, {}, actor_id=None, actor_name="test")


async def test_features_switched_off_by_industry(db):
    """A submodule or feature switched off for an industry is restricted for its businesses when they are updated, and
    lifted again when the industry gets it back; a part Pesaa restricted for one business by hand stays."""
    from sqlalchemy import select

    from app.modules.tenants.industry_rules import PART, PART_REASON
    from app.modules.tenants.models import TenantFeatureRestriction

    async def restricted(tenant):
        rows = await db.execute(select(TenantFeatureRestriction.feature_key, TenantFeatureRestriction.reason)
                                .where(TenantFeatureRestriction.tenant_id == tenant.id))
        return dict(rows.all())

    await db.execute(delete(PlatformSetting).where(PlatformSetting.key.in_([RULES_KEY, APPLIED_KEY])))
    shop = await _tenant(db, "Retail")
    await apply_changes(db, [await _plan(db, shop)], actor_id=None, actor_name="test")
    db.add(TenantFeatureRestriction(tenant_id=shop.id, feature_key="inventory.transfers", reason="Asked by the owner"))
    await db.flush()

    retail = sorted(default_rules().industries["Retail"])
    await save_rules(db, {"Retail": [*retail, PART + "inventory.batches"]}, {}, actor_id=None, actor_name="test")
    change = await _plan(db, shop)
    assert change.off == [PART + "inventory.batches"] and change.on == []
    assert PART + "inventory.transfers" in change.kept_own  # Pesaa's own restriction for this business
    await apply_changes(db, [change], actor_id=None, actor_name="test")
    assert await restricted(shop) == {"inventory.batches": PART_REASON, "inventory.transfers": "Asked by the owner"}
    assert await _plan(db, shop) is None

    await save_rules(db, {"Retail": retail}, {}, actor_id=None, actor_name="test")
    change = await _plan(db, shop)
    assert change.on == [PART + "inventory.batches"]
    await apply_changes(db, [change], actor_id=None, actor_name="test")
    assert await restricted(shop) == {"inventory.transfers": "Asked by the owner"}

    with pytest.raises(ValidationError):
        await save_rules(db, {"Retail": [PART + "inventory.teleport"]}, {}, actor_id=None, actor_name="test")


@pytest.mark.db
async def test_insurance_shows_only_for_industries_that_use_it(db):
    import uuid
    from app.modules.tenants.models import Tenant
    from app.modules.tenants.service.feature import resolve_modules, set_module_activation

    async def state(**kw):
        t = Tenant(name="Gate", slug=uuid.uuid4().hex, **kw)
        db.add(t)
        await db.flush()
        return t, (await resolve_modules(db, t.id)).get("insurance")

    assert (await state(industry="Pharmacy"))[1] == "enabled"
    assert (await state(industry="Healthcare"))[1] == "enabled"
    assert (await state(industry="Retail"))[1] == "available"
    shop, s = await state(industry=None)
    assert s == "available"
    assert (await state(industry="Retail", features={"insurance": True}))[1] == "enabled"  # Pesaa switched it on
    await set_module_activation(db, shop.id, "insurance", True)  # the business switches it on itself
    assert (await resolve_modules(db, shop.id))["insurance"] == "enabled"
