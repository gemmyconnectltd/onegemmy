"""Onboarding reads where a new business stands from its own data, and offers the Business details choices."""
import uuid

import pytest
from sqlalchemy import select

from app.core.exceptions import ValidationError
from app.modules.auth import service as auth_service
from app.modules.auth.schemas import RegisterRequest
from app.modules.inventory.data.category_templates import CATEGORY_TEMPLATES
from app.modules.tenants.models import Tenant
from app.modules.tenants.onboarding import (
    BUSINESS_KINDS,
    INDUSTRIES,
    kinds_for,
    options,
    state,
    suggested_template,
)
from app.modules.tenants.schemas.tenant import TenantUpdate
from app.modules.tenants.service.tenant import update_tenant

pytestmark = pytest.mark.db


async def test_new_business_starts_with_nothing_done_and_details_complete_the_step(db):
    n = uuid.uuid4().hex[:8]
    res = await auth_service.register(db, RegisterRequest(email=f"{n}@example.com", full_name="Aline Uwase", password="Passw0rd!x"))
    tenant = (await db.execute(select(Tenant).where(Tenant.slug == res.tenant_slug))).scalars().one()

    first = await state(db, tenant.id)
    assert first["steps"] == {"welcome": False, "business": False, "plan": False, "setup": False}
    assert first["options"] == options() and first["options"]["industries"]
    assert [t["key"] for t in first["tasks"] if t["done"]] == []

    tenant.business_type, tenant.industry, tenant.business_category = "sole", "Retail", "Product-based"
    tenant.employee_count, tenant.business_location = "2-5", "Kigali"
    await db.flush()
    assert (await state(db, tenant.id))["steps"]["business"] is False  # the kind of business is still missing
    tenant.business_kind = "retail-supermarket"
    await db.flush()
    after = await state(db, tenant.id)
    assert after["steps"]["business"] is True and after["steps"]["welcome"] is True and after["steps"]["plan"] is False


def test_every_industry_has_its_own_kinds_of_business_with_real_templates():
    ids = {t["id"] for t in CATEGORY_TEMPLATES}
    assert set(BUSINESS_KINDS) == {i["value"] for i in INDUSTRIES}
    values = [k["value"] for kinds in BUSINESS_KINDS.values() for k in kinds]
    assert len(values) == len(set(values))  # a stored value means one kind only
    assert all(k["template"] in ids for kinds in BUSINESS_KINDS.values() for k in kinds)


def test_the_template_follows_the_kind_of_business_by_id():
    assert suggested_template("Pharmacy", "pharmacy-retail") == "pharmacy"
    assert suggested_template("Pharmacy", None) == "pharmacy"  # every pharmacy kind starts from the Pharmacy template
    assert suggested_template("Retail", "retail-boutique") == "clothing-apparel"
    assert suggested_template("Retail", None) is None  # several fit: the owner picks
    assert suggested_template("Other", None) == "general-merchandise"
    assert suggested_template("Bakery", None) == "general-merchandise"  # typed under Other
    assert kinds_for("Bakery") == BUSINESS_KINDS["Other"]
    assert suggested_template(None, None) is None


async def test_a_kind_of_business_must_belong_to_its_industry(db):
    n = uuid.uuid4().hex[:8]
    res = await auth_service.register(db, RegisterRequest(email=f"{n}@example.com", full_name="Aline Uwase", password="Passw0rd!x"))
    tenant = (await db.execute(select(Tenant).where(Tenant.slug == res.tenant_slug))).scalars().one()
    with pytest.raises(ValidationError) as refused:
        await update_tenant(db, tenant.id, TenantUpdate(industry="Pharmacy", business_kind="retail-boutique"))
    assert refused.value.field_errors == {"business_kind": ["Choose what kind of business it is from the list for its industry."]}
    saved = await update_tenant(db, tenant.id, TenantUpdate(industry="Pharmacy", business_kind="pharmacy-wholesale"))
    assert saved.industry == "Pharmacy" and saved.business_kind == "pharmacy-wholesale"
