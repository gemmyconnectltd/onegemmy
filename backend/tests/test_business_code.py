"""PESAA Business Identification Code: PSA-YYYYMMDD-XXXX, issued once by the server, never changed, never reused.
Real database, rolled back (the concurrency test uses its own connections on a far-future day and removes its rows)."""
import asyncio
import random
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError

from app.modules.tenants.business_code import (
    BusinessCodeExhausted,
    allocate,
    format_code,
    is_code,
    registration_day,
)
from app.modules.tenants.models import BusinessCodeRegistry, BusinessCodeSequence, Tenant

pytestmark = pytest.mark.db


def far_day() -> date:
    """A day no real business registers on, so tests never meet real codes."""
    return date(2300, 1, 1) + timedelta(days=random.randint(0, 30000))


async def take(db, day: date, name="QA") -> str:
    return await db.run_sync(lambda s: allocate(s.connection(), tenant_id=uuid.uuid4(), name=name, day=day))


async def new_business(db, name="QA Code Shop") -> Tenant:
    t = Tenant(name=f"{name} {uuid.uuid4().hex[:6]}", slug=uuid.uuid4().hex, currency="RWF", is_active=True, subscription_status="active")
    db.add(t)
    await db.flush()
    return t


# ── the format and the daily sequence ─────────────────────────────────────────────────────────────────────────────────────
def test_format_prefix_date_and_padding():
    assert format_code(date(2026, 12, 10), 1) == "PSA-20261210-0001"
    assert format_code(date(2026, 12, 10), 42) == "PSA-20261210-0042"
    assert is_code("psa-20261210-0001") and not is_code("PSA-2026121-0001")
    with pytest.raises(BusinessCodeExhausted):
        format_code(date(2026, 12, 10), 10000)


def test_the_registration_day_is_on_pesaa_clock():
    # 23:30 UTC on 9 Dec is already 10 Dec in Kigali (UTC+2).
    assert registration_day(datetime(2026, 12, 9, 23, 30, tzinfo=UTC)) == date(2026, 12, 10)


async def test_first_second_and_next_day(db):
    day = far_day()
    first, second = await take(db, day), await take(db, day)
    nxt = await take(db, day + timedelta(days=1))
    stamp = f"{day:%Y%m%d}"
    assert (first, second) == (f"PSA-{stamp}-0001", f"PSA-{stamp}-0002")
    assert nxt == f"PSA-{day + timedelta(days=1):%Y%m%d}-0001"


async def test_a_new_business_gets_todays_next_code_automatically(db):
    a, b = await new_business(db), await new_business(db)
    today = f"{registration_day():%Y%m%d}"
    assert is_code(a.business_code) and is_code(b.business_code)
    assert a.business_code.startswith(f"PSA-{today}-") and b.business_code.startswith(f"PSA-{today}-")
    assert int(b.business_code[-4:]) == int(a.business_code[-4:]) + 1
    registry = (await db.execute(select(BusinessCodeRegistry).where(BusinessCodeRegistry.code == a.business_code))).scalar_one()
    assert (registry.tenant_id, registry.source) == (a.id, "registration")


async def test_a_code_cannot_be_typed_in(db):
    t = Tenant(name="QA Typed", slug=uuid.uuid4().hex, business_code="PSA-20261210-0001")
    db.add(t)
    with pytest.raises(ValueError, match="never set by hand"):
        await db.flush()
    await db.rollback()


async def test_more_than_9999_a_day_is_refused_not_malformed(db):
    day = far_day()
    db.add(BusinessCodeSequence(day=day, last_number=9999))
    await db.flush()
    with pytest.raises(BusinessCodeExhausted, match="limit 9999"):
        await take(db, day)
    assert (await db.execute(select(BusinessCodeSequence.last_number).where(BusinessCodeSequence.day == day))).scalar_one() == 9999


# ── lifecycle: the code never changes and is never reused ─────────────────────────────────────────────────────────────────
async def test_profile_changes_never_change_the_code(db):
    from app.modules.tenants.schemas import TenantUpdate
    t = await new_business(db)
    code = t.business_code
    # The ordinary update schema has no code: one sent with an update is dropped.
    sent = TenantUpdate.model_validate({"name": "QA Renamed", "country": "Kenya", "business_code": "PSA-20000101-0001"})
    assert "business_code" not in sent.model_dump(exclude_unset=True)
    for field, value in sent.model_dump(exclude_unset=True).items():
        setattr(t, field, value)  # renamed, moved country
    t.subscription_status, t.is_active, t.subscription_plan = "cancelled", False, "enterprise"  # plan changed, then deactivated
    await db.flush()
    await db.refresh(t)
    assert t.business_code == code


async def test_the_database_refuses_any_change(db):
    t = await new_business(db)
    with pytest.raises(DBAPIError, match="never changes"):
        async with db.begin_nested():
            await db.execute(update(Tenant).where(Tenant.id == t.id).values(business_code="PSA-20000101-0001"))


async def test_a_deleted_business_never_frees_its_code(db):
    day = far_day()
    first = await take(db, day)
    await db.execute(delete(Tenant).where(Tenant.business_code == first))  # whatever happens to the business
    again = await take(db, day)
    assert again != first and again.endswith("-0002")
    assert (await db.execute(select(BusinessCodeRegistry.code).where(BusinessCodeRegistry.code == first))).scalar_one() == first


# ── concurrency ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_simultaneous_registrations_never_share_a_code():
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from app.core.config import settings
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    day = far_day()

    async def register() -> str:
        async with engine.begin() as conn:
            code = await conn.run_sync(lambda c: allocate(c, tenant_id=uuid.uuid4(), name="QA concurrent", day=day))
            await asyncio.sleep(0.05)  # hold the transaction open while the others wait on the counter row
            return code

    try:
        codes = await asyncio.gather(*(register() for _ in range(8)))
        assert len(set(codes)) == 8
        assert sorted(int(c[-4:]) for c in codes) == list(range(1, 9))
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM business_code_registry WHERE registration_day = :d"), {"d": day})
            await conn.execute(text("DELETE FROM business_code_sequences WHERE day = :d"), {"d": day})
        await engine.dispose()


# ── search and access ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_super_admin_finds_a_business_by_exact_or_partial_code(db):
    from app.modules.tenants.repository import TenantRepository
    t = await new_business(db)
    for q in (t.business_code, t.business_code.lower(), t.business_code[:12]):
        rows, _ = await TenantRepository(db).admin_page(0, 50, {"q": q, "status": "all"})
        assert t.id in {r.id for r in rows}, q


async def test_knowing_a_code_grants_nothing(db):
    from app.main import app
    t = await new_business(db)
    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t") as client:
        listed = await client.get("/api/v1/admin/tenants", params={"q": t.business_code})
        own = await client.get("/api/v1/tenants/me", headers={"X-Business-Code": t.business_code})
    assert listed.status_code == 401 and own.status_code in (401, 404)


async def test_business_reads_carry_the_code(db):
    from app.modules.tenants.service.tenant import get_by_id
    t = await new_business(db)
    assert (await get_by_id(db, t.id)).business_code == t.business_code


async def test_every_business_has_exactly_one_valid_code_after_the_migration(db):
    from sqlalchemy import func
    total, with_code, distinct = (await db.execute(select(func.count(), func.count(Tenant.business_code), func.count(func.distinct(Tenant.business_code))))).one()
    assert total == with_code == distinct
    bad = (await db.execute(select(Tenant.business_code).where(~Tenant.business_code.op("~")(r"^PSA-\d{8}-\d{4}$")))).scalars().all()
    assert bad == []
    missing = (await db.execute(select(func.count()).select_from(Tenant).outerjoin(BusinessCodeRegistry, BusinessCodeRegistry.code == Tenant.business_code)
                                .where(BusinessCodeRegistry.code.is_(None)))).scalar_one()
    assert missing == 0  # every code in use is in the permanent registry
