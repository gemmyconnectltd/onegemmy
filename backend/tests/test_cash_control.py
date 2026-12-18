"""Undeposited funds: every franc of till cash is traceable from the sale to its deposit, or explained while it is held.

Covers acceptance scenarios A-L on real ledger postings."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.cash_control import CashCaseReview, CashRetentionCase
from app.modules.accounting.models.transaction import Transaction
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
from app.modules.accounting.service.transaction import (
    create_customer_payment_transaction,
    create_sale_transaction,
)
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
        "finance": person(tenant, "Finance", ["banking:approve", "banking:read", "cash_deposits:read", "cash_deposits:create"]),
    }
    people["manager"].role_id = reviewers.id
    people["manager2"] = person(tenant, "Second Manager", ["cash_deposits:read", "cash_deposits:approve"], kigali)
    people["manager2"].role_id = reviewers.id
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
    now = datetime.now(UTC)  # recorded now: every test shares one transaction, so the database clock would not move
    payment = OrderPayment(tenant_id=tenant.id, order_id=order.id, branch_id=branch.id, reference=f"PAY-{uuid.uuid4().hex[:8]}",
                           amount=amount, base_amount=Decimal(amount), payment_method=method, status="Completed", paid_at=now,
                           received_by=cashier.id, accounting_transaction_id=txn, created_at=now)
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
                          reviewer_id=reviewer.id if reviewer else None)


async def set_policy(db, tenant, **values):
    pol = await cc.policy(db, tenant.id)
    for k, v in values.items():
        setattr(pol, k, v)
    await db.flush()


@pytest.mark.db
async def test_a_split_sale_puts_only_the_cash_in_the_till_and_revenue_once(db, shop):
    tenant, kigali, _, p, a = shop
    order = Order(tenant_id=tenant.id, order_number="S-SPLIT", status="Completed", total=10000, base_total=10000, branch_id=kigali.id,
                  ordered_at=NOW, payment_method="cash", amount_paid=10000, created_by=p["cashier"].id)
    db.add(order)
    await db.flush()
    txn = await create_sale_transaction(db, tenant.id, p["cashier"].id, order.id, 10000.0, "S-SPLIT", payment_method="cash", amount_paid=8000.0,
                                        posting_date=TODAY, branch_id=kigali.id)
    await create_customer_payment_transaction(db, tenant.id, p["cashier"].id, order.id, Decimal(2000), "S-SPLIT", "bank", payment_date=TODAY, branch_id=kigali.id)
    now = datetime.now(UTC)
    db.add_all([OrderPayment(tenant_id=tenant.id, order_id=order.id, branch_id=kigali.id, reference="P-CASH", amount=8000, base_amount=Decimal(8000),
                             payment_method="cash", status="Completed", paid_at=now, received_by=p["cashier"].id, accounting_transaction_id=txn, created_at=now),
                OrderPayment(tenant_id=tenant.id, order_id=order.id, branch_id=kigali.id, reference="P-BANK", amount=2000, base_amount=Decimal(2000),
                             payment_method="bank", status="Completed", paid_at=now, received_by=p["cashier"].id, created_at=now)])
    await db.flush()
    assert await balance(db, tenant, a["1000"]) == 8000 and await balance(db, tenant, a["1010"]) == 2000
    assert await balance(db, tenant, a["4000"]) == -10000 or await balance(db, tenant, a["4000"]) == 10000
    assert (await cc.collections(db, p["cashier"], {}, 0, 50))["summary"]["outstanding"] == 8000  # the bank part is never undeposited


@pytest.mark.db
async def test_b_c_d_partial_deposit_independent_review_and_closing(db, shop):
    tenant, kigali, _, p, a = shop
    sale = await sell(db, tenant, kigali, p["cashier"], 8000)
    # B. 3,000 stays held: reason, explanation and a date not in the past are required.
    with pytest.raises(ValidationError, match="3,000.00 of this cash stays undeposited"):
        await cc.create_deposit(db, p["cashier"], deposit([sale], 5000, a["1010"]))
    with pytest.raises(ValidationError, match="earlier than today"):
        await cc.create_deposit(db, p["cashier"], deposit([sale], 5000, a["1010"], RetentionInput(
            reason="bank_closed", explanation="The bank closed early", expected_date=TODAY - timedelta(days=1), reviewer_id=p["manager"].id)))
    with pytest.raises(ValidationError, match="can't review cash you collected"):
        await cc.create_deposit(db, p["cashier"], deposit([sale], 5000, a["1010"], held(p["cashier"])))
    first = await cc.create_deposit(db, p["cashier"], deposit([sale], 5000, a["1010"], held(p["manager"])))
    assert await balance(db, tenant, a["1000"]) == 3000 and await balance(db, tenant, a["1010"]) == 5000
    case_id = first["cases"][0]["id"]
    case = await cc.case_detail(db, p["manager"], case_id)
    assert (case["review_status"], case["deposit_progress"], case["outstanding"]) == ("pending_review", "held", 3000)

    # C. Independent approval: the preparer can't decide, owner or not (403); another manager can.
    with pytest.raises(ForbiddenError, match="can't approve cash you collected or explained"):
        await cc.decide_case(db, p["manager"], (await _case_prepared_by(db, tenant, kigali, p, a, p["manager"]))["id"], CaseDecision(action="approve"))
    owner_case = await _case_prepared_by(db, tenant, kigali, p, a, p["owner"], cashier=p["owner"])
    with pytest.raises(ForbiddenError, match="can't approve cash you collected or explained"):
        await cc.decide_case(db, p["owner"], owner_case["id"], CaseDecision(action="approve"))
    assert (await cc.case_detail(db, p["owner"], owner_case["id"]))["review_blocked"]
    with pytest.raises(ValidationError, match="comment"):
        await cc.decide_case(db, p["manager"], case_id, CaseDecision(action="clarify"))
    assert (await cc.decide_case(db, p["manager"], case_id, CaseDecision(action="clarify", comment="Which branch?")))["review_status"] == "clarification"
    assert (await cc.respond_case(db, p["cashier"], case_id, CaseResponse(comment="BK Remera closes at 4pm")))["review_status"] == "pending_review"
    approved = await cc.decide_case(db, p["manager"], case_id, CaseDecision(action="approve", comment="Fine"))
    # Approved with nothing of the retained 3,000 deposited yet: held, not "partially deposited".
    assert (approved["review_status"], approved["deposit_progress"]) == ("approved", "held")
    reviews = (await db.execute(select(CashCaseReview).where(CashCaseReview.case_id == case_id))).scalars().all()
    assert [r.decision for r in sorted(reviews, key=lambda r: r.reviewed_at)] == ["clarification", "approved"]
    assert approved["reviews"][-1]["comments"] == "Fine"

    part = await cc.create_deposit(db, p["cashier"], deposit([sale], 1000, a["1010"]))
    assert part["status"] == "confirmed"
    assert (await cc.case_detail(db, p["manager"], case_id))["deposit_progress"] == "partial"
    # D. The rest closes the case; the original explanation and every step are kept.
    await cc.create_deposit(db, p["cashier"], deposit([sale], 2000, a["1010"]))
    closed = await cc.case_detail(db, p["manager"], case_id)
    assert (closed["status"], closed["deposit_progress"], closed["outstanding"]) == ("closed", "deposited", 0)
    assert closed["explanation"] == "The bank closed before we arrived"
    assert {"opened", "submitted", "clarification", "response", "approved", "deposit", "closed"} <= {e["kind"] for e in closed["events"]}
    # J. Deposits move asset balances only: revenue is exactly the three sales (8,000 + 2,000 + 2,000).
    assert abs(await balance(db, tenant, a["4000"])) == 12000
    assert [c for c, acc in a.items() if c.startswith("5") and await balance(db, tenant, acc) != 0] == []


async def _case_prepared_by(db, tenant, branch, p, a, preparer, cashier=None):
    """A case for cash `cashier` (default: the preparer) collected, explained by `preparer`."""
    cashier = cashier or preparer
    await sell(db, tenant, branch, cashier, 2000)
    reviewer = p["manager2"] if preparer is not p["manager2"] else p["manager"]
    return await cc.open_case(db, preparer, CaseCreate(client_key=uuid.uuid4().hex, batch_key=cc.batch_key(TODAY, branch.id, cashier.id),
                                                         **held(reviewer).model_dump()))


@pytest.mark.db
async def test_c_with_no_independent_manager_the_case_waits_escalated(db, shop):
    tenant, _, musanze, p, a = shop
    sale = await sell(db, tenant, musanze, p["other"], 4000)  # Musanze has no manager of its own; owners still count
    await set_policy(db, tenant)
    made = await cc.create_deposit(db, p["owner"], deposit([sale], 1000, a["1010"], held(p["owner"])))  # the owner explains it
    case = await cc.case_detail(db, p["owner"], made["cases"][0]["id"])
    assert case["review_status"] == "pending_review" and case["review_blocked"] and not case["can"]["review"]


@pytest.mark.db
async def test_e_f_g_i_retries_overdeposits_overdue_and_traceable_reversal(db, shop):
    tenant, kigali, _, p, a = shop
    sale = await sell(db, tenant, kigali, p["cashier"], 8000)
    body = deposit([sale], 8000, a["1010"])
    first = await cc.create_deposit(db, p["cashier"], body)
    assert (await cc.create_deposit(db, p["cashier"], body))["id"] == first["id"] and await balance(db, tenant, a["1010"]) == 8000  # E
    extra = await sell(db, tenant, kigali, p["cashier"], 1000)
    with pytest.raises(ValidationError, match=r"\(1,000.00\)"):  # F: the available amount is named
        await cc.create_deposit(db, p["cashier"], deposit([extra], 1500, a["1010"]))
    # G. Past the expected date with a balance: overdue, in the aging report, escalated after the configured days.
    opened = await cc.open_case(db, p["cashier"], CaseCreate(client_key=uuid.uuid4().hex, batch_key=cc.batch_key(TODAY, kigali.id, p["cashier"].id),
                                                              **held(p["manager"]).model_dump()))
    row = await db.get(CashRetentionCase, opened["id"])
    row.expected_date = TODAY - timedelta(days=3)
    await set_policy(db, tenant, escalate_after_days=2)
    listed = (await cc.cases(db, p["manager"], {"status": "overdue"}, 0, 10))["items"]
    assert [c["id"] for c in listed] == [opened["id"]] and listed[0]["overdue"] and listed[0]["escalated"]
    aging = await cc.report(db, p["manager"], "aging", {})
    assert aging["overdue"] == 1000 and aging["rows"][0]["reason"] == "Bank closed"
    # I. Reversal: finance only, with a reason; the journal names the deposit, bank reference and reason and links the original.
    with pytest.raises(ForbiddenError):
        await cc.decide_deposit(db, p["cashier"], first["id"], DepositDecision(action="reverse", reason="Wrong bank"))
    reversed_ = await cc.decide_deposit(db, p["finance"], first["id"], DepositDecision(action="reverse", reason="Banked to the wrong account"))
    rev = (await db.execute(select(Transaction).where(Transaction.reference == reversed_["reversal_journal"], Transaction.tenant_id == tenant.id))).scalar_one()
    original = (await db.execute(select(Transaction).where(Transaction.reference == reversed_["journal"], Transaction.tenant_id == tenant.id))).scalar_one()
    assert rev.description == f"Reversal of {first['reference']} (bank ref SLIP-1) — reason: Banked to the wrong account"
    assert rev.reversal_of_id == original.id
    assert await balance(db, tenant, a["1010"]) == 0 and await balance(db, tenant, a["1000"]) == 9000
    board = await cc.dashboard(db, p["finance"], TODAY, TODAY)
    assert any(x["kind"] == "reversal" and first["reference"] in x["title"] for x in board["activity"])


@pytest.mark.db
async def test_i_a_reversal_reopens_the_closed_case(db, shop):
    tenant, kigali, _, p, a = shop
    sale = await sell(db, tenant, kigali, p["cashier"], 3000)
    made = await cc.create_deposit(db, p["cashier"], deposit([sale], 1000, a["1010"], held(p["manager"])))
    case_id = made["cases"][0]["id"]
    await cc.decide_case(db, p["manager"], case_id, CaseDecision(action="approve"))
    second = await cc.create_deposit(db, p["cashier"], deposit([sale], 2000, a["1010"]))
    assert (await cc.case_detail(db, p["manager"], case_id))["status"] == "closed"
    await cc.decide_deposit(db, p["finance"], second["id"], DepositDecision(action="reverse", reason="Slip was for another branch"))
    reopened = await cc.case_detail(db, p["manager"], case_id)
    assert (reopened["status"], reopened["review_status"], reopened["outstanding"]) == ("open", "pending_review", 2000)
    assert reopened["events"][-1]["kind"] == "reopened"


@pytest.mark.db
async def test_k_new_cash_after_a_case_needs_its_own_explanation(db, shop):
    tenant, kigali, _, p, a = shop
    first_sale = await sell(db, tenant, kigali, p["cashier"], 3000)
    made = await cc.create_deposit(db, p["cashier"], deposit([first_sale], 1000, a["1010"], held(p["manager"])))
    old_id = made["cases"][0]["id"]
    await cc.decide_case(db, p["manager"], old_id, CaseDecision(action="approve"))
    await cc.create_deposit(db, p["cashier"], deposit([first_sale], 2000, a["1010"]))
    closed = await cc.case_detail(db, p["manager"], old_id)
    assert closed["status"] == "closed" and len(closed["collections"]) == 1
    # A second cash sale the same day: the batch counts both sales, and the new cash is not "already explained".
    second_sale = await sell(db, tenant, kigali, p["cashier"], 5000)
    batch = (await cc.batches(db, p["manager"], {"open": True}))[0]
    assert batch["collections"] == 2 and batch["unexplained"] == 5000
    with pytest.raises(ValidationError, match="not explained yet"):
        await cc.create_deposit(db, p["cashier"], deposit([second_sale], 2000, a["1010"]))
    made = await cc.create_deposit(db, p["cashier"], deposit([second_sale], 2000, a["1010"], held(p["manager"])))
    new_case = [c for c in made["cases"] if c["id"] != old_id]
    assert len(new_case) == 1
    fresh = await cc.case_detail(db, p["manager"], new_case[0]["id"])
    assert (fresh["retained"], fresh["review_status"], len(fresh["collections"])) == (3000, "pending_review", 1)
    after = await cc.case_detail(db, p["manager"], old_id)
    assert (after["status"], len(after["collections"]), after["retained"]) == ("closed", 1, 2000)  # the closed case is unchanged


@pytest.mark.db
async def test_l_pending_counts_follow_every_change(db, shop):
    tenant, kigali, _, p, a = shop
    sale = await sell(db, tenant, kigali, p["cashier"], 3000)
    made = await cc.create_deposit(db, p["cashier"], deposit([sale], 1000, a["1010"], held(p["manager"])))
    assert (await cc.inbox(db, p["manager"]))["pending"]["count"] == 1
    assert (await cc.dashboard(db, p["manager"], TODAY, TODAY))["kpis"]["pending_count"] == 1
    await cc.decide_case(db, p["manager"], made["cases"][0]["id"], CaseDecision(action="approve"))
    assert (await cc.inbox(db, p["manager"]))["pending"]["count"] == 0
    assert (await cc.dashboard(db, p["manager"], TODAY, TODAY))["kpis"]["pending_count"] == 0


@pytest.mark.db
async def test_approving_large_amounts_needs_a_comment(db, shop):
    tenant, kigali, _, p, a = shop
    await set_policy(db, tenant, approve_comment_above=Decimal(2000))
    sale = await sell(db, tenant, kigali, p["cashier"], 5000)
    made = await cc.create_deposit(db, p["cashier"], deposit([sale], 2000, a["1010"], held(p["manager"])))
    with pytest.raises(ValidationError, match="needs one"):
        await cc.decide_case(db, p["manager"], made["cases"][0]["id"], CaseDecision(action="approve"))
    ok = await cc.decide_case(db, p["manager"], made["cases"][0]["id"], CaseDecision(action="approve", comment="Checked the safe"))
    assert ok["review_status"] == "approved"


@pytest.mark.db
async def test_the_manager_picker_lists_each_independent_manager_once(db, shop):
    _, kigali, musanze, p, _ = shop
    people = await cc.reviewers(db, p["cashier"], kigali.id, p["cashier"].id)
    names = [x["name"] for x in people]
    assert len(names) == len({x["id"] for x in people}) and "Kigali Manager" in names and "Aline Cashier" not in names
    assert "Kigali Manager" not in [x["name"] for x in await cc.reviewers(db, p["manager"], kigali.id, p["cashier"].id)]  # not themselves
    assert "Kigali Manager" not in [x["name"] for x in await cc.reviewers(db, p["other"], musanze.id, p["other"].id)]  # other branch


@pytest.mark.db
async def test_pending_deposits_reserve_cash_and_post_only_when_confirmed(db, shop):
    tenant, kigali, _, p, a = shop
    await set_policy(db, tenant, confirm_deposits=True)
    sale = await sell(db, tenant, kigali, p["cashier"], 5000)
    pending = await cc.create_deposit(db, p["cashier"], deposit([sale], 5000, a["1010"]))
    assert pending["status"] == "pending" and await balance(db, tenant, a["1010"]) == 0
    with pytest.raises(ValidationError, match="more than"):
        await cc.create_deposit(db, p["cashier"], deposit([sale], 1, a["1010"]))
    confirmed = await cc.decide_deposit(db, p["finance"], pending["id"], DepositDecision(action="confirm"))
    assert confirmed["status"] == "confirmed" and await balance(db, tenant, a["1010"]) == 5000


@pytest.mark.db
async def test_h_branch_and_role_limits(db, shop):
    tenant, kigali, musanze, p, a = shop
    mine = await sell(db, tenant, kigali, p["cashier"], 4000)
    await sell(db, tenant, kigali, p["manager"], 1000)
    theirs = await sell(db, tenant, musanze, p["other"], 7000)
    assert {r["id"] for r in (await cc.collections(db, p["cashier"], {}, 0, 50))["items"]} == {mine.id}
    assert (await cc.collections(db, p["manager"], {}, 0, 50))["summary"]["collected"] == 5000
    assert (await cc.collections(db, p["finance"], {}, 0, 50))["summary"]["collected"] == 12000
    with pytest.raises((NotFoundError, ForbiddenError)):
        await cc.create_deposit(db, p["other"], deposit([mine], 4000, a["1010"]))
    with pytest.raises((NotFoundError, ForbiddenError)):
        await cc.create_deposit(db, p["cashier"], deposit([theirs], 7000, a["1010"]))
    with pytest.raises((ValidationError, NotFoundError, ForbiddenError)):
        await cc.create_deposit(db, p["owner"], deposit([mine, theirs], 1000, a["1010"]))
    with pytest.raises(ValidationError, match="bank or mobile-money"):
        await cc.create_deposit(db, p["owner"], deposit([mine], 4000, a["1000"]))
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
    assert rec["variance"] == -500 and await balance(db, tenant, a["1000"]) == 6000
    with pytest.raises(ForbiddenError):
        await cc.review_reconciliation(db, p["manager"], rec["id"], ReconciliationReview(action="sign_off"))
    signed = await cc.review_reconciliation(db, p["finance"], rec["id"], ReconciliationReview(action="sign_off", comment="Checked"))
    assert signed["status"] == "signed_off"


@pytest.mark.db
async def test_small_amounts_below_the_threshold_are_accepted_without_review(db, shop):
    tenant, kigali, _, p, a = shop
    await set_policy(db, tenant, approval_threshold=Decimal(5000))
    sale = await sell(db, tenant, kigali, p["cashier"], 3000)
    made = await cc.create_deposit(db, p["cashier"], deposit([sale], 1000, a["1010"], RetentionInput(
        reason="operating_cash", explanation="Kept as change for tomorrow", expected_date=TODAY + timedelta(days=1))))
    case = await cc.case_detail(db, p["cashier"], made["cases"][0]["id"])
    assert (case["review_status"], case["needs_review"], case["retained"]) == ("approved", False, 2000)


@pytest.mark.db
async def test_screens_read_collection_history_and_the_days_deposits(db, shop):
    tenant, kigali, _, p, a = shop
    sale = await sell(db, tenant, kigali, p["cashier"], 8000)
    made = await cc.create_deposit(db, p["cashier"], deposit([sale], 5000, a["1010"], held(p["manager"])))
    detail = await cc.collection_detail(db, p["cashier"], sale.id)
    assert (detail["collected"], detail["banked"], detail["outstanding"]) == (8000, 5000, 3000) and detail["case"]["retained"] == 3000
    with pytest.raises(NotFoundError):
        await cc.collection_detail(db, p["other"], sale.id)
    listed = await cc.cases(db, p["manager"], {}, 0, 10)
    assert listed["counts"]["review:pending_review"] == 1 and listed["items"][0]["next_action"] == "Review"
    assert (await cc.cases(db, p["cashier"], {}, 0, 10))["items"][0]["next_action"] == "Waiting for review"
    preview = await cc.reconciliation_preview(db, p["manager"], kigali.id, TODAY, None)
    assert [d["reference"] for d in preview["deposits"]] == [made["reference"]]


def test_banking_own_till_cash_opens_only_the_undeposited_funds_endpoints():
    from app.core import access
    cashier = ["pos:create", "orders:create", "cash_deposits:create"]
    assert access.decide("accounting", "POST", "/accounting/cash-control/deposits", cashier)[0] is True
    assert access.decide("accounting", "POST", "/accounting/transactions", cashier)[0] is False
    assert access.decide_read("accounting", "/accounting/cash-control/collections", cashier)[0] is True



@pytest.mark.db
async def test_daily_report_shows_undeposited_funds_per_branch_matching_cash_management(db, shop):
    from app.modules.reporting.service.daily import daily_report
    tenant, kigali, musanze, p, a = shop
    sale = await sell(db, tenant, kigali, p["cashier"], 8000)
    await sell(db, tenant, musanze, p["other"], 2000)
    await cc.create_deposit(db, p["cashier"], deposit([sale], 5000, a["1010"], held(p["manager"])))
    report = await daily_report(db, p["owner"], TODAY, TODAY, None)
    held_by_branch = {row["branch_id"]: row["undeposited"] for row in report["items"]}
    assert held_by_branch[kigali.id] == 3000 and held_by_branch[musanze.id] == 2000
    assert report["totals"]["undeposited"] == 5000 == await cc._outstanding(db, p["owner"], None)
    assert report["metrics"].index("undeposited") == report["metrics"].index("deposits") + 1
    # Yesterday nothing had been collected yet.
    assert (await daily_report(db, p["owner"], TODAY - timedelta(days=1), TODAY - timedelta(days=1), None))["totals"]["undeposited"] == 0
