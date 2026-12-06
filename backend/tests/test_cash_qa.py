"""QA suite for Cash Management (tills, undeposited funds, deposits, approvals, reconciliation, reports).

Executed against the real API (HTTP through the FastAPI app), the real services and the real ledger, inside the shared test
transaction that is always rolled back (tests/conftest.py): nothing persists and no production data is touched.
Test IDs (QA-xxx) are referenced by docs/qa/cash-management/*.md."""
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text

from app.core.database import get_db
from app.core.exceptions import ValidationError
from app.core.security import create_access_token
from app.main import app
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.cash_control import (
    CashDeposit,
    CashDepositAllocation,
    CashTillSession,
)
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.models.transaction_line import TransactionLine
from app.modules.accounting.repository.reporting import ReportingRepository
from app.modules.accounting.schemas.cash_control import (
    DepositCreate,
    RetentionInput,
    TillClose,
    TillOpen,
)
from app.modules.accounting.service import cash_control as cc
from app.modules.accounting.service import cash_tills as tills
from app.modules.accounting.service import statements
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.accounting.service.transaction import (
    create_customer_payment_transaction,
    create_sale_transaction,
)
from app.modules.audit.models import AuditLog
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_payment import OrderPayment
from app.modules.sales.models.return_ import Return
from app.modules.tenants.models import Branch, Permission, Role, Tenant, User
from app.modules.tenants.service import ensure_permissions_seeded

TODAY = datetime.now(UTC).date()
BASE = "/api/v1/tenants/accounting/cash-control"


@pytest.fixture(autouse=True)
def _till_management_on(monkeypatch):
    """These tests cover Till Management, which is behind FEATURE_TILL_MANAGEMENT (off by default)."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "FEATURE_TILL_MANAGEMENT", True)


def key() -> str:
    return uuid.uuid4().hex


async def business(db, name="QA Cash", tz="UTC"):
    """A business with two branches, a chart of accounts and real roles (an HTTP request loads permissions from the role)."""
    t = Tenant(name=name, slug=f"qa-cash-{key()[:10]}", currency="RWF", timezone=tz, is_active=True, subscription_status="active")
    db.add(t)
    await db.flush()
    kigali, musanze = Branch(tenant_id=t.id, name="Kigali", is_main=True), Branch(tenant_id=t.id, name="Musanze")
    db.add_all([kigali, musanze])
    await db.flush()
    await seed_default_accounts(db, t.id)
    await ensure_permissions_seeded(db)
    catalog = {p.name: p for p in (await db.execute(select(Permission))).scalars()}

    def role(name, *grants):
        r = Role(tenant_id=t.id, name=name, permissions=[catalog[g] for g in grants])
        db.add(r)
        return r
    cashier_role = role("QA Cashier", "pos:create", "orders:create", "cash_deposits:create")
    manager_role = role("QA Manager", "cash_deposits:read", "cash_deposits:create", "cash_deposits:approve")
    finance_role = role("QA Finance", "banking:read", "banking:approve", "cash_deposits:read", "cash_deposits:create")
    await db.flush()

    def user(name, role_=None, branch=None, owner=False):
        return User(tenant_id=t.id, email=f"{key()}@qa.test", hashed_password="x", full_name=name, role="owner" if owner else "member",
                    is_superuser=owner, is_active=True, role_id=role_.id if role_ else None, branch_id=branch.id if branch else None,
                    branch_ids=[str(branch.id)] if branch else None)
    people = {"owner": user("QA Owner", owner=True), "cashier": user("QA Cashier", cashier_role, kigali), "cashier2": user("QA Cashier Musanze", cashier_role, musanze),
              "manager": user("QA Manager", manager_role, kigali), "manager2": user("QA Manager Two", manager_role, kigali), "finance": user("QA Finance", finance_role)}
    db.add_all(people.values())
    await db.flush()
    for p in people.values():  # what get_current_user keeps for the request, for the service-level calls below
        p.__dict__["_role_permission_names"] = tuple(x.name for x in ((await db.get(Role, p.role_id)).permissions if p.role_id else []))
    accounts = {a.code: a for a in (await db.execute(select(Account).where(Account.tenant_id == t.id))).scalars()}
    return t, kigali, musanze, people, accounts


async def sell(db, t, branch, cashier, cash=Decimal(0), bank=Decimal(0), at=None):
    """A completed sale paid in cash and/or by bank, posted the way checkout posts it (one sale journal, extra methods as payments)."""
    total = Decimal(cash) + Decimal(bank)
    now = at or datetime.now(UTC)
    order = Order(tenant_id=t.id, order_number=f"QA-{key()[:8]}", status="Completed", total=total, base_total=total, branch_id=branch.id, ordered_at=now,
                  payment_method="cash" if cash else "bank", amount_paid=total, created_by=cashier.id)
    db.add(order)
    await db.flush()
    first = "cash" if cash else "bank"
    txn = await create_sale_transaction(db, t.id, cashier.id, order.id, float(total), order.order_number, payment_method=first,
                                        amount_paid=float(cash or bank), posting_date=now.date(), branch_id=branch.id)
    if cash and bank:
        await create_customer_payment_transaction(db, t.id, cashier.id, order.id, Decimal(bank), order.order_number, "bank", payment_date=now.date(), branch_id=branch.id)
    pays = []
    for method, amount in (("cash", cash), ("bank", bank)):
        if amount:
            pay = OrderPayment(tenant_id=t.id, order_id=order.id, branch_id=branch.id, reference=f"P-{key()[:8]}", amount=amount, base_amount=Decimal(amount),
                               payment_method=method, status="Completed", paid_at=now, received_by=cashier.id, accounting_transaction_id=txn, created_at=now)
            db.add(pay)
            pays.append(pay)
    await db.flush()
    return order, pays


async def bal(db, t, account, branch=None) -> Decimal:
    return Decimal((await ReportingRepository(db).balances(t.id, branch_id=branch.id if branch else None)).get(account.id, {}).get("balance", 0))


def dep(payments, amount, bank, retention=None, **extra):
    return DepositCreate(client_key=key(), payment_ids=[p.id for p in payments], amount=Decimal(amount), bank_account_id=bank.id,
                         deposit_date=TODAY, bank_reference="QA-SLIP", retention=retention, **extra)


@pytest.fixture
def client(db):
    async def session():
        yield db
    app.dependency_overrides[get_db] = session

    def make(user=None):
        headers = {"Authorization": f"Bearer {create_access_token(str(user.id), {'tenant_id': str(user.tenant_id)})}"} if user else {}
        return AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t", headers=headers)
    yield make
    app.dependency_overrides.clear()


# ── API: authentication, validation, response shape ──────────────────────────

@pytest.mark.db
async def test_qa_api_001_every_cash_endpoint_needs_a_signed_in_user(db, client):
    async with client() as anon:
        for path in ("/options", "/dashboard", "/collections", "/deposits", "/cases", "/tills", "/tills/overview", "/movements", "/inbox", "/reports/aging", "/policy"):
            r = await anon.get(BASE + path)
            assert r.status_code in (401, 403), (path, r.status_code)
        assert (await anon.post(BASE + "/deposits", json={})).status_code in (401, 403)


@pytest.mark.db
async def test_qa_api_002_requests_are_validated(db, client):
    _t, _kigali, _, p, a = await business(db)
    async with client(p["cashier"]) as c:
        base = {"client_key": key(), "payment_ids": [], "bank_account_id": str(a["1010"].id), "deposit_date": TODAY.isoformat()}
        assert (await c.post(BASE + "/deposits", json={**base, "amount": "-5"})).status_code == 422
        assert (await c.post(BASE + "/deposits", json={**base, "amount": "1.234"})).status_code == 422
        assert (await c.post(BASE + "/deposits", json={**base, "amount": "10", "client_key": "x"})).status_code == 422
        # Business-rule refusals use the app's ValidationError: 422 with a message (the same status as schema errors).
        r = await c.post(BASE + "/deposits", json={**base, "amount": "10", "batch_keys": ["garbage"]})
        assert r.status_code == 422 and "Unknown collection batch" in r.json()["message"]
        r = await c.post(BASE + "/deposits", json={**base, "amount": "10"})
        assert r.status_code == 422 and "Choose the cash collections" in r.json()["message"]
        r = await c.get(BASE + "/collections", params={"start": "2026-02-01", "end": "2026-01-01"})
        assert r.status_code == 422 and "start date" in r.json()["message"]
        assert (await c.post(BASE + "/tills", json={"client_key": key(), "till_label": "T", "opening_float": "-1"})).status_code == 422
        assert (await c.post(BASE + "/tills", json={"client_key": key(), "till_label": ""})).status_code == 422
        assert (await c.get(BASE + "/reports/nonsense")).status_code == 422


@pytest.mark.db
async def test_qa_api_003_responses_have_the_documented_shape(db, client):
    t, kigali, _, p, _a = await business(db)
    await sell(db, t, kigali, p["cashier"], cash=5000)
    async with client(p["manager"]) as c:
        r = (await c.get(BASE + "/collections")).json()
        assert r["success"] is True and {"items", "total", "page", "page_size", "summary"} <= set(r["data"])
        assert {"collected", "banked", "pending", "outstanding"} <= set(r["data"]["summary"])
        row = r["data"]["items"][0]
        assert {"id", "receipt", "sale", "collected", "banked", "available", "status", "batch"} <= set(row) and row["collected"] == "5000.00"
        d = (await c.get(BASE + "/dashboard")).json()["data"]
        assert {"kpis", "by_branch", "pending", "overdue", "activity"} <= set(d) and d["kpis"]["collected"] == "5000.00"
        assert set((await c.get(BASE + "/tills/overview")).json()["data"]["kpis"]) >= {"open_tills", "cash_in_tills", "pending_closures"}


# ── API: roles, branches, tenants ────────────────────────────────────────────

@pytest.mark.db
async def test_qa_api_004_roles_and_branches_are_enforced_by_the_server(db, client):
    t, kigali, musanze, p, a = await business(db)
    _, pays = await sell(db, t, kigali, p["cashier"], cash=4000)
    await sell(db, t, musanze, p["cashier2"], cash=7000)
    async with client(p["cashier"]) as c:
        assert (await c.get(BASE + "/collections")).json()["data"]["summary"]["collected"] == "4000.00"  # only their own cash
        assert (await c.put(BASE + "/policy", json={"approval_threshold": "0", "max_retention_days": 3, "escalate_after_days": 2, "explanation_min": 10,
                                                   "aging_bands": [1, 3]})).status_code == 403
        # banking own till cash opens the cash endpoints only, never other accounting writes
        assert (await c.post("/api/v1/tenants/accounting/transactions", json={})).status_code == 403
    async with client(p["cashier2"]) as c:
        assert (await c.get(BASE + f"/collections/{pays[0].id}")).status_code == 404
        r = await c.post(BASE + "/deposits", json=dep(pays, 4000, a["1010"]).model_dump(mode="json"))
        assert r.status_code in (403, 404)
    async with client(p["manager"]) as c:
        assert (await c.get(BASE + "/collections")).json()["data"]["summary"]["collected"] == "4000.00"  # Kigali only
    async with client(p["finance"]) as c:
        assert (await c.get(BASE + "/collections")).json()["data"]["summary"]["collected"] == "11000.00"  # every branch


@pytest.mark.db
async def test_qa_api_005_another_business_sees_nothing(db, client):
    t, kigali, _, p, a = await business(db)
    _, pays = await sell(db, t, kigali, p["cashier"], cash=3000)
    made = await cc.create_deposit(db, p["finance"], dep(pays, 3000, a["1010"]))
    till = await tills.open_session(db, p["cashier"], TillOpen(client_key=key(), till_label="T1"))
    _, _, _, other, _ = await business(db, name="QA Other")
    async with client(other["owner"]) as c:
        assert (await c.get(BASE + "/collections")).json()["data"]["total"] == 0
        assert (await c.get(BASE + f"/deposits/{made['id']}")).status_code == 404
        assert (await c.get(BASE + f"/tills/{till['id']}")).status_code == 404
        assert (await c.post(BASE + f"/tills/{till['id']}/close", json={"counted": "0"})).status_code == 404


# ── API: the till workflow end to end over HTTP ──────────────────────────────

@pytest.mark.db
async def test_qa_api_006_till_open_sell_close_review_acknowledge_over_http(db, client):
    t, kigali, _, p, _a = await business(db)
    async with client(p["cashier"]) as c:
        r = await c.post(BASE + "/tills", json={"client_key": key(), "till_label": "Till A", "opening_float": "10000"})
        assert r.status_code == 201
        till = r.json()["data"]
        assert (await c.post(BASE + "/tills", json={"client_key": key(), "till_label": "Till B"})).status_code == 409  # one open till each
    await sell(db, t, kigali, p["cashier"], cash=6000)
    async with client(p["cashier"]) as c:
        r = await c.post(BASE + f"/tills/{till['id']}/close", json={"counted": "15500"})
        assert r.status_code == 422 and "short by 500.00" in r.json()["message"]
        r = await c.post(BASE + f"/tills/{till['id']}/close", json={"counted": "15500", "variance_reason": "Gave wrong change once",
                                                                   "handover": {"amount": "15500", "to_user_id": str(p["finance"].id)}})
        closed = r.json()["data"]
        assert r.status_code == 200 and closed["variance"] == "-500.00" and closed["review_status"] == "pending_review"
        assert (await c.post(BASE + f"/tills/{till['id']}/review", json={"action": "approve"})).status_code == 403
    async with client(p["manager"]) as c:
        assert (await c.post(BASE + f"/tills/{till['id']}/review", json={"action": "reject"})).status_code == 422  # comment required
        assert (await c.post(BASE + f"/tills/{till['id']}/review", json={"action": "approve", "comment": "OK"})).json()["data"]["review_status"] == "approved"
    handover = next(m for m in closed["movements"] if m["kind"] == "handover")
    async with client(p["manager"]) as c:
        assert (await c.post(BASE + f"/movements/{handover['id']}/acknowledge", json={"amount": "15500"})).status_code == 403
    async with client(p["finance"]) as c:
        r = await c.post(BASE + f"/movements/{handover['id']}/acknowledge", json={"amount": "15500"})
        assert r.status_code == 200 and r.json()["data"]["ack_status"] == "acknowledged"


@pytest.mark.db
async def test_qa_api_007_double_submits_record_once(db, client):
    t, kigali, _, p, a = await business(db)
    _, pays = await sell(db, t, kigali, p["cashier"], cash=9000)
    body = dep(pays, 9000, a["1010"]).model_dump(mode="json")
    async with client(p["cashier"]) as c:
        first, second = await c.post(BASE + "/deposits", json=body), await c.post(BASE + "/deposits", json=body)
    assert first.status_code == 201 and second.status_code == 201 and first.json()["data"]["id"] == second.json()["data"]["id"]
    ref = first.json()["data"]["reference"]
    assert (await db.execute(select(func.count()).select_from(Transaction).where(Transaction.tenant_id == t.id, Transaction.reference == ref))).scalar_one() == 1
    assert (await db.execute(select(func.count()).select_from(CashDeposit).where(CashDeposit.tenant_id == t.id))).scalar_one() == 1


# ── Accounting ───────────────────────────────────────────────────────────────

@pytest.mark.db
async def test_qa_acc_001_the_specification_example_and_the_ledger(db):
    """8,000 cash + 2,000 bank on one sale; deposit 5,000 of the cash: bank +7,000, cash 3,000, revenue 10,000 once."""
    t, kigali, _, p, a = await business(db)
    till = await tills.open_session(db, p["cashier"], TillOpen(client_key=key(), till_label="Till 1"))
    order, pays = await sell(db, t, kigali, p["cashier"], cash=8000, bank=2000)
    cash_pay = next(x for x in pays if x.payment_method == "cash")
    made = await cc.create_deposit(db, p["cashier"], dep([cash_pay], 5000, a["1010"], RetentionInput(
        reason="bank_closed", explanation="The bank closed before we arrived", expected_date=TODAY + timedelta(days=1), reviewer_id=p["manager"].id)))
    assert await bal(db, t, a["1010"]) == 7000
    assert await bal(db, t, a["1000"]) == 3000
    revenue = (await db.execute(select(func.coalesce(func.sum(TransactionLine.amount), 0)).join(Transaction).where(
        Transaction.tenant_id == t.id, Transaction.order_id == order.id, TransactionLine.account_id == a["4000"].id, TransactionLine.type == "credit"))).scalar_one()
    assert Decimal(revenue) == 10000
    assert (await db.execute(select(func.count()).select_from(Transaction).where(Transaction.order_id == order.id, Transaction.type == "sale"))).scalar_one() == 1
    # The three views of the same cash agree and nothing is counted twice.
    undeposited = (await cc.collections(db, p["manager"], {}, 0, 50))["summary"]["outstanding"]
    expected_in_till = (await tills.session_detail(db, p["cashier"], till["id"]))["live"]["expected"]
    assert undeposited == expected_in_till == await bal(db, t, a["1000"]) == 3000
    case = await cc.case_detail(db, p["manager"], made["cases"][0]["id"])
    assert case["retained"] == 3000 and case["outstanding"] == 3000
    tb = await statements.trial_balance(db, t.id, None, TODAY, None)
    assert tb.balanced and tb.total_debits == tb.total_credits


@pytest.mark.db
async def test_qa_acc_002_reversal_refund_expense_keep_the_ledger_and_till_in_step(db):
    t, kigali, _, p, a = await business(db)
    till = await tills.open_session(db, p["cashier"], TillOpen(client_key=key(), till_label="Till 1", opening_float=Decimal(0)))
    order, pays = await sell(db, t, kigali, p["cashier"], cash=10000)
    # A cash refund of 1,500 (posted by the returns service: revenue reversed, cash paid out) and a 2,000 expense paid from the till.
    ret = Return(tenant_id=t.id, return_number=f"R-{key()[:6]}", order_id=order.id, refund_amount=1500, base_refund_amount=Decimal(1500), status="Approved",
                 return_date=TODAY, refund_method="cash", processed_by=p["cashier"].id, created_at=datetime.now(UTC))
    db.add(ret)
    await db.flush()
    from app.modules.accounting.service.transaction import create_return_transaction
    await create_return_transaction(db, t.id, p["cashier"].id, ret.id, 1500, ret.return_number)  # the real return posting (revenue back, cash out)
    from tests.test_cash_tills import pay_expense
    await pay_expense(db, t, kigali, p["cashier"], 2000)
    live = (await tills.session_detail(db, p["cashier"], till["id"]))["live"]
    assert (live["cash_refunds"], live["cash_expenses"], live["expected"]) == (1500, 2000, 6500)
    assert await bal(db, t, a["1000"]) == 6500  # the till's expected cash is exactly Cash on Hand
    made = await cc.create_deposit(db, p["finance"], dep(pays, 6500, a["1010"], RetentionInput(
        reason="operating_cash", explanation="Kept for change in the till", expected_date=TODAY + timedelta(days=1), reviewer_id=p["manager"].id)))
    from app.modules.accounting.schemas.cash_control import DepositDecision
    rev = await cc.decide_deposit(db, p["finance"], made["id"], DepositDecision(action="reverse", reason="Wrong account used"))
    assert rev["status"] == "reversed" and await bal(db, t, a["1010"]) == 0 and await bal(db, t, a["1000"]) == 6500
    journal = (await db.execute(select(Transaction).where(Transaction.tenant_id == t.id, Transaction.reference == rev["reversal_journal"]))).scalar_one()
    assert journal.reversal_of_id is not None and made["reference"] in journal.description and "Wrong account used" in journal.description
    tb = await statements.trial_balance(db, t.id, None, TODAY, None)
    assert tb.balanced
    income = await statements.income_statement(db, t.id, TODAY, TODAY, None)
    assert income.net_income == 10000 - 1500 - 2000  # deposits, reversals and tills never touch income


@pytest.mark.db
async def test_qa_acc_003_general_ledger_report_balances_after_the_whole_chain(db):
    t, kigali, _, p, a = await business(db)
    till = await tills.open_session(db, p["cashier"], TillOpen(client_key=key(), till_label="Till 1", opening_float=Decimal(5000)))
    _, pays = await sell(db, t, kigali, p["cashier"], cash=12000)
    closed = await tills.close_session(db, p["cashier"], till["id"], TillClose(counted=Decimal(17000), handover={"amount": Decimal(17000), "to_user_id": p["finance"].id}))
    ho = next(m for m in closed["movements"] if m["kind"] == "handover")
    await tills.acknowledge(db, p["finance"], ho["id"], type("A", (), {"amount": Decimal(17000), "note": None})())
    await cc.create_deposit(db, p["finance"], dep(pays, 12000, a["1010"], handover_id=ho["id"]))
    from app.modules.accounting.schemas.workspace import ReportRequest
    from app.modules.accounting.service.workspace import generate
    gl = await generate(db, p["owner"], ReportRequest(kind="general-ledger", from_date=TODAY, to_date=TODAY))
    assert gl["reconciliation"]["balanced"]
    tb = await generate(db, p["owner"], ReportRequest(kind="trial-balance", as_of=TODAY))
    assert tb["reconciliation"]["balanced"]


# ── Database ─────────────────────────────────────────────────────────────────

@pytest.mark.db
async def test_qa_db_001_schema_constraints_and_precision(db):
    tables = ("cash_deposits", "cash_deposit_allocations", "cash_retention_cases", "cash_case_events", "cash_case_reviews", "cash_reconciliations",
              "cash_till_sessions", "cash_movements", "cash_policies")
    money = (await db.execute(text("""SELECT table_name, column_name, numeric_precision, numeric_scale FROM information_schema.columns
        WHERE table_name = ANY(:t) AND data_type = 'numeric'"""), {"t": list(tables)})).all()
    assert money and all((r.numeric_precision, r.numeric_scale) == (14, 2) for r in money), money
    nullable_tenant = (await db.execute(text("""SELECT table_name FROM information_schema.columns WHERE table_name = ANY(:t) AND column_name = 'tenant_id'
        AND is_nullable = 'YES'"""), {"t": list(tables)})).all()
    assert nullable_tenant == []
    fks = {(r.table_name, r.column_name) for r in (await db.execute(text("""SELECT kcu.table_name, kcu.column_name FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu ON tc.constraint_name = kcu.constraint_name WHERE tc.constraint_type = 'FOREIGN KEY'
        AND kcu.table_name = ANY(:t)"""), {"t": list(tables)})).all()}
    for needed in [("cash_deposit_allocations", "payment_id"), ("cash_deposit_allocations", "deposit_id"), ("cash_deposits", "transaction_id"),
                   ("cash_deposits", "handover_id"), ("cash_movements", "session_id"), ("cash_till_sessions", "cashier_id"), ("cash_case_reviews", "case_id")]:
        assert needed in fks, needed
    indexes = {r[0] for r in (await db.execute(text("SELECT indexname FROM pg_indexes WHERE tablename = ANY(:t)"), {"t": list(tables)})).all()}
    assert {"uq_cash_deposits_tenant_client", "uq_cash_allocation_deposit_payment", "uq_cash_tills_open_cashier", "uq_cash_movements_tenant_client"} <= indexes


@pytest.mark.db
async def test_qa_db_002_a_refused_deposit_writes_nothing(db):
    t, kigali, _, p, a = await business(db)
    _, pays = await sell(db, t, kigali, p["cashier"], cash=5000)
    counts = lambda: db.execute(select(func.count()).select_from(CashDeposit).where(CashDeposit.tenant_id == t.id))
    for bad in (dep(pays, 6000, a["1010"]),  # more than available
                dep(pays, 2000, a["1010"]),  # retention missing
                dep(pays, 2000, a["1010"], RetentionInput(reason="other", explanation="short", expected_date=TODAY, reviewer_id=p["manager"].id))):
        with pytest.raises(ValidationError):
            await cc.create_deposit(db, p["cashier"], bad)
    assert (await counts()).scalar_one() == 0
    assert (await db.execute(select(func.count()).select_from(CashDepositAllocation).where(CashDepositAllocation.tenant_id == t.id))).scalar_one() == 0
    assert await bal(db, t, a["1010"]) == 0


@pytest.mark.db
async def test_qa_db_003_every_action_leaves_an_audit_record(db):
    t, kigali, _, p, a = await business(db)
    till = await tills.open_session(db, p["cashier"], TillOpen(client_key=key(), till_label="Till 1"))
    _, pays = await sell(db, t, kigali, p["cashier"], cash=4000)
    made = await cc.create_deposit(db, p["cashier"], dep(pays, 1000, a["1010"], RetentionInput(
        reason="bank_closed", explanation="The bank closed before we arrived", expected_date=TODAY + timedelta(days=1), reviewer_id=p["manager"].id)))
    from app.modules.accounting.schemas.cash_control import CaseDecision
    await cc.decide_case(db, p["manager"], made["cases"][0]["id"], CaseDecision(action="approve"))
    await tills.close_session(db, p["cashier"], till["id"], TillClose(counted=Decimal(3000)))
    actions = set((await db.execute(select(AuditLog.action).where(AuditLog.tenant_id == t.id))).scalars())
    assert {"cash.till_open", "cash.deposit", "cash.case_approve", "cash.till_close", "transaction.post"} <= actions


# ── Fixes found by this audit ────────────────────────────────────────────────

@pytest.mark.db
async def test_qa_bug_001_till_date_filters_use_the_business_day_not_utc(db):
    """A till opened at 01:30 in Kigali (23:30 UTC the day before) belongs to the Kigali day."""
    _t, _kigali, _, p, _a = await business(db, tz="Africa/Kigali")
    s = await tills.open_session(db, p["cashier"], TillOpen(client_key=key(), till_label="Night"))
    row = await db.get(CashTillSession, s["id"])
    local_day = date(2026, 3, 10)
    row.opened_at = datetime(2026, 3, 9, 23, 30, tzinfo=UTC)
    await db.flush()
    # Production databases run in UTC; this machine's may not, which hid the defect. Force UTC for this transaction.
    await db.execute(text("SET LOCAL TIME ZONE 'UTC'"))
    naive = (await db.execute(select(func.date(CashTillSession.opened_at)).where(CashTillSession.id == row.id))).scalar_one()
    assert naive == date(2026, 3, 9)  # root cause: the old filter read the UTC date, one day early for Kigali
    found = await tills.sessions(db, p["manager"], {"start": local_day, "end": local_day}, 0, 10)
    assert [x["id"] for x in found["items"]] == [s["id"]]
    assert (await tills.sessions(db, p["manager"], {"start": date(2026, 3, 9), "end": date(2026, 3, 9)}, 0, 10))["total"] == 0


@pytest.mark.db
async def test_qa_bug_002_cash_cannot_be_deposited_before_it_was_collected(db):
    t, kigali, _, p, a = await business(db)
    _, pays = await sell(db, t, kigali, p["cashier"], cash=4000)
    with pytest.raises(ValidationError, match="before the cash was collected"):
        await cc.create_deposit(db, p["cashier"], dep(pays, 4000, a["1010"]).model_copy(update={"deposit_date": TODAY - timedelta(days=3)}))
    assert await bal(db, t, a["1010"]) == 0


# ── Reports against the source records ───────────────────────────────────────

@pytest.mark.db
async def test_qa_rep_001_report_totals_match_the_source_records(db):
    t, kigali, musanze, p, a = await business(db)
    _, k1 = await sell(db, t, kigali, p["cashier"], cash=8000)
    _, _k2 = await sell(db, t, kigali, p["manager"], cash=2000)
    _, m1 = await sell(db, t, musanze, p["cashier2"], cash=5000)
    made = await cc.create_deposit(db, p["finance"], dep(k1, 6000, a["1010"], RetentionInput(
        reason="security", explanation="Too late to carry cash safely", expected_date=TODAY + timedelta(days=2), reviewer_id=p["manager"].id)))
    await cc.create_deposit(db, p["finance"], dep(m1, 5000, a["1010"]))
    source_cash = Decimal((await db.execute(select(func.sum(OrderPayment.base_amount)).where(OrderPayment.tenant_id == t.id, OrderPayment.payment_method == "cash"))).scalar_one())
    banked = Decimal((await db.execute(select(func.sum(CashDeposit.amount)).where(CashDeposit.tenant_id == t.id, CashDeposit.status == "confirmed"))).scalar_one())
    branches = (await cc.report(db, p["owner"], "branches", {}))["rows"]
    assert sum(Decimal(r["collected"]) for r in branches) == source_cash == 15000
    assert sum(Decimal(r["banked"]) for r in branches) == banked == 11000
    assert sum(Decimal(r["outstanding"]) for r in branches) == source_cash - banked == await bal(db, t, a["1000"])
    cashiers = {r["name"]: r for r in (await cc.report(db, p["owner"], "cashiers", {}))["rows"]}
    assert cashiers["QA Cashier"]["outstanding"] == 2000 and cashiers["QA Manager"]["outstanding"] == 2000
    aging = await cc.report(db, p["owner"], "aging", {})
    assert aging["total"] == 2000 + 2000 and {r["reason"] for r in aging["rows"]} == {"Security reasons", "Not explained"}
    assert (await cc.report(db, p["owner"], "aging", {"reason": "security"}))["total"] == 2000
    assert (await cc.report(db, p["owner"], "aging", {"branch_id": musanze.id}))["total"] == 0
    deposits = await cc.report(db, p["owner"], "deposits", {})
    assert len(deposits["items"]) == 2 and Decimal(deposits["summary"]["amount"]) == 11000
    assert len((await cc.report(db, p["owner"], "deposits", {"branch_id": musanze.id}))["items"]) == 1
    assert (await cc.report(db, p["owner"], "approvals", {}))["rows"][0]["decision"] == "submitted"
    assert made["cases"][0]["reference"].startswith("RET-")


@pytest.mark.db
async def test_qa_rep_002_till_and_handover_reports_and_pagination(db):
    t, kigali, _, p, _a = await business(db)
    for label, counted in (("T1", Decimal(1000)), ("T2", Decimal(900))):
        cashier = p["cashier"] if label == "T1" else p["manager"]
        s = await tills.open_session(db, cashier, TillOpen(client_key=key(), till_label=label, opening_float=Decimal(1000)))
        await tills.close_session(db, cashier, s["id"], TillClose(counted=counted, variance_reason=None if counted == 1000 else "Missing one hundred note",
                                                                  handover={"amount": counted, "to_location": "Safe"}))
    sessions = await tills.report(db, p["owner"], "till_sessions", {})
    assert len(sessions["items"]) == 2
    assert [r["till"] for r in (await tills.report(db, p["owner"], "till_variances", {}))["items"]] == ["T2"]
    assert len((await tills.report(db, p["owner"], "till_sessions", {"cashier_id": p["cashier"].id}))["items"]) == 1
    handovers = (await tills.report(db, p["owner"], "handovers", {}))["items"]
    assert len(handovers) == 2 and {h["to"] for h in handovers} == {"Safe"} and all(h["ack_status"] == "pending" for h in handovers)
    page1 = await cc.collections(db, p["owner"], {}, 0, 1)
    assert page1["total"] == 0  # no cash sales: the till reports don't invent collections
    _, _many = await sell(db, t, kigali, p["cashier"], cash=100)
    await sell(db, t, kigali, p["cashier"], cash=200)
    assert (await cc.collections(db, p["owner"], {}, 0, 1))["total"] == 2 and len((await cc.collections(db, p["owner"], {}, 1, 1))["items"]) == 1
    assert (await cc.collections(db, p["owner"], {"start": TODAY + timedelta(days=1)}, 0, 10))["total"] == 0


@pytest.mark.db
async def test_qa_rep_003_cash_reconciliation_report_matches_the_count(db):
    t, kigali, _, p, a = await business(db)
    await sell(db, t, kigali, p["cashier"], cash=6000)
    from app.modules.accounting.schemas.cash_control import ReconciliationCreate
    rec = await cc.create_reconciliation(db, p["manager"], ReconciliationCreate(client_key=key(), branch_id=kigali.id, as_of=TODAY, counted=Decimal(5800),
                                                                                  explanation="200 short after giving change"))
    assert (rec["system_balance"], rec["variance"]) == (await bal(db, t, a["1000"], kigali), -200)
    report = await cc.report(db, p["owner"], "reconciliations", {})
    assert [r["variance"] for r in report["items"]] == [Decimal("-200.00")]
    assert await bal(db, t, a["1000"]) == 6000  # counting never changes the books


# ── Till Management switched off (the default) ───────────────────────────────

@pytest.mark.db
async def test_qa_flag_001_with_till_management_off_till_apis_are_gone_and_undeposited_funds_works(db, client, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "FEATURE_TILL_MANAGEMENT", False)
    t, kigali, _, p, a = await business(db)
    _, pays = await sell(db, t, kigali, p["cashier"], cash=8000)
    async with client(p["cashier"]) as c:
        for path in ("/tills", "/tills/overview", "/tills/options", "/movements", "/reconciliations", "/reports/till_sessions",
                     "/reports/till_variances", "/reports/handovers", "/reports/reconciliations"):
            assert (await c.get(BASE + path)).status_code == 404, path
        assert (await c.post(BASE + "/tills", json={"client_key": key(), "till_label": "T"})).status_code == 404
        bad = dep(pays, 8000, a["1010"]).model_dump(mode="json") | {"handover_id": str(uuid.uuid4())}
        assert (await c.post(BASE + "/deposits", json=bad)).status_code == 404  # a till handover can't be named
        made = await c.post(BASE + "/deposits", json=dep(pays, 8000, a["1010"]).model_dump(mode="json"))
        assert made.status_code == 201 and made.json()["data"]["status"] == "confirmed"
    async with client(p["manager"]) as c:
        inbox = (await c.get(BASE + "/inbox")).json()["data"]
        assert inbox["tills"] == [] and inbox["acknowledgements"] == [] and inbox["reconciliations"] == []
        assert (await c.get(BASE + "/reports/aging")).status_code == 200


def test_qa_flag_002_undeposited_funds_code_never_imports_till_code():
    import ast
    import inspect

    from app.modules.accounting.service import cash_control as core
    tree = ast.parse(inspect.getsource(core))
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any("cash_tills" in (m or "") for m in imported)
