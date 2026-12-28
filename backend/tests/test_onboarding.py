"""Onboarding reads where a new business stands from its own data, and offers the Business details choices."""
import uuid

import pytest
from sqlalchemy import select

from app.modules.auth import service as auth_service
from app.modules.auth.schemas import RegisterRequest
from app.modules.tenants.models import Tenant
from app.modules.tenants.onboarding import options, state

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
    after = await state(db, tenant.id)
    assert after["steps"]["business"] is True and after["steps"]["welcome"] is True and after["steps"]["plan"] is False
