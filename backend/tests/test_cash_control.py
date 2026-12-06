"""Undeposited funds: every franc of till cash is traceable from the sale to its deposit, or explained while it is held.

Covers the acceptance scenarios A-J of the specification on real ledger postings."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.cash_control import CashCaseEvent, CashPolicy, CashRetentionCase
from app.modules.accounting.repository.reporting import ReportingRepository
from app.modules.accounting.schemas.cash_control import (
    CaseCreate,
    CaseDecision,
    CaseResponse,
    DepositCreate,
    DepositDecision,
    ReconciliationCreate,
    ReconciliationReview,
    RetentionInput,
)
from app.modules.accounting.service import cash_control as cc
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.accounting.service.transaction import create_sale_transaction
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_payment import OrderPayment
from app.modules.tenants.models import Branch, Permission, Role, Tenant, User
from app.modules.tenants.service import ensure_permissions_seeded

NOW = datetime.now(UTC)
TODAY = NOW.date()


def person(tenant, name, grants=(), branch=None, owner=False):
    user = User(tenant_id=tenant.id, email=f"{uuid.uuid4().hex}@x.test", hashed_password="x", full_name=name,
                role="owner" if owner else "member", is_superuser=owner, is_active=True,
                branch_id=branch.id if branch else None, branch_ids=[str(branch.id)] if branch else None)
    user.__dict__["_role_permission_names"] = tuple(grants)  # what remember_permissions() keeps for a signed-in user
    return user


@pytest.fixture
async def shop(db):
    tenant = Tenant(name="Cash Shop", slug=f"cash-{uuid.uuid4().hex[:10]}", currency="RWF", timezone="UTC", is_active=True)
    db.add(tenant)
    await db.flush()
    kigali, musanze = Branch(tenant_id=tenant.id, name="Kigali", is_main=True), Branch(tenant_id=tenant.id, name="Musanze")
    db.add_all([kigali, musanze])
    await db.flush()
    await seed_default_accounts(db, tenant.id)
    await ensure_permissions_seeded(db)
    catalog = {x.name: x for x in (await db.execute(select(Permission).where(Permission.resource == "cash_deposits"))).scalars()}
    reviewers = Role(tenant_id=tenant.id, name="Branch Manager", permissions=[catalog["cash_deposits:approve"]])
    db.add(reviewers)
    await db.flush()
    people = {
        "owner": person(tenant, "Owner", owner=True),
        "cashier": person(tenant, "Aline Cashier", ["cash_deposits:create", "pos:create"], kigali),
        "other": person(tenant, "Musanze Cashier", ["cash_deposits:create", "pos:create"], musanze),
        "manager": person(tenant, "Kigali Manager", ["cash_deposits:read", "cash_deposits:create", "cash_deposits:approve"], kigali),
        "finance": person(tenant, "Finance", ["banking:approve", "banking:read", "cash_deposits:read"]),
    }
    people["manager"].role_id = reviewers.id
    db.add_all(people.values())
    await db.flush()
    accounts = {a.code: a for a in (await db.execute(select(Account).where(Account.tenant_id == tenant.id))).scalars()}
    return tenant, kigali, musanze, people, accounts


async def sell(db, tenant, branch, cashier, amount, method="cash"):
    order = Order(tenant_id=tenant.id, order_number=f"S-{uuid.uuid4().hex[:8]}", status="Completed", total=amount, base_total=amount,
                  branch_id=branch.id, ordered_at=NOW, payment_method=method, amount_paid=amount, created_by=cashier.id)
    db.add(order)
    await db.flush()
    txn = await create_sale_transaction(db, tenant.id, cashier.id, order.id, float(amount), order.order_number, payment_method=method,
                                        amount_paid=float(amount), posting_date=TODAY, branch_id=branch.id)
    payment = OrderPayment(tenant_id=tenant.id, order_id=order.id, branch_id=branch.id, reference=f"PAY-{uuid.uuid4().hex[:8]}",
                           amount=amount, base_amount=Decimal(amount), payment_method=method, status="Completed", paid_at=NOW,
                           received_by=cashier.id, accounting_transaction_id=txn)
    db.add(payment)
    await db.flush()
    return payment


async def balance(db, tenant, account, branch=None) -> Decimal:
    return Decimal((await ReportingRepository(db).balances(tenant.id, branch_id=branch.id if branch else None)).get(account.id, {}).get("balance", 0))


def deposit(payments, amount, bank, retention=None, key=None):
    return DepositCreate(client_key=key or uuid.uuid4().hex, payment_ids=[p.id for p in payments], amount=Decimal(amount),
                         bank_account_id=bank.id, deposit_date=TODAY, bank_reference="SLIP-1", retention=retention)


def held(reviewer, reason="bank_closed", days=1):
    return RetentionInput(reason=reason, explanation="The bank closed before we arrived", expected_date=TODAY + timedelta(days=days),
                          reviewer_id=reviewer.id)


@pytest.mark.db
async def test_partial_deposit_retention_review_and_closing_follow_the_ledger(db, shop):
    tenant, kigali, _, p, a = shop
    cash_sale = await sell(db, tenant, kigali, p["cashier"], 8000, "cash")
    await sell(db, tenant, kigali, p["cashier"], 2000, "bank")
    # A. Cash in the till is in Cash on Hand (and the register), the bank receipt in the bank. Revenue once.
    assert await balance(db, tenant, a["1000"]) == 8000 and await balance(db, tenant, a["1010"]) == 2000
    revenue = await balance(db, tenant, a["4000"])
    register = await cc.collections(db, p["cashier"], {}, 0, 50)
    assert register["summary"]["outstanding"] == 8000 and [r["sale"] for r in register["items"]] == [(await db.get(Order, cash_sale.order_id)).order_number]

    # B. Depositing 5,000 leaves 3,000 held: reason, explanation, date and reviewer are required.
    with pytest.raises(ValidationError, match="3,000.00 of this cash stays undeposited"):
        await cc.create_deposit(db, p["cashier"], deposit([cash_sale], 5000, a["1010"]))
    with pytest.raises(ValidationError, match="at least 10 characters"):
        await cc.create_deposit(db, p["cashier"], deposit([cash_sale], 5000, a["1010"], RetentionInput(
            reason="bank_closed", explanation="closed", expected_date=TODAY, reviewer_id=p["manager"].id)))
    first = await cc.create_deposit(db, p["cashier"], deposit([cash_sale], 5000, a["1010"], held(p["manager"])))
    assert first["status"] == "confirmed" and first["allocations"][0]["amount"] == 5000
    assert await balance(db, tenant, a["1000"]) == 3000 and await balance(db, tenant, a["1010"]) == 7000
    case_id = first["cases"][0]["id"]
    case = await cc.case_detail(db, p["cashier"], case_id)
    assert case["retained"] == 3000 and case["outstanding"] == 3000 and case["status"] == "pending_review"
    assert case["reason_label"] == "Bank closed" and case["reviewer"] == "Kigali Manager"

    # C. Review: the cashier can't decide; a rejection or clarification needs a comment; the cashier answers.
    with pytest.raises(ForbiddenError):
        await cc.decide_case(db, p["cashier"], case_id, CaseDecision(action="approve"))
    with pytest.raises(ValidationError, match="comment"):
        await cc.decide_case(db, p["manager"], case_id, CaseDecision(action="clarify"))
    assert (await cc.decide_case(db, p["manager"], case_id, CaseDecision(action="clarify", comment="Which bank branch?")))["status"] == "clarification"
    inbox = await cc.inbox(db, p["cashier"])
    assert [c["id"] for c in inbox["mine"]] == [case_id]
    answered = await cc.respond_case(db, p["cashier"], case_id, CaseResponse(comment="BK Remera, it closes at 4pm"))
    assert answered["status"] == "pending_review"
    assert (await cc.decide_case(db, p["manager"], case_id, CaseDecision(action="reject", comment="Use the agent next door")))["status"] == "rejected"
    await cc.respond_case(db, p["cashier"], case_id, CaseResponse(comment="The agent had no float", expected_date=TODAY + timedelta(days=2)))
    approved = await cc.decide_case(db, p["manager"], case_id, CaseDecision(action="approve"))
    assert approved["status"] == "approved" and approved["display_status"] == "partially_deposited"

    # D. The remaining 3,000 closes the case; the original explanation and every step are kept.
    second = await cc.create_deposit(db, p["cashier"], deposit([cash_sale], 3000, a["1010"]))
    assert second["status"] == "confirmed"
    closed = await cc.case_detail(db, p["manager"], case_id)
    assert closed["status"] == "closed" and closed["outstanding"] == 0
    assert closed["explanation"] == "The bank closed before we arrived"
    kinds = [e["kind"] for e in closed["events"]]
    assert kinds[:2] == ["opened", "submitted"] and {"clarification", "response", "rejected", "expected_date", "approved", "deposit", "closed"} <= set(kinds)
    assert await balance(db, tenant, a["1000"]) == 0 and await balance(db, tenant, a["1010"]) == 10000

    # J. Deposits are asset transfers only: revenue is what the sales posted, and no expense appeared.
    assert await balance(db, tenant, a["4000"]) == revenue
    assert [code for code, acc in a.items() if code.startswith("5") and await balance(db, tenant, acc) != 0] == []

    # E. The cash is all banked: banking any of it again is refused.
    with pytest.raises(ValidationError, match="more than the cash still to bank"):
        await cc.create_deposit(db, p["cashier"], deposit([cash_sale], 1, a["1010"]))


@pytest.mark.db
async def test_retries_overdeposits_overdue_and_reversal(db, shop):
    tenant, kigali, _, p, a = shop
    sale = await sell(db, tenant, kigali, p["cashier"], 8000)
    body = deposit([sale], 8000, a["1010"])
    first = await cc.create_deposit(db, p["cashier"], body)
    # E. A double click or retry sends the same key: nothing new is recorded or posted.
    retry = await cc.create_deposit(db, p["cashier"], body)
    assert retry["id"] == first["id"] and await balance(db, tenant, a["1010"]) == 8000
    # F. More than the cash left is refused.
    extra = await sell(db, tenant, kigali, p["cashier"], 1000)
    with pytest.raises(ValidationError, match="more than the cash still to bank"):
        await cc.create_deposit(db, p["cashier"], deposit([extra], 1500, a["1010"]))

    # G. A case past its expected date with cash still held is overdue.
    opened = await cc.open_case(db, p["cashier"], CaseCreate(client_key=uuid.uuid4().hex, batch_key=cc.batch_key(TODAY, kigali.id, p["cashier"].id),
                                                              **held(p["manager"]).model_dump()))
    assert opened["retained"] == 1000
    row = await db.get(CashRetentionCase, opened["id"])
    row.expected_date = TODAY - timedelta(days=1)
    await db.flush()
    listed = (await cc.cases(db, p["manager"], {}, 0, 10))["items"][0]
    assert listed["overdue"] and listed["display_status"] in ("overdue", "pending_review") and listed["outstanding"] == 1000
    aging = await cc.report(db, p["manager"], "aging", {})
    assert aging["overdue"] == 1000 and aging["rows"][0]["reason"] == "Bank closed"

    # I. Reversing a mistaken deposit: only finance, with a reason; the deposit and its journal stay, balances come back.
    with pytest.raises(ForbiddenError):
        await cc.decide_deposit(db, p["cashier"], first["id"], DepositDecision(action="reverse", reason="Wrong bank"))
    reversed_ = await cc.decide_deposit(db, p["finance"], first["id"], DepositDecision(action="reverse", reason="Banked to the wrong account"))
    assert reversed_["status"] == "reversed" and reversed_["journal"] and reversed_["reversal_journal"]
    assert await balance(db, tenant, a["1010"]) == 0 and await balance(db, tenant, a["1000"]) == 9000
    assert (await cc.collections(db, p["cashier"], {}, 0, 50))["summary"]["outstanding"] == 9000
    with pytest.raises(ValidationError):
        await cc.decide_deposit(db, p["finance"], first["id"], DepositDecision(action="reverse", reason="again"))


@pytest.mark.db
async def test_deposits_waiting_for_finance_reserve_the_cash_and_post_only_when_confirmed(db, shop):
    tenant, kigali, _, p, a = shop
    db.add(CashPolicy(tenant_id=tenant.id, tracking_from=TODAY, confirm_deposits=True, approval_threshold=Decimal(0), evidence_reasons=[],
                      aging_bands=[1, 3, 7, 14]))
    await db.flush()
    sale = await sell(db, tenant, kigali, p["cashier"], 5000)
    pending = await cc.create_deposit(db, p["cashier"], deposit([sale], 5000, a["1010"]))
    assert pending["status"] == "pending" and await balance(db, tenant, a["1010"]) == 0
    with pytest.raises(ValidationError, match="more than"):
        await cc.create_deposit(db, p["cashier"], deposit([sale], 1, a["1010"]))  # reserved: can't be banked twice
    inbox = await cc.inbox(db, p["finance"])
    assert [d["id"] for d in inbox["deposits"]] == [pending["id"]]
    confirmed = await cc.decide_deposit(db, p["finance"], pending["id"], DepositDecision(action="confirm"))
    assert confirmed["status"] == "confirmed" and await balance(db, tenant, a["1010"]) == 5000 and await balance(db, tenant, a["1000"]) == 0


@pytest.mark.db
async def test_branch_and_role_limits(db, shop):
    tenant, kigali, musanze, p, a = shop
    mine = await sell(db, tenant, kigali, p["cashier"], 4000)
    await sell(db, tenant, kigali, p["manager"], 1000)
    theirs = await sell(db, tenant, musanze, p["other"], 7000)
    # H. A cashier sees only the cash they took; a branch manager their branch; finance (no branch) everything.
    assert {r["id"] for r in (await cc.collections(db, p["cashier"], {}, 0, 50))["items"]} == {mine.id}
    assert (await cc.collections(db, p["manager"], {}, 0, 50))["summary"]["collected"] == 5000
    assert (await cc.collections(db, p["finance"], {}, 0, 50))["summary"]["collected"] == 12000
    with pytest.raises((NotFoundError, ForbiddenError)):
        await cc.create_deposit(db, p["other"], deposit([mine], 4000, a["1010"]))
    with pytest.raises((NotFoundError, ForbiddenError)):
        await cc.create_deposit(db, p["cashier"], deposit([theirs], 7000, a["1010"]))
    # Cash of two branches is never one deposit, and the destination must be a bank or mobile-money account.
    with pytest.raises((ValidationError, NotFoundError, ForbiddenError)):
        await cc.create_deposit(db, p["owner"], deposit([mine, theirs], 1000, a["1010"]))
    with pytest.raises(ValidationError, match="bank or mobile-money"):
        await cc.create_deposit(db, p["owner"], deposit([mine], 4000, a["1000"]))
    # Only people allowed to review can decide, and a cashier can't configure the policy or confirm deposits.
    assert not cc.may_review(p["cashier"]) and not cc.may_configure(p["manager"]) and cc.may_configure(p["owner"])
    assert cc.may_confirm(p["finance"]) and not cc.may_confirm(p["manager"])


@pytest.mark.db
async def test_cash_count_compares_the_books_and_needs_an_independent_sign_off(db, shop):
    tenant, kigali, _, p, a = shop
    await sell(db, tenant, kigali, p["cashier"], 6000)
    preview = await cc.reconciliation_preview(db, p["manager"], kigali.id, TODAY, None)
    assert preview["system_balance"] == 6000 and preview["undeposited"] == 6000
    with pytest.raises(ValidationError, match="explain the difference"):
        await cc.create_reconciliation(db, p["manager"], ReconciliationCreate(client_key=uuid.uuid4().hex, branch_id=kigali.id, as_of=TODAY, counted=Decimal(5500)))
    rec = await cc.create_reconciliation(db, p["manager"], ReconciliationCreate(client_key=uuid.uuid4().hex, branch_id=kigali.id, as_of=TODAY,
                                                                                  counted=Decimal(5500), explanation="500 short: change float given out"))
    assert rec["variance"] == -500 and rec["status"] == "submitted"
    assert await balance(db, tenant, a["1000"]) == 6000  # a count never adjusts the books
    with pytest.raises(ForbiddenError):
        await cc.review_reconciliation(db, p["manager"], rec["id"], ReconciliationReview(action="sign_off"))
    signed = await cc.review_reconciliation(db, p["finance"], rec["id"], ReconciliationReview(action="sign_off", comment="Checked"))
    assert signed["status"] == "signed_off" and signed["reviewed_by"] == "Finance"
    variance = await cc.report(db, p["finance"], "reconciliations", {})
    assert variance["items"][0]["variance"] == -500


@pytest.mark.db
async def test_small_amounts_below_the_threshold_are_accepted_without_review_and_history_is_append_only(db, shop):
    tenant, kigali, _, p, a = shop
    db.add(CashPolicy(tenant_id=tenant.id, tracking_from=TODAY, approval_threshold=Decimal(5000), evidence_reasons=[], aging_bands=[1, 3, 7, 14]))
    await db.flush()
    sale = await sell(db, tenant, kigali, p["cashier"], 3000)
    made = await cc.create_deposit(db, p["cashier"], deposit([sale], 1000, a["1010"], RetentionInput(
        reason="operating_cash", explanation="Kept as change for tomorrow", expected_date=TODAY + timedelta(days=1))))
    case = await cc.case_detail(db, p["cashier"], made["cases"][0]["id"])
    assert case["status"] == "approved" and not case["needs_review"] and case["retained"] == 2000
    events = (await db.execute(select(CashCaseEvent).where(CashCaseEvent.case_id == case["id"]))).scalars().all()
    assert [e.kind for e in sorted(events, key=lambda e: e.created_at)][:1] == ["opened"]


def test_banking_own_till_cash_opens_only_the_undeposited_funds_endpoints():
    from app.core import access
    cashier = ["pos:create", "orders:create", "cash_deposits:create"]
    assert access.decide("accounting", "POST", "/accounting/cash-control/deposits", cashier)[0] is True
    assert access.decide("accounting", "POST", "/accounting/transactions", cashier)[0] is False
    assert access.decide("accounting", "POST", "/accounting/workspace/transfers", cashier)[0] is False
    assert access.decide_read("accounting", "/accounting/cash-control/collections", cashier)[0] is True


@pytest.mark.db
async def test_screens_read_collection_history_case_counts_activity_and_the_days_deposits(db, shop):
    tenant, kigali, _, p, a = shop
    sale = await sell(db, tenant, kigali, p["cashier"], 8000)
    made = await cc.create_deposit(db, p["cashier"], deposit([sale], 5000, a["1010"], held(p["manager"])))
    detail = await cc.collection_detail(db, p["cashier"], sale.id)
    assert detail["collected"] == 8000 and detail["banked"] == 5000 and detail["outstanding"] == 3000
    assert [d["reference"] for d in detail["deposits"]] == [made["reference"]] and detail["case"]["retained"] == 3000
    with pytest.raises(NotFoundError):
        await cc.collection_detail(db, p["other"], sale.id)  # another branch's cashier can't open it
    listed = await cc.cases(db, p["manager"], {}, 0, 10)
    assert listed["counts"]["pending_review"] == 1 and listed["counts"]["all"] == 1
    assert listed["items"][0]["next_action"] == "Review"
    assert (await cc.cases(db, p["cashier"], {}, 0, 10))["items"][0]["next_action"] == "Waiting for review"
    await cc.decide_case(db, p["manager"], listed["items"][0]["id"], CaseDecision(action="approve"))
    board = await cc.dashboard(db, p["manager"], TODAY, TODAY)
    assert board["kpis"]["collected"] == 8000 and board["kpis"]["banked"] == 5000 and board["kpis"]["undeposited"] == 3000
    assert {x["kind"] for x in board["activity"]} >= {"collection", "deposit", "decision"}
    preview = await cc.reconciliation_preview(db, p["manager"], kigali.id, TODAY, None)
    assert [d["reference"] for d in preview["deposits"]] == [made["reference"]] and preview["system_balance"] == 3000
