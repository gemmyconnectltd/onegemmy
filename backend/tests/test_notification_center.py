"""Notification center on a real database (rolled back): who is told about real events, in-app and by email, branch scope,
business rules, no duplicates, email retries, and one business never seeing another's notifications."""
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.modules.accounting.service.account import seed_default_accounts
from app.modules.inventory.models.product import Product
from app.modules.notifications import admin, service
from app.modules.notifications.engine import deliver_due, publish
from app.modules.notifications.models import NotificationDelivery, UserNotification
from app.modules.notifications.stock_alerts import check_tenant
from app.modules.tenants.models import Branch, Role, Tenant, User
from app.modules.tenants.service.role import ensure_permissions_seeded

pytestmark = pytest.mark.db


async def setup(db):
    t = Tenant(name=f"QA-N-{uuid.uuid4().hex[:6]}", slug=f"qa-n-{uuid.uuid4().hex[:10]}", currency="RWF", is_active=True, subscription_status="active")
    db.add(t)
    await db.flush()
    kigali, huye = Branch(tenant_id=t.id, name="QA-Kigali", status="active", is_main=True), Branch(tenant_id=t.id, name="QA-Huye", status="active")
    db.add_all([kigali, huye])
    await db.flush()
    catalog = {p.name: p for p in await ensure_permissions_seeded(db)}
    ops = Role(tenant_id=t.id, name="Operations Manager", permissions=[catalog["approvals:approve"]])
    bm = Role(tenant_id=t.id, name="Branch Manager", permissions=[])
    db.add_all([ops, bm])
    await db.flush()

    def person(name, **kw):
        return User(email=f"qa-{uuid.uuid4().hex[:8]}@test.local", hashed_password="x", full_name=name, tenant_id=t.id, is_active=True, **kw)
    owner = person("QA-Owner", role="owner", is_superuser=True)
    manager = person("QA-Ops", role="member", role_id=ops.id)
    huye_bm = person("QA-Huye BM", role="member", role_id=bm.id, branch_id=huye.id)
    kigali_bm = person("QA-Kigali BM", role="member", role_id=bm.id, branch_id=kigali.id)
    cashier = person("QA-Cashier", role="member", branch_id=huye.id)
    db.add_all([owner, manager, huye_bm, kigali_bm, cashier])
    await db.flush()
    await seed_default_accounts(db, t.id)
    return SimpleNamespace(t=t, kigali=kigali, huye=huye, owner=owner, manager=manager, huye_bm=huye_bm, kigali_bm=kigali_bm, cashier=cashier)


async def inbox(db, user):
    return (await db.execute(select(UserNotification).where(UserNotification.user_id == user.id))).scalars().all()


async def test_branch_scope_roles_dedupe_and_email_queue(db):
    s = await setup(db)
    # A transfer request reaches the Operations Manager and only the Branch Manager of the branch involved; not its author.
    for _ in range(2):  # sent twice: nobody is told twice
        await publish(db, s.t.id, "transfer.requested", title="Transfer TR-1", body="x", dedupe="t1", branch_ids=[s.huye.id], actor=s.owner.id)
    assert [len(await inbox(db, u)) for u in (s.manager, s.huye_bm, s.kigali_bm, s.cashier, s.owner)] == [1, 1, 0, 0, 0]
    n = (await inbox(db, s.huye_bm))[0]
    assert (n.category, n.severity, n.branch_id) == ("inventory", "info", s.huye.id)
    # Out of stock is emailed by default: one queued email per recipient.
    await publish(db, s.t.id, "inventory.out_of_stock", title="1 product is out of stock", body="QA-Cable", dedupe="o1", branch_ids=[s.huye.id])
    emails = (await db.execute(select(NotificationDelivery).where(NotificationDelivery.tenant_id == s.t.id))).scalars().all()
    assert sorted(e.email for e in emails) == sorted([s.manager.email, s.huye_bm.email]) and all(e.status == "queued" for e in emails)


async def test_business_rules_and_named_recipients(db):
    s = await setup(db)
    await admin.save_rule(db, s.owner, "transfer.requested", {"in_app": True, "email": True, "roles": ["Owner"], "branch_scope": "all"})
    await admin.add_recipient(db, s.owner, s.cashier.id, "transfer.requested", None)
    await publish(db, s.t.id, "transfer.requested", title="Transfer TR-2", body="x", dedupe="t2", branch_ids=[s.huye.id])
    assert [len(await inbox(db, u)) for u in (s.owner, s.cashier, s.manager, s.huye_bm)] == [1, 1, 0, 0]
    assert len((await db.execute(select(NotificationDelivery).where(NotificationDelivery.tenant_id == s.t.id))).scalars().all()) == 2
    await admin.save_settings(db, s.owner, {"enabled": False})
    assert await publish(db, s.t.id, "transfer.requested", title="Transfer TR-3", body="x", dedupe="t3") == 0
    with pytest.raises(Exception, match="Only the owner or an administrator"):
        await admin.overview(db, s.cashier)


async def test_emails_retry_then_fail_with_the_reason(db):
    s = await setup(db)
    await publish(db, s.t.id, "inventory.out_of_stock", title="Out", body="x", dedupe="o2", branch_ids=[s.huye.id])
    await db.commit()

    async def broken(*_):
        raise RuntimeError("SMTP down")
    for _ in range(5):
        await db.execute(NotificationDelivery.__table__.update().where(NotificationDelivery.tenant_id == s.t.id).values(next_attempt_at=NotificationDelivery.created_at))
        await deliver_due(db, send=broken)
    rows = (await db.execute(select(NotificationDelivery).where(NotificationDelivery.tenant_id == s.t.id))).scalars().all()
    assert {(r.status, r.attempts, r.last_error) for r in rows} == {("failed", 5, "SMTP down")}
    await admin.retry(db, s.owner, rows[0].id)
    sent = []

    async def ok(to, *_):
        sent.append(to)
    await deliver_due(db, send=ok)
    assert sent == [rows[0].email] and (await db.get(NotificationDelivery, rows[0].id)).status == "sent"


async def test_low_stock_is_one_summary_a_day_and_the_page_filters(db):
    s = await setup(db)
    db.add_all([Product(tenant_id=s.t.id, name=f"QA-Item {i}", sku=f"QA-{uuid.uuid4().hex[:6]}", price=100, cost=50, stock=i, min_stock=5) for i in range(3)])
    await db.flush()
    await check_tenant(db, s.t.id)
    await check_tenant(db, s.t.id)  # the next check the same day adds nothing
    titles = sorted(n.title for n in await inbox(db, s.manager))
    assert titles == ["1 product is out of stock", "2 products are low on stock"]
    page = await service.page(db, s.manager, category="inventory", unread=True, search="low", start=None, end=None, offset=0, limit=20)
    assert page["total"] == 1 and page["unread_by_category"] == {"inventory": 2}
    await service.mark_read(db, s.manager)
    assert (await service.mine(db, s.manager))["unread"] == 0
    other = await setup(db)
    assert (await service.mine(db, other.manager))["items"] == []


async def test_sidebar_badges_count_only_what_this_person_may_decide(db):
    from datetime import UTC, datetime, timedelta

    from app.modules.approvals.models import ApprovalRequest
    from app.modules.approvals.service import badges
    from app.modules.hr.models.leave import LeaveRequest  # noqa: F401  (registers the model)
    s = await setup(db)
    old = datetime.now(UTC) - timedelta(days=3)
    db.add_all([
        ApprovalRequest(tenant_id=s.t.id, kind="price_change", status="pending", title="Price", requested_by=s.huye_bm.id, branch_id=s.huye.id, payload={}, created_at=old),
        ApprovalRequest(tenant_id=s.t.id, kind="stock_transfer", status="pending", title="Transfer", requested_by=s.manager.id, branch_id=s.huye.id, payload={}),
        ApprovalRequest(tenant_id=s.t.id, kind="price_change", status="approved", title="Done", requested_by=s.huye_bm.id, payload={}),
    ])
    await db.flush()
    mine = await badges(db, s.manager)  # the second is their own request: not counted
    assert mine["/approvals"] == {"count": 1, "urgent": True} and mine["/inventory"] == {"count": 1, "urgent": True}
    owner = await badges(db, s.owner)
    assert owner["/approvals"]["count"] == 2 and owner["/inventory"]["count"] == 2
    assert await badges(db, s.cashier) == {}
