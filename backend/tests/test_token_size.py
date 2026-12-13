"""Sign-in tokens stay small whatever a person may do.

Production incident (Dec 2026): the access token carried every permission name. Admins with ~310 permissions got ~8.4 KB
tokens, nginx refused the Authorization header (400, before the API, no CORS headers) and their dashboard never loaded.
The token now carries identity only; the server authorises from the database. These tests fail if a growing claim returns.
"""
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.security import decode_token, hash_password
from app.main import app
from app.modules.tenants.models import Branch, Permission, Role, User
from tests.test_pos_checkout_access import _till

LIMIT = 2048  # bytes for the whole "Authorization: Bearer <token>" header; nginx refuses over 8 KB by default


def _header(token: str) -> int:
    return len(f"Authorization: Bearer {token}".encode())


@pytest.mark.db
async def test_tokens_of_a_person_with_every_permission_stay_under_2_kb_and_access_comes_from_the_database(db, monkeypatch):
    tenant, branch, *_ = await _till(db, monkeypatch)
    everything = (await db.execute(select(Permission))).scalars().all()
    assert len(everything) > 100  # the table this test is about
    role = Role(tenant_id=tenant.id, name="Everything", permissions=list(everything))
    db.add(role)
    await db.flush()
    branches = [Branch(tenant_id=tenant.id, name=f"Branch {i:03d} with a fairly long name") for i in range(60)]
    db.add_all(branches)
    await db.flush()
    email = f"{'a' * 60}{uuid.uuid4().hex[:6]}@a-very-long-company-domain-name.example.com"
    person = User(tenant_id=tenant.id, email=email, full_name="A Person With A Really Quite Long Full Name " * 3, role="admin", role_id=role.id,
                  hashed_password=hash_password("Whatever2026"), is_active=True, branch_id=branch.id,
                  branch_ids=[str(b.id) for b in [branch, *branches]])
    db.add(person)
    await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t") as client:
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Whatever2026", "tenant_slug": tenant.slug})
        assert login.status_code == 200, login.text
        data = login.json()["data"]
        assert _header(data["access_token"]) < LIMIT, f"access token header is {_header(data['access_token'])} bytes"
        assert _header(data["refresh_token"]) < LIMIT, f"refresh token header is {_header(data['refresh_token'])} bytes"
        claims = decode_token(data["access_token"])
        assert "permissions" not in claims and "branch_ids" not in claims
        # The apps still get everything they need from the reply...
        assert len(data["user"]["permissions"]) == len(everything)

        # ...and the server authorises from the database: /users/me lists every permission for this small token.
        me = await client.get("/api/v1/tenants/users/me", headers={"Authorization": f"Bearer {data['access_token']}"})
        assert me.status_code == 200, me.text
        assert set(me.json()["data"]["permissions"]) == {p.name for p in everything}

        refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]})
        assert refreshed.status_code == 200, refreshed.text
        assert _header(refreshed.json()["data"]["access_token"]) < LIMIT
