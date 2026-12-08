"""Request lifecycle on a real database (rolled back): every request keeps its record and reference, approval and execution
are kept apart, a failed execution keeps the decision, decided requests stay findable in every tab, timelines come from the
audit log, and one business never sees another's requests."""
import uuid
from datetime import date

import pytest

from app.core.exceptions import ValidationError
from app.modules.accounting.schemas.expense import ExpenseCreate
from app.modules.accounting.service import expense as expense_service
from app.modules.approvals import service, workspace
from app.modules.approvals.models import ApprovalRequest
from app.modules.hr.models.employee import Employee
from app.modules.hr.models.leave import LeaveRequest
from app.modules.hr.service.leave import delete_leave
from app.modules.inventory.models.product import Product
from tests.test_notification_center import setup

pytestmark = pytest.mark.db
TODAY = date(2026, 12, 8)


async def fresh(db, user):
    """The person as a request would load them (role and permissions included), after a commit expired them."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.modules.tenants.models import Role, User
    person = (await db.execute(select(User).where(User.id == user.id).options(selectinload(User.role_rel).selectinload(Role.permissions))
                               .execution_options(populate_existing=True))).scalar_one()
    person.remember_permissions()
    return person


async def tabs(db, user, source=None):
    user = await fresh(db, user)
    out = {}
    for tab in workspace.TABS:
        r = await workspace.requests(db, user, tab=tab, search=None, source=source, kind=None, status=None, branch_id=None, start=None, end=None, offset=0, limit=50)
        out[tab] = [i["reference"] or i["id"] for i in r["items"]]
    return out


async def test_an_approved_price_change_is_carried_out_and_stays_findable(db):
    s = await setup(db)
    product = Product(tenant_id=s.t.id, name="QA-Charger", sku=f"QA-{uuid.uuid4().hex[:6]}", price=10000, cost=6000, stock=5)
    db.add(product)
    await db.flush()
    req = await service.create_request(db, s.huye_bm, kind="price_change", subject_id=product.id, branch_id=s.huye.id,
                                       reason="Supplier raised the price", payload={"new_price": 12000}, notify=False)
    assert req.reference.startswith("REQ-") and req.execution_status is None
    assert req.reference in (await tabs(db, s.manager, "approval"))["mine"]
    await service.decide(db, await fresh(db, s.manager), req.id, approve=True, note="OK")
    await db.refresh(product)
    assert float(product.price) == 12000 and req.status == "approved" and req.execution_status == "executed" and req.executed_at
    seen = await tabs(db, s.manager, "approval")
    assert req.reference not in seen["mine"] + seen["pending"]
    assert all(req.reference in seen[t] for t in ("approved", "completed", "all"))
    assert req.reference in (await tabs(db, s.huye_bm, "approval"))["submitted"]
    timeline = (await workspace.detail(db, await fresh(db, s.manager), "approval", req.id))["timeline"]
    assert [t["action"] for t in timeline] == ["approval.requested", "approval.executed", "approval.approved"] or \
        [t["action"] for t in timeline][:1] == ["approval.requested"] and {"approval.approved", "approval.executed"} <= {t["action"] for t in timeline}


async def test_a_failed_execution_keeps_the_approval_and_the_reason(db):
    s = await setup(db)
    gone = ApprovalRequest(tenant_id=s.t.id, kind="price_change", status="pending", title="Price of a deleted product", subject_id=uuid.uuid4(),
                           payload={"new_price": 5}, requested_by=s.huye_bm.id, requested_by_name="QA-Huye BM", reference="REQ-90001")
    db.add(gone)
    await db.flush()
    await service.decide(db, await fresh(db, s.manager), gone.id, approve=True, note="OK")
    assert (gone.status, gone.execution_status) == ("approved", "failed") and "no longer exists" in gone.execution_error
    seen = await tabs(db, s.manager, "approval")
    assert "REQ-90001" in seen["approved"] and "REQ-90001" not in seen["completed"]
    again = await service.retry_execution(db, await fresh(db, s.manager), gone.id)
    assert again.execution_status == "failed"
    detail = await workspace.detail(db, await fresh(db, s.manager), "approval", gone.id)
    assert detail["request"]["can_retry"] and "approval.execution_failed" in [t["action"] for t in detail["timeline"]]


async def test_expenses_move_from_my_approvals_to_completed(db):
    s = await setup(db)
    e = await expense_service.create_expense(db, s.t.id, s.cashier.id, ExpenseCreate(title="QA-Fuel", amount=5000, expense_date=TODAY, category="Transport"), "QA-Cashier")
    assert e.reference in (await tabs(db, s.owner, "expense"))["mine"]
    await expense_service.approve_expense(db, s.t.id, e.id, s.owner.id, "QA-Owner")
    seen = await tabs(db, s.owner, "expense")
    assert e.reference not in seen["mine"] and all(e.reference in seen[t] for t in ("approved", "completed", "all"))
    assert e.reference in (await tabs(db, s.cashier, "expense"))["submitted"]


async def test_decided_leave_is_kept_and_businesses_are_apart(db):
    s = await setup(db)
    emp = Employee(tenant_id=s.t.id, employee_code=f"QA-{uuid.uuid4().hex[:6]}", first_name="QA", last_name="Worker", email=f"qa-{uuid.uuid4().hex[:6]}@test.local")
    db.add(emp)
    await db.flush()
    leave = LeaveRequest(tenant_id=s.t.id, employee_id=emp.id, leave_type="Annual", from_date=TODAY, to_date=TODAY, days=1, status="Approved")
    db.add(leave)
    await db.flush()
    with pytest.raises(ValidationError, match="kept for the record"):
        await delete_leave(db, s.t.id, leave.id)
    other = await setup(db)
    assert (await workspace.requests(db, other.owner, tab="all", search=None, source=None, kind=None, status=None, branch_id=None,
                                     start=None, end=None, offset=0, limit=50))["total"] == 0


async def test_summary_cards_and_status_filters_follow_the_records(db):
    s = await setup(db)
    db.add_all([ApprovalRequest(tenant_id=s.t.id, kind="price_change", status=st, title=f"QA {st}", subject_id=uuid.uuid4(), payload={"old_price": 1, "new_price": 2},
                                requested_by=s.huye_bm.id, reference=f"REQ-8{i:04d}", execution_status=ex)
                for i, (st, ex) in enumerate([("pending", None), ("approved", "executed"), ("approved", "failed"), ("rejected", None)])])
    await db.flush()
    manager = await fresh(db, s.manager)
    cards = await workspace.summary(db, manager)
    assert (cards["pending"], cards["approved"], cards["rejected"], cards["mine"]) == (1, 2, 1, 1)
    async def refs(status):
        r = await workspace.requests(db, manager, tab="all", search=None, source="approval", kind=None, status=status, branch_id=None, start=None, end=None, offset=0, limit=20)
        return sorted(i["reference"] for i in r["items"])
    assert await refs("completed") == ["REQ-80001"] and await refs("failed") == ["REQ-80002"]
    row = (await workspace.requests(db, manager, tab="mine", search="REQ-8", source=None, kind=None, status=None, branch_id=None, start=None, end=None, offset=0, limit=5))["items"][0]
    assert row["impact"] == "1 → 2" and row["can_decide"]
