"""Category import from the starter templates: only missing categories are created; the same category written differently
(capitals, spacing, "&"/"and", plurals) is skipped; existing categories and their products are untouched; running it again
creates nothing (real database, rolled back)."""
import uuid

import pytest
from sqlalchemy import select

from app.modules.inventory.data.category_templates import CATEGORY_TEMPLATES
from app.modules.inventory.models.category import Category
from app.modules.inventory.models.product import Product
from app.modules.inventory.service.category import category_key, import_categories
from app.modules.tenants.models import Tenant

pytestmark = pytest.mark.db


def test_the_duplicate_key():
    assert category_key("Batteries") == category_key(" battery ")
    assert category_key("Pens & Pencils") == category_key("pen and pencil")
    assert category_key("Office Supplies") == category_key("office supply")
    assert category_key("Glasses") != category_key("Glass")  # eyewear and glass are not merged


def test_the_stationery_and_packaging_templates_exist_and_no_two_template_names_collide():
    ids = {t["id"] for t in CATEGORY_TEMPLATES}
    assert {"stationery-office", "packaging-disposables"} <= ids
    seen: dict = {}
    for t in CATEGORY_TEMPLATES:
        for g in t["groups"]:
            for item in g["items"]:
                seen.setdefault(category_key(item), set()).add(item)
    assert {k: v for k, v in seen.items() if len(v) > 1} == {}


async def test_import_creates_only_what_is_missing_and_is_safe_to_repeat(db):
    t = Tenant(name=f"QA-Cat-{uuid.uuid4().hex[:6]}", slug=uuid.uuid4().hex, is_active=True)
    db.add(t)
    await db.flush()
    envelopes = Category(tenant_id=t.id, name="envelope")
    db.add(envelopes)
    await db.flush()
    product = Product(tenant_id=t.id, name="QA Envelope A4", sku=f"E{uuid.uuid4().hex[:5]}", price=100, cost=50, stock=0, category_id=envelopes.id)
    db.add(product)
    await db.flush()
    picked = ["Envelopes", "Pens", "pens", "Tape  &  Glue", "Envelopes"]
    first = await import_categories(db, t.id, picked)
    assert sorted(c.name for c in first.created) == ["Pens", "Tape & Glue"]
    assert sorted(first.skipped) == sorted(["Envelopes", "pens", "Envelopes"])
    again = await import_categories(db, t.id, picked)
    assert again.created == []
    names = sorted((await db.execute(select(Category.name).where(Category.tenant_id == t.id))).scalars().all())
    assert names == ["Pens", "Tape & Glue", "envelope"]
    await db.refresh(product)
    assert product.category_id == envelopes.id  # existing category, its ID and products untouched
