"""Sales transaction dates, who recorded and who sold, backdating, own-sales history and offline sales. Real database, rolled back."""
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.core.exceptions import ForbiddenError, ValidationError
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.audit.models import AuditLog
from app.modules.inventory.models.product import Product
from app.modules.sales.models.order import Order
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import order as orders
from app.modules.tenants.models import Branch, Role, Tenant, User
from app.modules.tenants.service.role import ensure_permissions_seeded
from tests.test_request_lifecycle import fresh

pytestmark = pytest.mark.db


class Shop:
    pass


async def shop(db, monkeypatch, **rules) -> Shop:
    monkeypatch.setattr(settings, "ENFORCE_PLAN_ENTITLEMENTS", False)
    s = Shop()
    s.t = Tenant(name=f"QA-Dates-{uuid.uuid4().hex[:6]}", slug=uuid.uuid4().hex, currency="RWF", is_active=True, subscription_status="active",
                 timezone="Africa/Kigali", approval_rules=rules)
    db.add(s.t)
    await db.flush()
    s.branch = Branch(tenant_id=s.t.id, name="QA-Kigali", is_main=True, status="active")
    catalog = {p.name: p for p in await ensure_permissions_seeded(db)}
    cashier = Role(tenant_id=s.t.id, name=f"QA-Cashier-{uuid.uuid4().hex[:4]}", permissions=[catalog[p] for p in ("orders:create", "orders:read", "pos:create")])
    manager = Role(tenant_id=s.t.id, name=f"QA-Manager-{uuid.uuid4().hex[:4]}",
                   permissions=[catalog[p] for p in ("orders:create", "orders:read", "orders:approve", "orders:backdate", "pos:create")])
    s.product = Product(tenant_id=s.t.id, name="QA Soap", price=1000, cost=600, stock=100)
    db.add_all([s.branch, cashier, manager, s.product])
    await db.flush()

    def person(name, role, **kw):
        u = User(tenant_id=s.t.id, email=f"{uuid.uuid4().hex}@example.test", full_name=name, hashed_password="x", is_active=True, role="member",
                 role_id=role.id if role else None, **kw)
        db.add(u)
        return u
    s.alice, s.bob, s.manager = person("QA-Alice", cashier), person("QA-Bob", cashier), person("QA-Manager", manager)
    s.owner = person("QA-Owner", None, is_superuser=True)
    s.owner.role = "owner"
    await db.flush()
    for name in ("alice", "bob", "manager", "owner"):
        setattr(s, name, await fresh(db, getattr(s, name)))
    await seed_default_accounts(db, s.t.id)
    return s


def sale(s, **extra) -> OrderCreate:
    return OrderCreate(status="Completed", amount_paid=1000, payment_method="cash",
                       items=[OrderItemCreate(product_id=s.product.id, product_name=s.product.name, unit_price=1000, quantity=1)], **extra)


async def test_recorded_by_and_sold_by_are_kept_apart_and_the_creator_survives_a_salesperson_change(db, monkeypatch):
    s = await shop(db, monkeypatch)
    done = await orders.create_order(db, s.t.id, s.alice.id, sale(s, salesperson_id=s.bob.id), active_branch_id=s.branch.id)
    assert (done.created_by_name, done.salesperson_name, done.backdated) == ("QA-Alice", "QA-Bob", False)
    moved = await orders.change_salesperson(db, s.t.id, done.id, s.manager.id, "Credited to the manager", s.owner.id, "QA-Owner")
    assert (moved.created_by_name, moved.salesperson_name) == ("QA-Alice", "QA-Manager")


async def test_backdated_is_judged_on_the_kigali_business_day_not_utc(db, monkeypatch):
    s = await shop(db, monkeypatch)
    done = await orders.create_order(db, s.t.id, s.owner.id, sale(s), active_branch_id=s.branch.id)
    # Recorded 00:30 on 11 Dec in Kigali (22:30 UTC on 10 Dec). A sale at 23:50 Kigali on 10 Dec is backdated; one at 00:10 on 11 Dec
    # is not, although in UTC all three moments are on 10 Dec.
    recorded = datetime(2026, 12, 10, 22, 30, tzinfo=UTC)
    for sold, expected in ((datetime(2026, 12, 10, 21, 50, tzinfo=UTC), True), (datetime(2026, 12, 10, 22, 10, tzinfo=UTC), False)):
        await db.execute(update(Order).where(Order.id == done.id).values(ordered_at=sold, created_at=recorded))
        await db.flush()
        row = (await db.execute(select(Order).where(Order.id == done.id).execution_options(populate_existing=True))).unique().scalar_one()
        assert row.backdated is expected, sold
        listed = await orders.list_orders(db, s.t.id, backdated=True)
        assert (done.id in [o.id for o in listed]) is expected


async def test_backdating_is_open_by_default_and_audited_with_who_when_where(db, monkeypatch):
    s = await shop(db, monkeypatch)
    yesterday = datetime.now(UTC) - timedelta(days=1)
    assert await orders.require_backdating_allowed(db, s.alice, yesterday) is True  # open to the till, as before
    done = await orders.create_order(db, s.t.id, s.alice.id, sale(s, ordered_at=yesterday, backdate_reason="Power cut"), active_branch_id=s.branch.id)
    assert done.backdated is True
    entry = (await db.execute(select(AuditLog).where(AuditLog.tenant_id == s.t.id, AuditLog.action == "order.backdated"))).scalar_one()
    assert entry.entity_id == str(done.id) and entry.changes["reason"] == "Power cut" and entry.changes["branch_id"] == str(s.branch.id)
    assert entry.changes["recorded_by"] == str(s.alice.id) and entry.changes["reference"] == done.order_number


async def test_with_the_policy_on_only_authorised_people_backdate_and_a_reason_can_be_required(db, monkeypatch):
    s = await shop(db, monkeypatch, backdating_needs_permission=True, backdating_reason_required=True)
    yesterday = datetime.now(UTC) - timedelta(days=1)
    with pytest.raises(ForbiddenError):
        await orders.require_backdating_allowed(db, s.alice, yesterday, "Forgot")
    with pytest.raises(ValidationError, match="Say why"):
        await orders.require_backdating_allowed(db, s.manager, yesterday)
    assert await orders.require_backdating_allowed(db, s.manager, yesterday, "Entered late") is True
    assert await orders.require_backdating_allowed(db, s.owner, yesterday, "Entered late") is True
    assert await orders.require_backdating_allowed(db, s.alice, datetime.now(UTC)) is False  # today: not backdated, no rule applies


async def test_a_cashier_limited_to_own_sales_sees_what_they_recorded_and_what_they_sold(db, monkeypatch):
    s = await shop(db, monkeypatch, own_sales_only=True)
    for_bob = await orders.create_order(db, s.t.id, s.alice.id, sale(s, salesperson_id=s.bob.id), active_branch_id=s.branch.id)
    hers = await orders.create_order(db, s.t.id, s.alice.id, sale(s), active_branch_id=s.branch.id)
    managers = await orders.create_order(db, s.t.id, s.manager.id, sale(s), active_branch_id=s.branch.id)
    own_alice = await orders.own_sales_scope(db, s.alice)
    alice_sees = {o.id for o in await orders.list_orders(db, s.t.id, own_user_id=own_alice)}
    bob_sees = {o.id for o in await orders.list_orders(db, s.t.id, own_user_id=await orders.own_sales_scope(db, s.bob))}
    assert alice_sees == {for_bob.id, hers.id}  # recorded for Bob, and her own; never the manager's
    assert bob_sees == {for_bob.id}
    assert await orders.count_orders(db, s.t.id, own_user_id=own_alice) == 2
    assert await orders.own_sales_scope(db, s.manager) is None and managers.id  # approvers see everything


async def test_a_backdated_sale_into_a_closed_period_is_refused(db, monkeypatch):
    from app.modules.accounting.models.workspace import AccountingPreference
    s = await shop(db, monkeypatch)
    db.add(AccountingPreference(tenant_id=s.t.id, locked_through=date.today() - timedelta(days=3)))
    await db.flush()
    with pytest.raises(ValidationError, match="closed"):
        await orders.create_order(db, s.t.id, s.owner.id, sale(s, ordered_at=datetime.now(UTC) - timedelta(days=5)), active_branch_id=s.branch.id)


async def test_an_offline_sale_keeps_the_time_it_was_made_and_syncing_twice_makes_one_sale(db, monkeypatch):
    s = await shop(db, monkeypatch)
    queued_at = datetime.now(UTC) - timedelta(days=1, hours=2)
    payload = sale(s, client_order_id=f"offline-{uuid.uuid4().hex}", ordered_at=queued_at, backdate_reason="Recorded offline; synchronised later")
    first = await orders.create_order(db, s.t.id, s.alice.id, payload, active_branch_id=s.branch.id)
    again = await orders.create_order(db, s.t.id, s.alice.id, payload, active_branch_id=s.branch.id)
    assert again.id == first.id
    assert first.ordered_at == queued_at and first.created_at > queued_at and first.backdated is True  # sale time and sync time both kept
    assert (await db.execute(select(AuditLog.changes).where(AuditLog.action == "order.backdated", AuditLog.entity_id == str(first.id)))).scalar_one()["reason"] \
        == "Recorded offline; synchronised later"
