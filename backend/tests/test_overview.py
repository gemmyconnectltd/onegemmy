"""Overview (/dashboard): the money position keeps cash in hand, MoMo and bank apart, follows the branch, shows overdue and
due-soon debts; the attention list shows only what applies and what the person may act on; the headline equals Business Reports."""
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.core.exceptions import ForbiddenError
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.debt import ManualDebt
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.models.transaction_line import TransactionLine
from app.modules.accounting.service import cash_kinds
from app.modules.reporting.service.overview import grain_for, money_position, overview
from app.modules.reporting.service.performance import performance
from app.modules.sales.models.customer import Customer
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_payment import OrderPayment
from app.modules.tenants.models import Tenant
from app.modules.tenants.models.branch import Branch

pytestmark = pytest.mark.db
OWNER = ("orders:read", "items:read", "contacts:read", "expenses:read", "banking:read", "accounts_receivable:read",
         "accounts_payable:read", "journal_entries:read", "reports:read")
TODAY = datetime.now(UTC).date()


def person(tenant, permissions=OWNER, branches=None, superuser=False):
    return SimpleNamespace(id=uuid.uuid4(), tenant_id=tenant.id, is_superuser=superuser, branch_ids=branches, branch_id=None,
                           permissions_names=list(permissions), disabled_modules=[])


async def business(db):
    tenant = Tenant(name="Depot", slug=uuid.uuid4().hex, timezone="UTC", currency="RWF")
    db.add(tenant)
    await db.flush()
    main, east = Branch(tenant_id=tenant.id, name="Main"), Branch(tenant_id=tenant.id, name="East")
    accounts = {
        "till": Account(tenant_id=tenant.id, code="1000", name="Cash", type="Assets", normal_balance="debit"),
        "safe": Account(tenant_id=tenant.id, code="1001", name="Safe", type="Assets", normal_balance="debit"),
        "bk": Account(tenant_id=tenant.id, code="1010", name="BK", type="Assets", normal_balance="debit"),
        "mtn": Account(tenant_id=tenant.id, code="1020", name="MTN MoMo", type="Assets", normal_balance="debit"),
        # Coded like a bank account but named a wallet: the name decides; an explicit kind always wins.
        "airtel": Account(tenant_id=tenant.id, code="1011", name="Airtel Money", type="Assets", normal_balance="debit"),
        "equity_kind": Account(tenant_id=tenant.id, code="1030", name="Equity", type="Assets", normal_balance="debit", cash_kind="bank"),
        "capital": Account(tenant_id=tenant.id, code="3000", name="Owner Equity", type="Equity", normal_balance="credit"),
    }
    db.add_all([main, east, *accounts.values()])
    await db.flush()
    return tenant, main, east, accounts


async def post(db, tenant, branch, account, amount, capital, kind="journal", day=None, credit_from=None):
    tx = Transaction(tenant_id=tenant.id, reference=uuid.uuid4().hex[:12], type=kind, status="Posted", transaction_date=day or TODAY, branch_id=branch.id)
    db.add(tx)
    await db.flush()
    db.add_all([TransactionLine(transaction_id=tx.id, account_id=account.id, type="debit", amount=amount),
                TransactionLine(transaction_id=tx.id, account_id=(credit_from or capital).id, type="credit", amount=amount)])
    await db.flush()


def test_every_cash_account_is_exactly_one_kind():
    assert cash_kinds.kind("Assets", "1000", "Cash", None) == "cash_in_hand"
    assert cash_kinds.kind("Assets", "1010", "BK", None) == "bank"
    assert cash_kinds.kind("Assets", "1020", "Mobile Money", None) == "mobile_money"
    assert cash_kinds.kind("Assets", "1011", "Airtel Money", None) == "mobile_money"
    assert cash_kinds.kind("Assets", "1003", "MTN wallet", None) == "mobile_money"
    assert cash_kinds.kind("Assets", "1030", "Equity", "bank") == "bank"
    assert cash_kinds.kind("Assets", "1200", "Inventory", None) is None and cash_kinds.kind("Revenue", "1000", "x", None) is None


async def test_money_position_keeps_cash_momo_and_bank_apart_and_adds_up(db):
    tenant, main, _east, a = await business(db)
    for key, amount in (("till", 300), ("safe", 200), ("bk", 5000), ("mtn", 700), ("airtel", 100), ("equity_kind", 2500)):
        await post(db, tenant, main, a[key], amount, a["capital"])
    m = await money_position(db, person(tenant), None)
    cash = m["cash"]
    assert cash["cash_in_hand"]["total"] == 500 and {x["name"] for x in cash["cash_in_hand"]["accounts"]} == {"Cash", "Safe"}
    assert cash["mobile_money"]["total"] == 800 and {x["name"] for x in cash["mobile_money"]["accounts"]} == {"MTN MoMo", "Airtel Money"}
    assert cash["bank"]["total"] == 7500 and cash["bank"]["accounts"][0] == {"id": str(a["bk"].id), "code": "1010", "name": "BK", "balance": 5000}
    assert cash["total"] == cash["cash_in_hand"]["total"] + cash["mobile_money"]["total"] + cash["bank"]["total"] == 8800
    assert m["branches"] == 2


async def test_money_position_follows_the_branch_and_branch_staff_stay_in_theirs(db):
    tenant, main, east, a = await business(db)
    await post(db, tenant, main, a["till"], 300, a["capital"])
    await post(db, tenant, east, a["till"], 40, a["capital"])
    assert (await money_position(db, person(tenant), east.id))["cash"]["cash_in_hand"]["total"] == 40
    assert (await money_position(db, person(tenant), None))["cash"]["cash_in_hand"]["total"] == 340
    with pytest.raises(ForbiddenError):
        await money_position(db, person(tenant, branches=[str(east.id)]), main.id)


async def test_overdue_and_due_within_seven_days(db):
    tenant, main, _east, _a = await business(db)
    alice, bob = Customer(tenant_id=tenant.id, name="Alice"), Customer(tenant_id=tenant.id, name="Bob")
    db.add_all([alice, bob])
    await db.flush()
    for customer, total, due in ((alice, 1000, TODAY - timedelta(days=46)), (alice, 500, TODAY - timedelta(days=3)), (bob, 200, TODAY + timedelta(days=5))):
        db.add(Order(tenant_id=tenant.id, order_number=uuid.uuid4().hex[:8], status="Completed", subtotal=total, total=total, amount_paid=0,
                     customer_id=customer.id, branch_id=main.id, due_date=due, ordered_at=datetime.now(UTC) - timedelta(days=50)))
    for amount, due in ((120, TODAY + timedelta(days=2)), (80, TODAY + timedelta(days=7)), (999, TODAY + timedelta(days=20)), (50, TODAY - timedelta(days=1))):
        db.add(ManualDebt(tenant_id=tenant.id, kind="payable", reference=uuid.uuid4().hex[:8], branch_id=main.id, amount=amount, amount_paid=0,
                          issue_date=TODAY - timedelta(days=30), due_date=due))
    await db.flush()
    m = await money_position(db, person(tenant), None)
    assert m["receivables"] == {"total": 1700, "overdue": 1500, "overdue_parties": 1, "oldest_overdue_days": 46}
    assert m["payables"]["total"] == 1249 and m["payables"]["overdue"] == 50
    assert m["payables"]["due_7_days"] == 200 and m["payables"]["due_7_days_count"] == 2
    narrow = await money_position(db, person(tenant, permissions=("orders:read",)), None)
    assert narrow["receivables"] is None and narrow["payables"] is None and narrow["cash"] is None and narrow["stock"] is None


async def test_attention_shows_only_what_applies_and_what_the_person_may_act_on(db):
    tenant, main, _east, a = await business(db)
    start, end = TODAY.replace(day=1), TODAY
    quiet = await overview(db, person(tenant), start, end, None)
    assert [i["kind"] for i in quiet["attention"]] == ["no_target"]  # nothing overdue, no stock, no unbanked cash

    alice = Customer(tenant_id=tenant.id, name="Alice")
    db.add(alice)
    await db.flush()
    order = Order(tenant_id=tenant.id, order_number="INV-1", status="Completed", subtotal=900, total=900, amount_paid=900, payment_method="cash",
                  customer_id=alice.id, branch_id=main.id, due_date=TODAY - timedelta(days=10), ordered_at=datetime.now(UTC))
    late = Order(tenant_id=tenant.id, order_number="INV-2", status="Completed", subtotal=5000, total=5000, amount_paid=0,
                 customer_id=alice.id, branch_id=main.id, due_date=TODAY - timedelta(days=10), ordered_at=datetime.now(UTC) - timedelta(days=40))
    db.add_all([order, late])
    await db.flush()
    db.add(OrderPayment(tenant_id=tenant.id, reference=uuid.uuid4().hex[:10], order_id=order.id, amount=900, payment_method="cash", status="Completed", branch_id=main.id, paid_at=datetime.now(UTC)))
    await db.flush()

    owner = await overview(db, person(tenant), start, end, None)
    kinds = [i["kind"] for i in owner["attention"]]
    assert kinds[:2] == ["overdue", "unbanked"]  # most money at stake first: 5,000 overdue, then 900 not banked
    assert owner["attention"][0]["amount"] == 5000 and owner["attention"][1]["amount"] == 900
    seller = await overview(db, person(tenant, permissions=("orders:read",)), start, end, None)
    assert {i["kind"] for i in seller["attention"]} == {"no_target"}  # no debts or banking access: those items are not shown

    # A deposit after the cash was taken clears it.
    await post(db, tenant, main, a["bk"], 900, a["capital"], kind="cash_transfer", day=TODAY, credit_from=a["till"])
    banked = await overview(db, person(tenant), start, end, None)
    assert "unbanked" not in [i["kind"] for i in banked["attention"]]


async def test_headline_equals_business_reports_and_payments_keep_momo_and_bank_apart(db):
    tenant, main, east, _a = await business(db)
    start, end = TODAY.replace(day=1), TODAY
    for method, total, paid in (("cash", 1000, 1000), ("mobile money", 600, 600), ("bank transfer", 300, 300), ("credit", 400, 0)):
        o = Order(tenant_id=tenant.id, order_number=uuid.uuid4().hex[:8], status="Completed", subtotal=total, total=total, amount_paid=paid,
                  payment_method=method, branch_id=main.id, ordered_at=datetime.now(UTC))
        db.add(o)
        await db.flush()
        if paid:
            db.add(OrderPayment(tenant_id=tenant.id, reference=uuid.uuid4().hex[:10], order_id=o.id, amount=paid, payment_method=method, status="Completed", branch_id=main.id, paid_at=datetime.now(UTC)))
    await db.flush()
    o = await overview(db, person(tenant), start, end, None)
    report = await performance(db, person(tenant), start, end, None, compare="previous")
    assert o["headline"]["current"] == report["current"] and o["headline"]["current"]["sales"] == 2300
    assert {m["method"]: m["amount"] for m in o["payments"]["methods"]} == {"cash": 1000, "momo": 600, "bank": 300, "credit": 400}
    assert sum(p["sales"] for p in o["chart"]["points"]) == 2300 and o["customers"]["walk_ins"] == 4
    assert [s["order_number"] for s in o["latest"]] and len(o["latest"]) == 4
    assert (await overview(db, person(tenant), start, end, east.id))["headline"]["current"]["sales"] == 0  # one branch: only its numbers


def test_chart_grain():
    assert [grain_for(d) for d in (1, 2, 62, 63, 366, 367)] == ["hour", "day", "day", "week", "week", "month"]


async def test_overview_needs_sales_access(db):
    tenant, *_ = await business(db)
    with pytest.raises(ForbiddenError):
        await overview(db, person(tenant, permissions=("items:read",)), TODAY, TODAY, None)


async def test_top_customers_and_suppliers_keep_purchases_and_debt_apart(db):
    from app.modules.inventory.models.supplier import Supplier
    from app.modules.procurement.models.purchase_order import PurchaseOrder

    tenant, main, _east, _a = await business(db)
    alice, bob = Customer(tenant_id=tenant.id, name="Alice"), Customer(tenant_id=tenant.id, name="Bob")
    acme = Supplier(tenant_id=tenant.id, name="Acme")
    db.add_all([alice, bob, acme])
    await db.flush()
    now = datetime.now(UTC)
    for customer, total, paid, due in ((alice, 3000, 1000, TODAY - timedelta(days=5)), (alice, 500, 500, None), (bob, 800, 800, None)):
        db.add(Order(tenant_id=tenant.id, order_number=uuid.uuid4().hex[:8], status="Completed", subtotal=total, total=total, amount_paid=paid,
                     customer_id=customer.id, branch_id=main.id, due_date=due, ordered_at=now))
    db.add(PurchaseOrder(tenant_id=tenant.id, reference="PO-1", status="Received", total=4000, supplier_id=acme.id, branch_id=main.id, created_at=now))
    db.add(ManualDebt(tenant_id=tenant.id, kind="payable", reference="B-1", supplier_id=acme.id, branch_id=main.id, amount=1500, amount_paid=500,
                      issue_date=TODAY - timedelta(days=20), due_date=TODAY - timedelta(days=2)))
    await db.flush()
    o = await overview(db, person(tenant, permissions=(*OWNER, "purchase_orders:read")), TODAY.replace(day=1), TODAY, None)
    c = o["customer_relations"]
    assert c["total"] == 2 and c["with_balance"] == 1 and c["receivables"] == 2000
    assert [(t["name"], t["purchases"], t["owed"], t["overdue"]) for t in c["top"]] == [("Alice", 3500, 2000, 2000), ("Bob", 800, 0, 0)]
    s = o["suppliers"]
    assert s["total"] == 1 and s["purchases"] == 4000 and s["payables"] == 1000 and s["overdue"] == 1000
    assert s["top"][0] | {"last_purchase": None} == {"id": str(acme.id), "name": "Acme", "purchases": 4000, "orders": 1, "owed": 1000, "paid": 500,
                                                    "overdue": 1000, "last_purchase": None}
    assert o["profit"] is not None and "net_margin" in o["profit"]
    narrow = await overview(db, person(tenant, permissions=("orders:read",)), TODAY.replace(day=1), TODAY, None)
    assert narrow["customer_relations"] is None and narrow["suppliers"] is None and narrow["profit"] is None
