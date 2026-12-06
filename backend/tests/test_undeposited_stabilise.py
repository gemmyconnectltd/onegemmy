"""Undeposited Funds stabilisation (6 Dec 2026 live QA): scenario, totals consistency, notifications, reports, ledger text and
search, the manager picker. Runs with Till Management off (the default), so nothing here depends on tills."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.exceptions import ForbiddenError, ValidationError
from app.modules.accounting.models.cash_control import CashRetentionCase
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.models.transaction_line import TransactionLine
from app.modules.accounting.schemas.cash_control import (
    CaseDecision,
    DepositDecision,
    RetentionInput,
)
from app.modules.accounting.schemas.workspace import ReportRequest
from app.modules.accounting.service import cash_control as cc
from app.modules.accounting.service.transaction import (
    create_customer_payment_transaction,
    create_sale_transaction,
)
from app.modules.accounting.service.workspace import generate
from app.modules.notifications.models import UserNotification
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_payment import OrderPayment
from tests.test_cash_qa import (  # noqa: F401 - shared fixture and helpers
    BASE,
    bal,
    business,
    client,
    dep,
    key,
    sell,
)

TODAY = datetime.now(UTC).date()


def held(reviewer, days=1, reason="bank_closed"):
    return RetentionInput(reason=reason, explanation="The bank closed before we arrived", expected_date=TODAY + timedelta(days=days), reviewer_id=reviewer.id)


async def notes(db, user, kind=None):
    stmt = select(UserNotification).where(UserNotification.user_id == user.id)
    if kind:
        stmt = stmt.where(UserNotification.kind == kind)
    return (await db.execute(stmt)).scalars().all()


@pytest.mark.db
async def test_scenario_vat_sale_bank_then_mobile_money_deposits(db):
    """8,000 cash + 2,000 bank (VAT included) → revenue + VAT = 10,000 once; deposit 5,000 to the bank; 3,000 held (case);
    deposit 3,000 to Mobile Money → nothing held, case fully deposited but its review still pending."""
    t, kigali, _, p, a = await business(db)
    total, vat = Decimal(10000), Decimal("1525.42")  # 18% included
    order = Order(tenant_id=t.id, order_number=f"VAT-{key()[:6]}", status="Completed", total=total, base_total=total, tax=vat, base_tax=vat,
                  branch_id=kigali.id, ordered_at=datetime.now(UTC), payment_method="cash", amount_paid=total, created_by=p["cashier"].id)
    db.add(order)
    await db.flush()
    txn = await create_sale_transaction(db, t.id, p["cashier"].id, order.id, float(total), order.order_number, tax=float(vat), payment_method="cash",
                                        amount_paid=8000.0, posting_date=TODAY, branch_id=kigali.id)
    await create_customer_payment_transaction(db, t.id, p["cashier"].id, order.id, Decimal(2000), order.order_number, "bank", payment_date=TODAY, branch_id=kigali.id)
    now = datetime.now(UTC)
    cash = OrderPayment(tenant_id=t.id, order_id=order.id, branch_id=kigali.id, reference=f"P-{key()[:6]}", amount=8000, base_amount=Decimal(8000),
                        payment_method="cash", status="Completed", paid_at=now, received_by=p["cashier"].id, accounting_transaction_id=txn, created_at=now)
    db.add(cash)
    await db.flush()
    credited = Decimal((await db.execute(select(func.sum(TransactionLine.amount)).join(Transaction).where(
        Transaction.order_id == order.id, TransactionLine.type == "credit", TransactionLine.account_id.in_([a["4000"].id, a["2100"].id])))).scalar_one())
    assert credited == 10000 and (await db.execute(select(func.count()).select_from(Transaction).where(Transaction.order_id == order.id, Transaction.type == "sale"))).scalar_one() == 1
    assert await bal(db, t, a["1010"]) == 2000

    with pytest.raises(ValidationError, match="3,000.00 of this cash stays undeposited"):
        await cc.create_deposit(db, p["cashier"], dep([cash], 5000, a["1010"]))  # a case is required
    first = await cc.create_deposit(db, p["cashier"], dep([cash], 5000, a["1010"], held(p["manager"])))
    assert await bal(db, t, a["1010"]) == 7000 and await bal(db, t, a["1000"]) == 3000
    case_id = first["cases"][0]["id"]
    second = await cc.create_deposit(db, p["cashier"], dep([cash], 3000, a["1020"]))  # Mobile Money: Dr 1020 / Cr 1000
    lines = (await db.execute(select(TransactionLine.account_id, TransactionLine.type, TransactionLine.amount).join(Transaction)
                              .where(Transaction.tenant_id == t.id, Transaction.reference == second["journal"]))).all()
    assert {(r.account_id, r.type, Decimal(r.amount)) for r in lines} == {(a["1020"].id, "debit", 3000), (a["1000"].id, "credit", 3000)}
    assert await bal(db, t, a["1000"]) == 0 and await bal(db, t, a["1020"]) == 3000
    case = await cc.case_detail(db, p["manager"], case_id)
    assert (case["outstanding"], case["deposit_progress"], case["review_status"], case["status"]) == (0, "deposited", "pending_review", "open")
    assert Decimal((await db.execute(select(func.sum(TransactionLine.amount)).join(Transaction).where(
        Transaction.tenant_id == t.id, TransactionLine.account_id == a["4000"].id, TransactionLine.type == "credit"))).scalar_one()) == total - vat  # no new revenue


@pytest.mark.db
async def test_totals_are_the_same_on_the_batch_row_case_dashboard_and_reports(db):
    """RET-000002 showed 16,000 / 13,000 while its batch showed 24,000 / 21,000: every screen now reads one calculation."""
    t, kigali, _, p, a = await business(db)
    _, s1 = await sell(db, t, kigali, p["cashier"], cash=8000)
    first = await cc.create_deposit(db, p["finance"], dep(s1, 5000, a["1010"], held(p["manager"])))
    await cc.decide_case(db, p["manager"], first["cases"][0]["id"], CaseDecision(action="approve"))
    await cc.create_deposit(db, p["finance"], dep(s1, 3000, a["1010"]))
    _, s2 = await sell(db, t, kigali, p["cashier"], cash=16000)
    second = await cc.create_deposit(db, p["finance"], dep(s2, 13000, a["1010"], held(p["manager"])))
    batch = (await cc.batches(db, p["finance"], {}))[0]
    case = await cc.case_detail(db, p["finance"], second["cases"][0]["id"])
    board = await cc.dashboard(db, p["finance"], TODAY, TODAY)
    branch = next(r for r in (await cc.report(db, p["owner"], "branches", {}))["rows"] if r["name"] == "Kigali")
    assert (batch["collected"], batch["banked"], batch["outstanding"]) == (24000, 21000, 3000)
    assert (case["batch"]["collected"], case["batch"]["banked"], case["batch"]["outstanding"]) == (24000, 21000, 3000)
    assert (board["kpis"]["collected"], board["kpis"]["banked"], board["kpis"]["undeposited"]) == (24000, 21000, 3000)
    assert (branch["collected"], branch["banked"], branch["outstanding"]) == (24000, 21000, 3000)
    assert (case["retained"], case["outstanding"]) == (3000, 3000)  # the case's own part, shown separately


@pytest.mark.db
async def test_a_batch_row_shows_its_open_case_and_keeps_closed_ones_in_history(db):
    t, kigali, _, p, a = await business(db)
    _, s1 = await sell(db, t, kigali, p["cashier"], cash=3000)
    made = await cc.create_deposit(db, p["finance"], dep(s1, 1000, a["1010"], held(p["manager"])))
    await cc.decide_case(db, p["manager"], made["cases"][0]["id"], CaseDecision(action="approve"))
    await cc.create_deposit(db, p["finance"], dep(s1, 2000, a["1010"]))
    row = (await cc.batches(db, p["finance"], {}))[0]
    assert row["case"] is None and [c["reference"] for c in row["closed_cases"]] == [made["cases"][0]["reference"]]
    _, s2 = await sell(db, t, kigali, p["cashier"], cash=5000)
    again = await cc.create_deposit(db, p["finance"], dep(s2, 1000, a["1010"], held(p["manager"])))
    row = (await cc.batches(db, p["finance"], {}))[0]
    new = next(c for c in again["cases"] if c["id"] != made["cases"][0]["id"])
    assert row["case"]["id"] == new["id"] and row["case"]["status"] == "open" and len(row["closed_cases"]) == 1


@pytest.mark.db
async def test_self_approval_is_403_over_http_and_another_manager_approves_with_a_comment(db, client):  # noqa: F811
    t, kigali, _, p, a = await business(db)
    pol = await cc.policy(db, t.id)
    pol.approve_comment_above = Decimal(1000)
    _, pays = await sell(db, t, kigali, p["manager"], cash=5000)  # the manager's own cash
    made = await cc.create_deposit(db, p["manager"], dep(pays, 2000, a["1010"], held(p["manager2"])))
    case_id = made["cases"][0]["id"]
    async with client(p["manager"]) as c:
        r = await c.post(BASE + f"/cases/{case_id}/decision", json={"action": "approve", "comment": "mine"})
        assert r.status_code == 403 and "can't approve cash you collected or explained" in r.json()["message"]
    async with client(p["manager2"]) as c:
        assert (await c.post(BASE + f"/cases/{case_id}/decision", json={"action": "approve"})).status_code == 422  # comment needed above 1,000
        r = await c.post(BASE + f"/cases/{case_id}/decision", json={"action": "approve", "comment": "Checked the safe"})
        assert r.status_code == 200 and r.json()["data"]["review_status"] == "approved"


@pytest.mark.db
async def test_overdue_case_is_flagged_reported_and_notified_once(db):
    t, kigali, _, p, a = await business(db)
    _, pays = await sell(db, t, kigali, p["cashier"], cash=4000)
    made = await cc.create_deposit(db, p["cashier"], dep(pays, 1000, a["1010"], held(p["manager"])))
    case_id = made["cases"][0]["id"]
    (await db.get(CashRetentionCase, case_id)).expected_date = TODAY - timedelta(days=1)
    await db.flush()
    brief = (await cc.cases(db, p["manager"], {"status": "overdue"}, 0, 10))["items"]
    assert [c["id"] for c in brief] == [case_id] and brief[0]["overdue"]
    assert (await cc.report(db, p["owner"], "aging", {"status": "overdue"}))["overdue"] == 3000
    assert await cc.notify_overdue(db, t.id) >= 2  # preparer/cashier and the branch manager
    assert await cc.notify_overdue(db, t.id) == 0  # never twice for the same date
    assert len(await notes(db, p["cashier"], "cash_case_overdue")) == 1
    assert len(await notes(db, p["manager"], "cash_case_overdue")) == 1


@pytest.mark.db
async def test_review_and_return_notifications(db):
    t, kigali, _, p, a = await business(db)
    _, pays = await sell(db, t, kigali, p["cashier"], cash=4000)
    made = await cc.create_deposit(db, p["cashier"], dep(pays, 1000, a["1010"], held(p["manager"])))
    waiting = await notes(db, p["manager"], "cash_case_review")
    assert len(waiting) == 1 and waiting[0].link.endswith(f"case={made['cases'][0]['id']}")
    await cc.decide_case(db, p["manager"], made["cases"][0]["id"], CaseDecision(action="clarify", comment="Which bank?"))
    assert len(await notes(db, p["cashier"], "cash_case_clarification")) == 1
    from app.modules.notifications import service as ns
    mine = await ns.mine(db, p["cashier"])
    assert mine["unread"] == 1
    assert (await ns.mark_read(db, p["cashier"]))["unread"] == 0


@pytest.mark.db
async def test_aging_any_open_status_versus_all_including_closed(db):
    t, kigali, _, p, a = await business(db)
    _, pays = await sell(db, t, kigali, p["cashier"], cash=3000)
    made = await cc.create_deposit(db, p["finance"], dep(pays, 1000, a["1010"], held(p["manager"])))
    await cc.decide_case(db, p["manager"], made["cases"][0]["id"], CaseDecision(action="approve"))
    await cc.create_deposit(db, p["finance"], dep(pays, 2000, a["1010"]))
    assert (await cc.report(db, p["owner"], "aging", {}))["rows"] == []  # "Any open status"
    everything = (await cc.report(db, p["owner"], "aging", {"status": "all"}))["rows"]
    assert [r["case"] for r in everything] == [made["cases"][0]["reference"]] and everything[0]["status"] == "closed"


@pytest.mark.db
async def test_ledger_reversal_text_and_search_by_source_reference(db):
    t, kigali, _, p, a = await business(db)
    order, pays = await sell(db, t, kigali, p["cashier"], cash=5000, bank=1000)
    made = await cc.create_deposit(db, p["finance"], dep(pays[:1], 5000, a["1010"]))
    await cc.decide_deposit(db, p["finance"], made["id"], DepositDecision(action="reverse", reason="Slip belongs to another branch"))
    expected = f"Reversal of {made['reference']} (bank ref QA-SLIP) — reason: Slip belongs to another branch"
    texts = set((await db.execute(select(TransactionLine.description).join(Transaction).where(
        Transaction.tenant_id == t.id, Transaction.type == "reversal"))).scalars())
    assert texts == {expected}
    # "ORD-…" finds both the sale journal and the linked customer payment journal.
    gl = await generate(db, p["owner"], ReportRequest(kind="general-ledger", from_date=TODAY, to_date=TODAY, search=order.order_number))
    journals = {row["reference"] for row in gl["rows"]}
    kinds = set((await db.execute(select(Transaction.type).where(Transaction.tenant_id == t.id, Transaction.reference.in_(journals)))).scalars())
    assert {"sale", "customer_payment"} <= kinds  # the payment journal is linked to the order, not named after it
    rev = await generate(db, p["owner"], ReportRequest(kind="general-ledger", from_date=TODAY, to_date=TODAY, search=made["journal"]))
    assert {r["name"] for r in rev["rows"]} >= {expected}  # the reversal is found by the journal it undoes


@pytest.mark.db
async def test_manager_picker_offers_only_managers_of_the_cases_branch(db):
    t, kigali, musanze, p, a = await business(db)
    unassigned = p["manager2"]
    unassigned.branch_id, unassigned.branch_ids = None, None
    await db.flush()
    kigali_names = {x["name"] for x in await cc.reviewers(db, p["cashier"], kigali.id, p["cashier"].id)}
    assert "QA Manager" in kigali_names and "QA Manager Two" not in kigali_names and "QA Owner" in kigali_names
    assert "QA Manager" not in {x["name"] for x in await cc.reviewers(db, p["cashier2"], musanze.id, p["cashier2"].id)}
    with pytest.raises((ValidationError, ForbiddenError)):
        _, pays = await sell(db, t, kigali, p["cashier"], cash=2000)
        await cc.create_deposit(db, p["cashier"], dep(pays, 1000, a["1010"], held(unassigned)))
