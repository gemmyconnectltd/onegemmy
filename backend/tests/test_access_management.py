"""Users -> Access Management and Roles & Permissions: effective access, safe role changes and tenant isolation."""
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import get_db
from app.core.exceptions import ConflictError
from app.core.security import create_access_token
from app.main import app
from app.modules.billing.repository import BillingRepository
from app.modules.tenants.models import Branch, Role, Tenant, User
from app.modules.tenants.schemas import RoleUpdate
from app.modules.tenants.service import (
    access,
    delete_role,
    ensure_permissions_seeded,
    seed_default_roles,
    update_role,
)

API = "/api/v1/tenants"


@pytest.fixture(autouse=True)
def plan_entitlements_on(monkeypatch):
    """These tests are about plans deciding module access, which is switched off by default (ENFORCE_PLAN_ENTITLEMENTS)."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "ENFORCE_PLAN_ENTITLEMENTS", True)


def plan(monkeypatch, *modules):
    sub = SimpleNamespace(terms={"modules": list(modules)}, plan_id=uuid.uuid4(), status="active", period_end=datetime.now(UTC) + timedelta(days=20))
    monkeypatch.setattr(BillingRepository, "subscription", AsyncMock(return_value=sub))
    monkeypatch.setattr(BillingRepository, "first_unpaid", AsyncMock(return_value=None))


async def business(db, label):
    key = uuid.uuid4().hex[:8]
    tenant = Tenant(name=f"{label} {key}", slug=f"{label.lower()}-{key}", is_active=True, subscription_status="active")
    db.add(tenant)
    await db.flush()
    await ensure_permissions_seeded(db)
    await seed_default_roles(db, tenant.id)
    await db.flush()
    roles = {r.name: r for r in (await db.execute(select(Role).where(Role.tenant_id == tenant.id))).scalars().all()}
    remera, kimironko = Branch(tenant_id=tenant.id, name="Remera", is_main=True), Branch(tenant_id=tenant.id, name="Kimironko")
    db.add_all([remera, kimironko])
    await db.flush()  # the branches need ids before anyone is assigned to them
    owner = User(tenant_id=tenant.id, email=f"o{key}@x.test", hashed_password="x", full_name="Olive Owner", role="owner", is_superuser=True, is_active=True)
    cashier = User(tenant_id=tenant.id, email=f"c{key}@x.test", hashed_password="x", full_name="Cathy Cashier", role="cashier", role_id=roles["Cashier"].id,
                   branch_id=remera.id, branch_ids=[str(remera.id)], is_active=True)
    db.add_all([owner, cashier])
    await db.flush()
    return tenant, roles, owner, cashier, remera, kimironko


def client(db, user):
    async def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    token = create_access_token(str(user.id), {"tenant_id": str(user.tenant_id) if user.tenant_id else None})
    return AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t", headers={"Authorization": f"Bearer {token}"})


@pytest.mark.db
async def test_system_roles_are_protected_and_a_role_in_use_cannot_be_deleted(db):
    tenant, roles, _, cashier, *_ = await business(db, "Roles")
    with pytest.raises(ConflictError, match="built-in"):
        await delete_role(db, tenant.id, roles["Cashier"].id)
    with pytest.raises(ConflictError, match="can't be renamed"):
        await update_role(db, tenant.id, roles["Cashier"].id, RoleUpdate(name="Till"))
    await update_role(db, tenant.id, roles["Cashier"].id, RoleUpdate(description="Front till"))  # editing the description is fine
    custom = Role(tenant_id=tenant.id, name="Shift lead")
    db.add(custom)
    await db.flush()
    cashier.role_id = custom.id
    await db.flush()
    with pytest.raises(ConflictError, match="1 person has this role"):
        await delete_role(db, tenant.id, custom.id)
    cashier.role_id = roles["Cashier"].id
    await db.flush()
    await delete_role(db, tenant.id, custom.id)
    assert (await db.execute(select(Role).where(Role.id == custom.id))).scalar_one_or_none() is None


@pytest.mark.db
async def test_effective_access_combines_permissions_with_the_business_module_state(db, monkeypatch):
    tenant, _, owner, cashier, remera, _ = await business(db, "Access")
    plan(monkeypatch, "inventory", "sales", "accounting")
    tenant.module_activation = {"accounting": False}  # the business turned Accounting off
    await db.flush()
    view = await access.user_access(db, tenant.id, cashier)
    by = {m["key"]: m for m in view["modules"]}
    assert by["sales"]["effective_view"] and by["sales"]["effective_change"]  # a cashier sells
    assert by["inventory"]["effective_view"]  # a cashier looks products and stock up
    # A business switch or plan restriction always wins over what the role allows.
    assert by["accounting"]["can_view"]
    assert not by["accounting"]["effective_change"] and not by["hr"]["effective_view"]
    assert by["manufacturing"]["status"] == "not_included" and not by["manufacturing"]["effective_view"]
    assert view["branches"] == {"all": False, "branches": [{"id": str(remera.id), "name": "Remera"}]}
    # The owner holds every permission, yet a turned-off module is still read-only and one outside the plan is closed.
    owner_by = {m["key"]: m for m in (await access.user_access(db, tenant.id, owner))["modules"]}
    assert owner_by["accounting"]["effective_view"] and not owner_by["accounting"]["effective_change"]
    assert not owner_by["manufacturing"]["effective_view"] and owner_by["sales"]["effective_change"]
    assert (await access.user_access(db, tenant.id, owner))["branches"]["all"] is True


@pytest.mark.db
async def test_the_permission_matrix_comes_from_the_real_catalogue(db, monkeypatch):
    tenant, roles, *_ = await business(db, "Matrix")
    plan(monkeypatch, "inventory", "sales")
    view = await access.role_access(db, tenant.id, roles["Cashier"])
    assert view["role"]["built_in"] and view["role"]["users"] == 1
    catalogue = {p.name for p in await access.permission_catalog(db)}
    cells = [a for g in view["groups"] for r in g["resources"] for a in r["actions"].values()]
    assert {c["name"] for c in cells} == catalogue  # nothing invented, nothing missing
    granted = {c["name"] for c in cells if c["granted"]}
    assert {"pos:create", "orders:create", "items:read"} <= granted and "items:delete" not in granted
    assert {g["module"] for g in view["groups"]} >= {"sales", "inventory", "accounting", "business"}
    assert next(g for g in view["groups"] if g["module"] == "accounting")["status"] == "not_included"


@pytest.mark.db
async def test_access_summary_filters_counts_and_never_shows_another_business(db, monkeypatch):
    tenant, roles, owner, cashier, remera, kimironko = await business(db, "Summary")
    _, _, other_owner, *_ = await business(db, "Other")
    plan(monkeypatch, "inventory", "sales")
    everyone = await access.access_summary(db, tenant.id, search=None, role_id=None, branch_id=None, status=None, offset=0, limit=25)
    assert {r["email"] for r in everyone["items"]} == {owner.email, cashier.email}
    assert everyone["summary"]["total_users"] == 2 and everyone["summary"]["active_users"] == 2
    row = next(r for r in everyone["items"] if r["id"] == str(cashier.id))
    assert row["role"] == "Cashier" and row["branches"] == [{"id": str(remera.id), "name": "Remera"}] and "sales" in row["modules"] and "hr" not in row["modules"]
    assert next(r for r in everyone["items"] if r["id"] == str(owner.id))["all_branches"] is True
    only = lambda **kw: access.access_summary(db, tenant.id, **{"search": None, "role_id": None, "branch_id": None, "status": None, "offset": 0, "limit": 25, **kw})
    assert [r["email"] for r in (await only(role_id=roles["Cashier"].id))["items"]] == [cashier.email]
    assert {r["email"] for r in (await only(branch_id=kimironko.id))["items"]} == {owner.email}  # unrestricted people reach every branch
    assert [r["email"] for r in (await only(search="cathy"))["items"]] == [cashier.email]
    cashier.is_active = False
    await db.flush()
    assert [r["email"] for r in (await only(status="inactive"))["items"]] == [cashier.email]
    assert other_owner.email not in {r["email"] for r in everyone["items"]}


@pytest.mark.db
async def test_access_endpoints_need_permission_and_stay_inside_the_business(db, monkeypatch):
    _, roles, owner, cashier, *_ = await business(db, "Http")
    _, _, other_owner, other_cashier, *_ = await business(db, "Foreign")
    plan(monkeypatch, "inventory", "sales")
    try:
        async with client(db, cashier) as till:  # a cashier holds neither users:read nor roles:read
            assert (await till.get(f"{API}/users/access-summary")).status_code == 403
            assert (await till.get(f"{API}/users/{owner.id}/access")).status_code == 403
            assert (await till.get(f"{API}/roles/{roles['Cashier'].id}/access")).status_code == 403
        async with client(db, owner) as admin:
            ok = await admin.get(f"{API}/users/{cashier.id}/access")
            assert ok.status_code == 200 and ok.json()["data"]["user"]["role"] == "Cashier"
            assert (await admin.get(f"{API}/users/{other_cashier.id}/access")).status_code == 404  # someone else's employee
            assert (await admin.get(f"{API}/roles/{roles['Cashier'].id}/access")).status_code == 200
            foreign_role = (await db.execute(select(Role).where(Role.tenant_id == other_owner.tenant_id, Role.name == "Cashier"))).scalar_one()
            assert (await admin.get(f"{API}/roles/{foreign_role.id}/access")).status_code == 404
            assert (await admin.delete(f"{API}/roles/{roles['Admin'].id}")).status_code == 409
            summary = await admin.get(f"{API}/users/access-summary?status=active")
            assert summary.status_code == 200 and summary.json()["data"]["summary"]["total_users"] == 2
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_a_role_change_takes_effect_on_the_very_next_request(db, monkeypatch):
    """Access is read from the database on every request, never from the sign-in token, so revoking is immediate."""
    _, roles, owner, cashier, *_ = await business(db, "Revoke")
    officer_id, cashier_role_id = str(roles["Inventory Officer"].id), str(roles["Cashier"].id)  # read before expire_all below
    plan(monkeypatch, "inventory", "sales")
    monkeypatch.setattr("app.modules.billing.worker.sync_usage", AsyncMock())  # usage billing is not what this test is about
    try:
        async with client(db, cashier) as till, client(db, owner) as admin:
            assert (await till.post(f"{API}/inventory/products", json={"name": "Widget", "price": 1})).status_code == 403
            promoted = await admin.patch(f"{API}/users/{cashier.id}", json={"role_id": officer_id})
            assert promoted.status_code == 200, promoted.text
            db.expire_all()  # one test session stands in for each request's own session
            assert (await till.post(f"{API}/inventory/products", json={"name": "Widget", "price": 1})).status_code != 403
            demoted = await admin.patch(f"{API}/users/{cashier.id}", json={"role_id": cashier_role_id})
            assert demoted.status_code == 200
            db.expire_all()
            assert (await till.post(f"{API}/inventory/products", json={"name": "Widget", "price": 1})).status_code == 403
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_module_detail_lists_the_roles_that_can_use_it_and_its_history(db, monkeypatch):
    _, _, owner, cashier, *_ = await business(db, "Detail")
    plan(monkeypatch, "inventory", "sales")
    try:
        async with client(db, owner) as admin:
            await admin.patch(f"{API}/me/modules/sales", json={"enabled": False})
            await admin.patch(f"{API}/me/modules/sales", json={"enabled": True})
            body = (await admin.get(f"{API}/me/modules/sales/access")).json()["data"]
            assert body["status"] == "enabled" and body["owners"] == 1
            cashier_row = next(r for r in body["roles"] if r["name"] == "Cashier")
            assert cashier_row["can_change"] and cashier_row["users"] == 1
            assert all(r["name"] != "Viewer" or not r["can_change"] for r in body["roles"])
            assert {h["action"] for h in body["history"][:2]} == {"tenant.module.enable", "tenant.module.disable"}
            assert (await admin.get(f"{API}/me/modules/nonsense/access")).status_code == 404
        async with client(db, cashier) as till:
            assert (await till.get(f"{API}/me/modules/sales/access")).status_code == 403
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_missing_builtin_roles_can_be_added_without_touching_existing_ones(db, monkeypatch):
    tenant, roles, owner, cashier, *_ = await business(db, "Seed")
    plan(monkeypatch, "inventory", "sales")
    monkeypatch.setattr("app.modules.billing.worker.sync_usage", AsyncMock())
    # An older business that never got Branch Manager, and whose Cashier role was deliberately tightened.
    manager = roles["Branch Manager"]
    await db.delete(manager)
    cashier_role = roles["Cashier"]
    cashier_role.permissions = [p for p in cashier_role.permissions if p.name != "contacts:create"]
    await db.flush()
    kept = {p.name for p in cashier_role.permissions}
    try:
        async with client(db, owner) as admin:
            first = await admin.post(f"{API}/roles/seed-defaults")
            assert first.status_code == 200 and first.json()["data"]["added"] == ["Branch Manager"]
            again = await admin.post(f"{API}/roles/seed-defaults")
            assert again.json()["data"]["added"] == []
        async with client(db, cashier) as till:
            assert (await till.post(f"{API}/roles/seed-defaults")).status_code == 403  # needs permission to change roles
    finally:
        app.dependency_overrides.clear()
    await db.refresh(cashier_role, attribute_names=["permissions"])
    assert {p.name for p in cashier_role.permissions} == kept  # existing roles were not rewritten
    assert (await db.execute(select(Role).where(Role.tenant_id == tenant.id, Role.name == "Branch Manager"))).scalar_one()


@pytest.mark.db
async def test_employee_feature_switch_limits_default_access_in_detail_and_summary(db, monkeypatch):
    tenant, _, _, employee, *_ = await business(db, "FeatureSwitch")
    plan(monkeypatch, "inventory", "sales")
    employee.role_id = None
    employee.disabled_modules = ["inventory"]
    await db.flush()

    async def inventory_access():
        detail = await access.user_access(db, tenant.id, employee)
        summary = await access.access_summary(
            db, tenant.id, search=None, role_id=None, branch_id=None,
            status=None, offset=0, limit=20,
        )
        row = next(r for r in summary["items"] if r["id"] == str(employee.id))
        module = next(m for m in detail["modules"] if m["key"] == "inventory")
        return module, row

    module, row = await inventory_access()
    assert module["can_view"] and module["can_change"]
    assert module["blocked"] and not module["effective_view"]
    assert "inventory" not in row["modules"] and "sales" in row["modules"]
    employee.disabled_modules = []
    await db.flush()
    module, row = await inventory_access()
    assert module["effective_view"] and module["effective_change"]
    assert "inventory" in row["modules"]


@pytest.mark.db
async def test_platform_can_manage_employee_features_with_tenant_isolation(db, monkeypatch):
    tenant, roles, owner, employee, *_ = await business(db, "PlatformAccess")
    # A business from before: its roles carry the everyday ticks (view and edit across operations, selling).
    from tests.everyday_access import everyday
    roles["Cashier"].permissions = await everyday(db, *roles["Cashier"].permissions)
    await db.flush()
    other, _, _, foreign, *_ = await business(db, "ForeignAccess")
    monkeypatch.setattr("app.modules.billing.worker.sync_usage", AsyncMock())
    plan(monkeypatch, "inventory", "sales", "accounting")
    platform = User(
        email=f"{uuid.uuid4()}@platform.test", hashed_password="x", full_name="Platform",
        role="superadmin", is_superuser=True, is_active=True,
    )
    db.add(platform)
    await db.flush()
    path = f"/api/v1/admin/tenants/{tenant.id}/users/{employee.id}/access"
    try:
        async with client(db, platform) as admin:
            response = await admin.get(path)
            assert response.status_code == 200, response.text
            assert response.json()["data"]["user"]["id"] == str(employee.id)
            response = await admin.patch(path + "/expenses", json={"enabled": False})
            assert response.status_code == 200, response.text
            finance = {m["key"]: m for m in response.json()["data"]["modules"]}
            assert finance["expenses"]["blocked"] and not finance["expenses"]["effective_view"]
            assert finance["sales"]["effective_view"]  # switching one feature off leaves the rest of their work alone
            assert (await admin.patch(path + "/expenses", json={"enabled": True})).status_code == 200
            response = await admin.patch(path + "/accounting", json={"enabled": False})
            assert response.status_code == 200, response.text
            finance = {m["key"]: m for m in response.json()["data"]["modules"]}
            assert not finance["accounting"]["effective_view"]
            assert finance["expenses"]["effective_view"] and finance["debts"]["effective_view"]
            async with client(db, employee) as staff:
                for endpoint in ("/expense-management/search", "/debts/receivable/search"):
                    response = await staff.post(f"{API}{endpoint}", json={})
                    assert response.status_code == 200, response.text
                assert (await staff.get(f"{API}/accounting/accounts")).status_code == 403
            response = await admin.patch(path + "/inventory", json={"enabled": False})
            assert response.status_code == 200, response.text
            modules = {m["key"]: m for m in response.json()["data"]["modules"]}
            assert modules["inventory"]["blocked"] and not modules["inventory"]["effective_view"]
            assert modules["sales"]["effective_view"]
            assert (await admin.patch(path + "/sales", json={"enabled": False})).status_code == 200
            response = await admin.patch(path + "/inventory", json={"enabled": True})
            modules = {m["key"]: m for m in response.json()["data"]["modules"]}
            assert modules["inventory"]["effective_view"] and modules["sales"]["blocked"]
            tenant.features = {"inventory": False}
            await db.flush()
            response = await admin.patch(path + "/inventory", json={"enabled": True})
            inventory = next(m for m in response.json()["data"]["modules"] if m["key"] == "inventory")
            assert inventory["status"] == "restricted" and not inventory["effective_view"]
            assert (await admin.get(f"/api/v1/admin/tenants/{tenant.id}/users/{foreign.id}/access")).status_code == 404
            assert (await admin.patch(f"/api/v1/admin/tenants/{other.id}/users/{employee.id}/access/inventory", json={"enabled": False})).status_code == 404
            assert (await admin.patch(path + "/unknown", json={"enabled": False})).status_code == 422
            owner_path = f"/api/v1/admin/tenants/{tenant.id}/users/{owner.id}/access/inventory"
            assert (await admin.patch(owner_path, json={"enabled": False})).status_code == 422
        async with client(db, employee) as ordinary:
            assert (await ordinary.get(path)).status_code == 403
            assert (await ordinary.patch(path + "/inventory", json={"enabled": False})).status_code == 403
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_platform_permissions_are_individual_by_default_and_shared_only_explicitly(db, monkeypatch):
    tenant, roles, _, employee, *_ = await business(db, "IndividualPermissions")
    plan(monkeypatch, "inventory", "sales", "accounting")
    monkeypatch.setattr("app.modules.billing.worker.sync_usage", AsyncMock())
    other = User(tenant_id=tenant.id, email=f"{uuid.uuid4()}@example.test", full_name="Other cashier",
                 hashed_password="x", role="cashier", role_id=roles["Cashier"].id, is_active=True)
    admin = User(email=f"{uuid.uuid4()}@platform.test", full_name="Platform", hashed_password="x",
                 role="superadmin", is_superuser=True, is_active=True)
    db.add_all([other, admin])
    await db.flush()
    path = f"/api/v1/admin/tenants/{tenant.id}/team/users/{employee.id}/permissions"
    other_path = f"/api/v1/admin/tenants/{tenant.id}/team/users/{other.id}/permissions"
    try:
        async with client(db, admin) as platform:
            initial = (await platform.get(path)).json()["data"]
            create = next(r["actions"]["create"]["id"] for g in initial["groups"] for r in g["resources"] if r["resource"] == "expenses")
            payload = {"permission_ids": [*initial["permission_ids"], create], "expected_role_id": initial["role_id"],
                       "expected_permission_ids": initial["permission_ids"], "scope": "user"}
            response = await platform.put(path, json=payload)
            assert response.status_code == 200, response.text
            personal = response.json()["data"]
            assert personal["role_id"] != initial["role_id"] and create in personal["permission_ids"]
            unaffected = (await platform.get(other_path)).json()["data"]
            assert unaffected["role_id"] == initial["role_id"] and create not in unaffected["permission_ids"]
            assert (await platform.put(path, json=payload)).status_code == 409  # stale role snapshot
            payload = {"permission_ids": initial["permission_ids"], "expected_role_id": personal["role_id"],
                       "expected_permission_ids": personal["permission_ids"], "scope": "user"}
            response = await platform.put(path, json=payload)
            assert response.status_code == 200, response.text
            assert response.json()["data"]["role_id"] == personal["role_id"]  # reuse the dedicated role
            assert create not in response.json()["data"]["permission_ids"]
            shared = {"permission_ids": [*unaffected["permission_ids"], create], "expected_role_id": unaffected["role_id"],
                      "expected_permission_ids": unaffected["permission_ids"], "scope": "role"}
            assert (await platform.put(other_path, json=shared)).status_code == 200
            assert create in (await platform.get(other_path)).json()["data"]["permission_ids"]
            assert create not in (await platform.get(path)).json()["data"]["permission_ids"]
            activity = await platform.get(f"/api/v1/admin/tenants/{tenant.id}/team/users/{employee.id}/activity")
            assert activity.status_code == 200 and any(i["action"] == "user.permissions_updated" for i in activity.json()["data"]["items"])
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_platform_team_invite_profile_status_and_tenant_boundaries(db, monkeypatch):
    from app.modules.tenants.models import Department

    tenant, roles, owner, employee, branch, *_ = await business(db, "TeamManagement")
    foreign_tenant, foreign_roles, _, foreign_user, foreign_branch, *_ = await business(db, "OtherTeam")
    plan(monkeypatch, "sales", "inventory", "accounting")
    monkeypatch.setattr("app.modules.billing.worker.sync_usage", AsyncMock())
    email = AsyncMock()
    monkeypatch.setattr("app.modules.tenants.service.user.send_invite_email", email)
    department = Department(tenant_id=tenant.id, name="Local department")
    foreign_department = Department(tenant_id=foreign_tenant.id, name="Foreign department")
    admin = User(email=f"{uuid.uuid4()}@platform.test", full_name="Platform", hashed_password="x",
                 role="superadmin", is_superuser=True, is_active=True)
    db.add_all([department, foreign_department, admin])
    await db.flush()
    base = f"/api/v1/admin/tenants/{tenant.id}/team"
    try:
        async with client(db, admin) as platform:
            payload = {"email": f"invite-{uuid.uuid4().hex}@example.com", "full_name": "Invited cashier", "role_id": str(roles["Cashier"].id),
                       "department_id": str(department.id), "branch_id": str(branch.id), "branch_ids": [str(branch.id)]}
            response = await platform.post(base + "/invite", json=payload)
            assert response.status_code == 201, response.text
            invited = response.json()["data"]
            assert invited["role_id"] == payload["role_id"] and invited["branch_ids"] == payload["branch_ids"]
            assert "temp_password" not in invited and "hashed_password" not in invited
            email.assert_awaited_once()
            details = base + f"/users/{employee.id}"
            assert (await platform.patch(details, json={"full_name": "Changed name", "department_id": str(department.id)})).status_code == 200
            assert (await platform.patch(details, json={"department_id": str(foreign_department.id)})).status_code == 404
            assert (await platform.patch(details, json={"role_id": str(foreign_roles["Cashier"].id)})).status_code in (404, 422)
            assert (await platform.patch(details, json={"branch_ids": [str(foreign_branch.id)]})).status_code in (403, 422)
            assert (await platform.get(base + f"/users/{foreign_user.id}")).status_code == 404
            assert (await platform.get(base + f"/roles/{foreign_roles['Cashier'].id}/permissions")).status_code == 404
            assert (await platform.patch(details + "/status", json={"is_active": False})).json()["data"]["is_active"] is False
            assert (await platform.patch(details + "/status", json={"is_active": True})).json()["data"]["is_active"] is True
            owner_payload = {"permission_ids": [], "expected_role_id": None, "expected_permission_ids": [], "scope": "user"}
            assert (await platform.put(base + f"/users/{owner.id}/permissions", json=owner_payload)).status_code == 422
            assert (await platform.patch(base + f"/users/{owner.id}", json={"role_id": str(roles["Cashier"].id)})).status_code == 422
            assert (await platform.delete(base + f"/users/{owner.id}")).status_code in (409, 422)
            filtered = await platform.get(base + "/users?search=Invited&is_active=true")
            assert filtered.status_code == 200 and filtered.json()["data"]["total"] == 1
        async with client(db, employee) as staff:
            assert (await staff.get(details)).status_code == 403
            assert (await staff.post(base + "/invite", json=payload)).status_code == 403
            assert (await staff.put(details + "/permissions", json=owner_payload)).status_code == 403
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_member_create_permission_is_enforced_and_can_be_granted_individually(db, monkeypatch):
    tenant, _, _, employee, *_ = await business(db, "MemberCreateGrant")
    plan(monkeypatch, "accounting", "sales")
    monkeypatch.setattr("app.modules.billing.worker.sync_usage", AsyncMock())
    empty = Role(tenant_id=tenant.id, name="Empty member", permissions=[])
    db.add(empty)
    await db.flush()
    employee.role = "member"
    employee.role_id = empty.id
    admin = User(email=f"{uuid.uuid4()}@platform.test", full_name="Platform", hashed_password="x", role="superadmin", is_superuser=True, is_active=True)
    db.add(admin)
    await db.flush()
    path = f"/api/v1/admin/tenants/{tenant.id}/team/users/{employee.id}/permissions"
    try:
        async with client(db, employee) as staff:
            assert (await staff.post(f"{API}/expense-management", json={})).status_code == 403
        async with client(db, admin) as platform:
            current = (await platform.get(path)).json()["data"]
            create = next(r["actions"]["create"]["id"] for g in current["groups"] for r in g["resources"] if r["resource"] == "expenses")
            response = await platform.put(path, json={"permission_ids": [create], "expected_role_id": str(empty.id), "expected_permission_ids": [], "scope": "user"})
            assert response.status_code == 200, response.text
        async with client(db, employee) as staff:
            profile = (await staff.get(f"{API}/users/me")).json()["data"]
            assert "expenses:create" in profile["permissions"]
            assert (await staff.post(f"{API}/expense-management", json={})).status_code == 422  # now authorized; invalid body is checked
    finally:
        app.dependency_overrides.clear()


async def test_an_owner_can_choose_the_password_when_adding_or_resetting_a_user_and_is_told_when_email_fails(db, monkeypatch):
    from app.core.security import verify_password
    tenant, roles, owner, cashier, *_ = await business(db, "ChosenPassword")
    monkeypatch.setattr("app.modules.billing.worker.sync_usage", AsyncMock())
    monkeypatch.setattr("app.modules.tenants.service.enforce_limit", AsyncMock())
    invite = AsyncMock(return_value=False)  # the mail server is down
    reset_mail = AsyncMock(side_effect=RuntimeError("SMTP down"))
    monkeypatch.setattr("app.modules.tenants.service.user.send_invite_email", invite)
    monkeypatch.setattr("app.modules.tenants.service.user.send_temp_password_email", reset_mail)
    email = f"new{uuid.uuid4().hex[:6]}@example.com"
    try:
        async with client(db, owner) as c:
            short = await c.post(f"{API}/users", json={"email": email, "full_name": "Neo", "role": "cashier", "password": "abc"})
            assert short.status_code == 422 and "6 characters" in short.text
            made = await c.post(f"{API}/users", json={"email": email, "full_name": "Neo", "role": "cashier", "password": "duka2026"})
            assert made.status_code == 201, made.text
            assert made.json()["data"]["email_sent"] is False and "could not be sent" in made.json()["message"]
            assert invite.await_args.kwargs["temp_password"] == "duka2026"
            new = (await db.execute(select(User).where(User.email == email))).scalar_one()
            assert verify_password("duka2026", new.hashed_password)

            reset = await c.post(f"{API}/users/{cashier.id}/reset-password", json={"send_email": True, "password": "kigali1"})
            assert reset.status_code == 200, reset.text
            assert reset.json()["data"] == {**reset.json()["data"], "emailed": False, "password_chosen": True}
            assert "kigali1" not in reset.text  # the chosen password is not sent back
            await db.refresh(cashier)
            assert verify_password("kigali1", cashier.hashed_password)

            generated = await c.post(f"{API}/users/{cashier.id}/reset-password", json={"send_email": True})
            assert generated.status_code == 200 and "could not be sent" in generated.json()["message"]
            await db.refresh(cashier)
            assert not verify_password("kigali1", cashier.hashed_password)
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_platform_admin_manages_a_business_roles_create_copy_rename_restore_and_delete(db):
    tenant, roles, *_ = await business(db, "RoleCrud")
    admin = User(email=f"{uuid.uuid4()}@platform.test", full_name="Platform", hashed_password="x", role="superadmin", is_superuser=True, is_active=True)
    db.add(admin)
    await db.flush()
    base = f"/api/v1/admin/tenants/{tenant.id}/roles"
    try:
        async with client(db, admin) as c:
            listed = (await c.get(f"{base}?page_size=500")).json()["data"]["items"]
            cashier_row = next(r for r in listed if r["name"] == "Cashier")
            assert cashier_row["user_count"] == 1 and cashier_row["permission_count"] > 0 and cashier_row["built_in"]

            copy = await c.post(base, json={"name": "Night cashier", "description": "Late shift", "copy_from_role_id": str(roles["Cashier"].id)})
            assert copy.status_code == 201, copy.text
            copy_id = copy.json()["data"]["id"]
            copied = next(r for r in (await c.get(f"{base}?page_size=500")).json()["data"]["items"] if r["id"] == copy_id)
            assert copied["permission_count"] == cashier_row["permission_count"] and copied["user_count"] == 0

            renamed = await c.patch(f"{base}/{copy_id}", json={"name": "Evening cashier"})
            assert renamed.status_code == 200 and renamed.json()["data"]["name"] == "Evening cashier"
            assert (await c.patch(f"{base}/{roles['Cashier'].id}", json={"name": "Till"})).status_code == 409  # built-in names stay

            assert (await c.delete(f"{base}/{roles['Cashier'].id}")).status_code == 409  # built-in, and someone holds it
            assert (await c.delete(f"{base}/{copy_id}")).status_code == 200

            await c.delete(f"{base}/{roles['Viewer'].id}")  # refused: built-in roles can't be deleted
            restored = await c.post(f"{base}/restore-defaults")
            assert restored.status_code == 200 and restored.json()["data"]["added"] == 0
    finally:
        app.dependency_overrides.clear()
