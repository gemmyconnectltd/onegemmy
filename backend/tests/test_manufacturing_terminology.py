"""Manufacturing words follow Settings > Industry: one table, general as the fallback, the same words in server messages and exports.
Changing the industry changes words and visible fields only. Real database, rolled back."""
import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token
from app.main import app
from app.modules.manufacturing.models.bom import BillOfMaterial as Bom
from app.modules.manufacturing.service import settings as mfg_settings
from app.modules.manufacturing.service import terminology
from app.modules.tenants.models import Tenant
from tests.test_water_manufacturing_uat import world

WATER_WORDS = ("bottle", "jerrican", "litre", "refill")


def test_every_industry_has_a_word_for_every_term_in_every_language():
    assert set(terminology.industries()) == set(mfg_settings.INDUSTRIES)
    for industry in mfg_settings.INDUSTRIES:
        data = terminology.resolved(industry)
        for term in terminology.terms():
            for locale in terminology.LOCALES:
                forms = data["words"][term][locale]
                assert forms["one"].strip() and forms["other"].strip(), (industry, term, locale)
                assert "_" not in forms["one"] and forms["one"] != term, (industry, term, locale)  # never a key
        assert set(data["fields"]) == {"volume", "container", "expiry", "batch_tracking", "packaging", "water_source"}
        assert set(data["fields"].values()) <= {"show", "more"} and data["quality_checks"]


def test_the_approved_words_and_the_field_map():
    w = terminology.word
    assert [w("general", t) for t in ("bom", "sku_profile", "finished_product", "good_units")] == ["Recipe", "Product details", "Product", "Good"]
    assert w("general", "components", plural=True) == "Materials" and w("water", "components", plural=True) == "What goes in"
    assert w("water", "sku_profile") == "Bottle details" and w("water", "finished_product") == "Bottle" and w("water", "good_units") == "Good bottles"
    assert w("bakery", "components", plural=True) == "Ingredients" and w("bakery", "bom") == "Recipe"
    assert w("furniture", "bom") == "Parts list" and w("furniture", "components", plural=True) == "Parts" and w("furniture", "finished_product") == "Item"
    assert w("packaging", "bom") == "Materials list" and w("assembly", "finished_product") == "Product"
    assert w("chemicals", "components", plural=True) == w("agro_processing", "components", plural=True) == "Materials"
    assert w("cosmetics", "bom") == "Formula" and w("unknown-industry", "bom") == "Recipe"
    f = lambda i: terminology.resolved(i)["fields"]  # noqa: E731
    assert f("water")["volume"] == f("water")["container"] == "show"
    for i in ("food", "bakery", "cosmetics", "chemicals", "agro_processing"):
        assert f(i)["expiry"] == f(i)["batch_tracking"] == "show" and f(i)["container"] == "more", i
    for i in ("furniture", "assembly"):
        assert f(i)["volume"] == f(i)["container"] == f(i)["expiry"] == "more", i
    assert "Lab water test" in terminology.resolved("water")["quality_checks"]
    assert terminology.resolved("bakery")["quality_checks"][0] == "Weight" and "Finish" in terminology.resolved("furniture")["quality_checks"]


def test_no_water_word_in_another_industry():
    for industry in mfg_settings.INDUSTRIES:
        if industry == "water":
            continue
        data = terminology.resolved(industry)
        text = json.dumps({k: v["en"] for k, v in data["words"].items()}) + " ".join(data["quality_checks"])
        assert not [x for x in WATER_WORDS if x in text.lower()], industry


def test_server_messages_use_the_screen_words():
    r = terminology.rewrite
    assert r("Create a BOM as Draft, then approve it", "furniture") == "Create a parts list as Draft, then approve it"
    assert r("A BOM needs at least one component before it can be approved", "bakery") == "A recipe needs at least one ingredient before it can be approved"
    assert r("Link a finished product and all raw materials to inventory", "furniture") == "Link an item and all raw materials to inventory"
    assert r("SKU profile not found", "water") == "Bottle details not found"
    assert r("Approved BOMs cannot be deleted", "packaging") == "Approved materials lists cannot be deleted"
    assert r("Nothing to change here", "water") == "Nothing to change here"


def test_the_frontend_fallback_words_are_the_general_row():
    source = (Path(__file__).resolve().parents[2] / "frontend/src/lib/manufacturing/terms.ts").read_text()
    for term in terminology.terms():
        for locale in terminology.LOCALES:
            one, other = terminology.word("general", term, locale), terminology.word("general", term, locale, plural=True)
            assert f'{locale}: {{ one: "{one}", other: "{other}" }}' in source, (term, locale)


@pytest.mark.db
async def test_switching_industry_changes_words_only_and_loses_no_data(db, monkeypatch):
    w = await world(db, empties=10, caps=10)
    await mfg_settings.update_settings(db, w.t.id, {"industry": "water", "partial_production": True}, w.owner.id)
    boms_before = (await db.execute(select(func.count()).select_from(Bom).where(Bom.tenant_id == w.t.id))).scalar_one()
    features_before = {k: v for k, v in (await db.get(Tenant, w.t.id)).features.items() if k != "manufacturing_settings"}
    monkeypatch.setattr(settings, "ENFORCE_PLAN_ENTITLEMENTS", False)

    async def session():
        yield db
    app.dependency_overrides[get_db] = session
    try:
        token = create_access_token(str(w.owner.id), {"tenant_id": str(w.t.id)})
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t",
                               headers={"Authorization": f"Bearer {token}", "X-Branch-Id": str(w.main.id)}) as c:
            seen = []
            for industry in ("water", "bakery", "water"):
                assert (await c.put("/api/v1/tenants/manufacturing/settings", json={"industry": industry})).status_code == 200
                words = (await c.get("/api/v1/tenants/manufacturing/terms")).json()["data"]["words"]
                seen.append((words["sku_profile"]["en"]["one"], words["components"]["en"]["other"]))
                refused = await c.post("/api/v1/tenants/manufacturing/boms", json={"name": "X", "status": "Approved"})
                assert refused.status_code == 422 and ("recipe" in refused.json()["message"].lower()) and "BOM" not in refused.json()["message"]
            assert seen == [("Bottle details", "What goes in"), ("Product details", "Ingredients"), ("Bottle details", "What goes in")]
        after = await mfg_settings.get_settings(db, w.t.id)
        assert after["partial_production"] is True and after["industry"] == "water"  # workflows untouched by the industry
        assert (await db.execute(select(func.count()).select_from(Bom).where(Bom.tenant_id == w.t.id))).scalar_one() == boms_before
        assert {k: v for k, v in (await db.get(Tenant, w.t.id)).features.items() if k != "manufacturing_settings"} == features_before
    finally:
        app.dependency_overrides.clear()
