"""Super Admin moves a business's ownership from one email to another, in one audited step."""
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

import app.modules.admin.ownership as ownership
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import hash_password
from app.main import app
from app.modules.tenants.models import Tenant, User

pytestmark = pytest.mark.db


@pytest.fixture
async def setup(db, monkeypatch):
    sent: list[tuple[str, str]] = []

    async def invite(**kw):
        sent.append(("invite", kw["to"]))
        return True

    async def notice(to, subject, *_a, **_kw):
        sent.append(("notice", to))
        return True

    monkeypatch.setattr(ownership, "send_invite_email", invite)
    monkeypatch.setattr(ownership, "send_notice_email", notice)
    key = uuid.uuid4().hex[:8]
    admin = User(email=f"staff-{key}@example.com", hashed_password="x", full_name="Staff", role="superadmin", tenant_id=None, is_active=True, is_superuser=True)
    tenant = Tenant(name=f"Duka {key}", slug=f"duka-{key}", email=f"owner-{key}@example.com")
    db.add_all([admin, tenant])
    await db.flush()
    owner = User(tenant_id=tenant.id, email=f"owner-{key}@example.com", full_name="First Owner", role="owner", hashed_password=hash_password("Passw0rd!x"), is_active=True, is_superuser=True)
    clerk = User(tenant_id=tenant.id, email=f"clerk-{key}@example.com", full_name="Clerk", role="member", hashed_password="x", is_active=True,
                 branch_ids=[str(uuid.uuid4())], disabled_modules=["reports"])
    db.add_all([owner, clerk])
    await db.flush()

    async def _db():
        yield db

    async def _user():
        return admin

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = _user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, db, tenant, owner, clerk, sent, key
    finally:
        app.dependency_overrides.clear()


async def test_ownership_moves_to_a_new_email_and_the_old_owner_becomes_an_admin(setup):
    client, db, tenant, owner, _clerk, sent, key = setup
    new_email = f"NEW-{key}@Example.com "
    r = await client.post(f"/api/v1/admin/tenants/{tenant.id}/transfer-ownership", json={
        "new_owner_email": new_email, "new_owner_name": "New Owner", "reason": "Business was sold", "confirm_name": tenant.name,
        "update_business_email": True,
    })
    assert r.status_code == 200, r.text
    body = r.json()["data"]
    assert body["owner"]["new_account"] is True and "temp_password" not in r.text
    new = (await db.execute(select(User).where(User.email == f"new-{key}@example.com"))).scalar_one()
    await db.refresh(owner)
    await db.refresh(tenant)
    assert (new.is_superuser, new.role, new.is_active, new.must_change_password) == (True, "owner", True, True)
    assert (owner.is_superuser, owner.role, owner.is_active) == (False, "admin", True)
    assert tenant.email == new.email
    assert ("invite", new.email) in sent and ("notice", owner.email) in sent

    history = (await client.get(f"/api/v1/admin/tenants/{tenant.id}/ownership")).json()["data"]
    assert [o["email"] for o in history["owners"]] == [new.email]
    assert history["history"][0]["from_email"] == owner.email
    assert history["history"][0]["to_email"] == new.email
    assert history["history"][0]["reason"] == "Business was sold"


async def test_ownership_moves_to_someone_in_the_business_with_full_access(setup):
    client, db, tenant, owner, clerk, sent, _key = setup
    r = await client.post(f"/api/v1/admin/tenants/{tenant.id}/transfer-ownership", json={
        "new_owner_email": clerk.email, "previous_owner": "deactivate", "reason": "Owner retired", "confirm_name": tenant.name,
    })
    assert r.status_code == 200, r.text
    await db.refresh(clerk)
    await db.refresh(owner)
    assert (clerk.is_superuser, clerk.role, clerk.branch_ids, clerk.disabled_modules) == (True, "owner", None, None)
    assert (owner.is_superuser, owner.is_active) == (False, False)
    assert ("notice", clerk.email) in sent and not any(kind == "invite" for kind, _ in sent)


async def test_a_transfer_is_refused_when_it_would_be_wrong(setup):
    client, db, tenant, owner, _clerk, _sent, key = setup
    url = f"/api/v1/admin/tenants/{tenant.id}/transfer-ownership"
    base = {"reason": "Business was sold", "confirm_name": tenant.name}
    assert (await client.post(url, json={**base, "new_owner_email": f"x-{key}@example.com", "new_owner_name": "X", "confirm_name": "wrong"})).status_code == 422
    assert (await client.post(url, json={**base, "new_owner_email": owner.email})).status_code == 422
    assert (await client.post(url, json={**base, "new_owner_email": f"nobody-{key}@example.com"})).status_code == 422  # a new email needs a name
    elsewhere = Tenant(name=f"Other {key}", slug=f"other-{key}")
    db.add(elsewhere)
    await db.flush()
    db.add(User(tenant_id=elsewhere.id, email=f"taken-{key}@example.com", full_name="Taken", hashed_password="x", is_active=True))
    await db.flush()
    assert (await client.post(url, json={**base, "new_owner_email": f"taken-{key}@example.com"})).status_code == 409
    await db.refresh(owner)
    assert owner.is_superuser is True  # nothing changed
