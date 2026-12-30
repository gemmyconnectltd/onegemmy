"""The owner's Overview (/dashboard): where the money is today, and the period's chart, attention list and cards.

The headline figures (sales, profit, expenses and their change) come from `performance()`, the Business Reports service, so the
dashboard and Business Reports always agree. This module adds what only the dashboard shows, built from the same services and
rules: Debts for what is owed, the cash-kind rule (accounting/service/cash_kinds.py) for cash in hand, MoMo and bank, the daily
report's deposit rule for unbanked cash, and Business Reports' breakdowns for the cards.

Every section follows the person's permissions and the business's modules: a section they may not see is None (left out of the
page), never zeros. Branch staff are limited to their branches here on the server, whatever the page asks for.
"""
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import Date, String, and_, cast, extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cost_visibility import at_cost
from app.core.exceptions import ForbiddenError, ValidationError
from app.modules.reporting.service.breakdowns import (
    _branch_quantities,
    can,
    financial,
    operations,
    sales_breakdown,
)
from app.modules.reporting.service.performance import (
    SALES,
    Report,
    _allowed_branches,
    _orders,
    money,
    previous_period,
)
from app.modules.sales.models.customer import Customer
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_item import OrderItem
from app.modules.tenants.models import Tenant, User
from app.modules.tenants.service.feature import feature_enabled

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _module_on(user: User, *modules: str) -> bool:
    """A person kept out of a module (Users → access) does not see its sections, the same list that hides it in their menu."""
    return not set(getattr(user, "disabled_modules", None) or []).intersection(modules)


async def _scope(db: AsyncSession, user: User, branch_id: uuid.UUID | None) -> tuple[Tenant, list[uuid.UUID] | None]:
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant")
    tenant = await db.get(Tenant, user.tenant_id)
    return tenant, await _allowed_branches(db, user, tenant.id, branch_id)


def grain_for(days: int) -> str:
    """The Sales-by-day chart: by hour for one day, by day up to 62 days, by week up to a year, by month beyond."""
    return "hour" if days == 1 else "day" if days <= 62 else "week" if days <= 366 else "month"


# ── Debts ────────────────────────────────────────────────────────────────────

async def _debts(db: AsyncSession, user: User, tenant: Tenant, branch_id: uuid.UUID | None, today: date) -> dict:
    """Owed to the business and by it, from the same projection as Debts → Overview (write-offs applied, voids left out)."""
    from app.modules.accounting.repository.debt import DebtRepository
    from app.modules.accounting.service.debt import resource
    from app.modules.currency.service import get_base_currency

    out: dict = {"receivables": None, "payables": None}
    if not await feature_enabled(db, tenant.id, "accounting") or not _module_on(user, "accounting", "debts"):
        return out
    currency = await get_base_currency(db, tenant.id)
    repo = DebtRepository(db)
    for kind in ("receivable", "payable"):
        if not can(user, f"{resource(kind)}:read"):
            continue
        rows = repo.projection(tenant.id, kind, currency, branch_id, today).subquery()
        open_ = rows.c.outstanding > 0
        party = func.coalesce(cast(rows.c.party_id, String), rows.c.name)  # one per customer or supplier
        r = (await db.execute(select(
            func.coalesce(func.sum(rows.c.base_outstanding), 0),
            func.coalesce(func.sum(rows.c.base_outstanding).filter(rows.c.is_overdue), 0),
            func.count(func.distinct(party)).filter(rows.c.is_overdue),
            func.min(rows.c.due_date).filter(rows.c.is_overdue),
            func.coalesce(func.sum(rows.c.base_outstanding).filter(and_(open_, rows.c.due_date >= today, rows.c.due_date <= today + timedelta(days=7))), 0),
            func.count().filter(and_(open_, rows.c.due_date >= today, rows.c.due_date <= today + timedelta(days=7))),
        ).select_from(rows))).one()
        item = {"total": money(r[0]), "overdue": money(r[1]), "overdue_parties": int(r[2] or 0),
                "oldest_overdue_days": (today - r[3]).days if r[3] else None}
        if kind == "payable":
            item |= {"due_7_days": money(r[4]), "due_7_days_count": int(r[5] or 0)}
        out["receivables" if kind == "receivable" else "payables"] = item
    return out


# ── Money position (today) ───────────────────────────────────────────────────

async def _cash(db: AsyncSession, user: User, tenant: Tenant, branch_id: uuid.UUID | None, today: date) -> dict | None:
    """Today's balance of every cash-type account by kind; cash in hand, mobile money and bank are never one figure."""
    from app.modules.accounting.repository.workspace import WorkspaceRepository
    from app.modules.accounting.service import cash_kinds

    if not await feature_enabled(db, tenant.id, "accounting") or not _module_on(user, "accounting") or not can(user, "banking:read"):
        return None
    balances = await WorkspaceRepository(db).balances(tenant.id, to_date=today, branch_id=branch_id)
    kinds: dict[str, dict] = {k: {"total": Decimal(0), "accounts": []} for k in cash_kinds.KINDS}
    for v in balances.values():
        account = v["account"]
        kind = cash_kinds.of(account)
        if kind is None:
            continue
        kinds[kind]["total"] += v["balance"]
        kinds[kind]["accounts"].append({"id": str(account.id), "code": account.code, "name": account.name, "balance": money(v["balance"])})
    for k in kinds.values():
        k["total"] = money(k["total"])
        k["accounts"].sort(key=lambda a: -a["balance"])
    # Other money the business owes (VAT, PAYE, loans…): liability accounts other than accounts payable (shown as "You owe
    # suppliers" from Debts). Kept apart from cash; never added to it.
    obligations = None
    if can(user, "journal_entries:read"):
        rows = [v for v in balances.values() if v["account"].type == "Liabilities" and not v["account"].code.startswith("2000") and v["balance"] != 0]
        obligations = {"total": money(sum((v["balance"] for v in rows), Decimal(0))),
                       "accounts": sorted(({"id": str(v["account"].id), "code": v["account"].code, "name": v["account"].name, "balance": money(v["balance"])} for v in rows),
                                          key=lambda a: -a["balance"])}
    return {**kinds, "total": round(sum(k["total"] for k in kinds.values()), 2), "obligations": obligations}


async def _stock(db: AsyncSession, user: User, tenant: Tenant, branches: list[uuid.UUID] | None) -> dict | None:
    """Stock at cost exactly as Inventory → Valuation and Business Reports compute it, with the products that are out."""
    from app.modules.inventory.models.product import Product

    if not can(user, "items:read") or not await feature_enabled(db, tenant.id, "inventory") or not _module_on(user, "inventory"):
        return None
    s = await Report(db, tenant, branches, False).stock()
    active = (Product.tenant_id == tenant.id, Product.is_active.is_(True))
    scoped = await _branch_quantities(db, tenant.id, branches)
    if scoped is None:
        out_names = (await db.execute(select(Product.name).where(*active, Product.stock <= 0).order_by(Product.name).limit(2))).scalars().all()
    else:
        names = dict((await db.execute(select(Product.id, Product.name).where(*active))).all())
        out_names = sorted(names[i] for i in names if scoped.get(i, 0) <= 0)[:2]
    return {"value": at_cost(s["valuation"]), "products": s["products"], "out": s["out_of_stock"], "low": s["low_stock"], "out_names": list(out_names)}


async def money_position(db: AsyncSession, user: User, branch_id: uuid.UUID | None) -> dict:
    """Balances today (not period figures): cash in hand, mobile money and bank each with its accounts, what customers owe and
    what is owed to suppliers, and stock at cost. Same rules as the daily report, Debts and Business Reports."""
    tenant, branches = await _scope(db, user, branch_id)
    today = datetime.now(ZoneInfo(tenant.timezone)).date()
    debts = await _debts(db, user, tenant, branch_id, today)
    if branch_id:
        branch_count = 1
    else:
        from app.modules.tenants.models.branch import Branch
        stmt = select(func.count(Branch.id)).where(Branch.tenant_id == tenant.id)
        if branches is not None:
            stmt = stmt.where(Branch.id.in_(branches))
        branch_count = int((await db.execute(stmt)).scalar_one())
    return {"as_of": today, "currency": tenant.currency, "branch_id": str(branch_id) if branch_id else None, "branches": branch_count,
            "cash": await _cash(db, user, tenant, branch_id, today), **debts, "stock": await _stock(db, user, tenant, branches)}


# ── The period ───────────────────────────────────────────────────────────────

async def _chart(db: AsyncSession, tenant: Tenant, branches, start: date, end: date) -> dict:
    """Sales per bucket for the period and, bucket for bucket, the previous period of the same length; best bucket, daily
    average and the busiest weekday and three-hour window (order times in the business's timezone)."""
    zone, tz = ZoneInfo(tenant.timezone), tenant.timezone
    days = (end - start).days + 1
    grain = grain_for(days)
    local = func.timezone(tz, Order.ordered_at)

    async def buckets(a: date, b: date) -> list[dict]:
        s, e = datetime.combine(a, time.min, zone), datetime.combine(b + timedelta(days=1), time.min, zone)
        key = extract("hour", local) if grain == "hour" else cast(func.date_trunc(grain, local), Date)
        rows = {r[0]: (r[1], r[2]) for r in (await db.execute(
            _orders(select(key, func.coalesce(func.sum(SALES), 0), func.count(Order.id)), tenant.id, branches, s, e).group_by(key))).all()}
        if grain == "hour":
            return [{"key": f"{h:02d}:00", "sales": money(rows.get(h, (0, 0))[0]), "orders": int(rows.get(h, (0, 0))[1])} for h in range(24)]
        out, cursor = [], a if grain == "day" else (a - timedelta(days=a.weekday()) if grain == "week" else a.replace(day=1))
        while cursor <= b:
            r = rows.get(cursor, (0, 0))
            out.append({"key": cursor.isoformat(), "sales": money(r[0]), "orders": int(r[1])})
            cursor = cursor + timedelta(days=1) if grain == "day" else cursor + timedelta(days=7) if grain == "week" else (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        return out

    current = await buckets(start, end)
    p_start, p_end = previous_period(start, end)
    previous = await buckets(p_start, p_end)
    points = [{**c, "previous": previous[i]["sales"] if i < len(previous) else None} for i, c in enumerate(current)]
    total = sum(p["sales"] for p in current)
    best = max(current, key=lambda p: p["sales"]) if total else None

    s, e = datetime.combine(start, time.min, zone), datetime.combine(end + timedelta(days=1), time.min, zone)
    dow, hour = extract("isodow", local), extract("hour", local)
    by_slot = (await db.execute(_orders(select(dow, hour, func.coalesce(func.sum(SALES), 0)), tenant.id, branches, s, e).group_by(dow, hour))).all()
    busiest = None
    if by_slot and days > 1:
        weekday: dict[int, float] = defaultdict(float)
        hours: dict[int, float] = defaultdict(float)
        for d, h, amount in by_slot:
            weekday[int(d)] += money(amount)
            hours[int(h)] += money(amount)
        window = max(range(24), key=lambda h: sum(hours.get((h + i) % 24, 0) for i in range(3)))
        busiest = {"weekday": max(weekday, key=weekday.get), "from_hour": window, "to_hour": (window + 3) % 24}
    return {"grain": grain, "points": points, "previous_from": p_start, "previous_to": p_end,
            "best": {"key": best["key"], "sales": best["sales"]} if best else None,
            "daily_average": round(total / days, 2) if days else None, "busiest": busiest}


async def _unbanked(db: AsyncSession, tenant: Tenant, branches, today: date) -> dict | None:
    """Cash customers paid at the till since the last deposit (the daily report's Deposit rule), looking back 90 days at most."""
    from app.modules.accounting.models.account import Account
    from app.modules.accounting.models.transaction import Transaction
    from app.modules.accounting.models.transaction_line import TransactionLine
    from app.modules.accounting.service import cash_kinds
    from app.modules.reporting.repository.daily import CASH_METHODS
    from app.modules.sales.models.order_payment import OrderPayment

    zone = ZoneInfo(tenant.timezone)
    last = (select(func.max(Transaction.transaction_date)).join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
            .where(Transaction.tenant_id == tenant.id, Transaction.status == "Posted", Transaction.type == "cash_transfer",
                   TransactionLine.type == "credit", TransactionLine.account_id.in_(cash_kinds.accounts_of_kind(Account, tenant.id, cash_kinds.CASH_IN_HAND))))
    if branches is not None:
        last = last.where(Transaction.branch_id.in_(branches))
    last_deposit = (await db.execute(last)).scalar_one()
    since_day = max(last_deposit + timedelta(days=1) if last_deposit else today - timedelta(days=90), today - timedelta(days=90))
    paid = func.coalesce(OrderPayment.base_amount, OrderPayment.amount * func.coalesce(OrderPayment.exchange_rate, 1))
    stmt = select(func.coalesce(func.sum(paid), 0), func.min(OrderPayment.paid_at)).where(
        OrderPayment.tenant_id == tenant.id, OrderPayment.status == "Completed", func.lower(OrderPayment.payment_method).in_(CASH_METHODS),
        OrderPayment.paid_at >= datetime.combine(since_day, time.min, zone))
    if branches is not None:
        stmt = stmt.where(OrderPayment.branch_id.in_(branches))
    amount, first = (await db.execute(stmt)).one()
    if not amount or money(amount) <= 0:
        return None
    return {"amount": money(amount), "since": first.astimezone(zone).date(), "last_deposit": last_deposit}


async def _attention(db: AsyncSession, user: User, tenant: Tenant, branch_id, branches, today: date, debts: dict, stock: dict | None) -> list[dict]:
    """Things that need the owner today, only those that apply and that this person can act on, most money at stake first."""
    items: list[dict] = []
    r = debts.get("receivables")
    if r and r["overdue"] > 0:
        detail = f"{r['overdue_parties']} customer{'s' if r['overdue_parties'] != 1 else ''}"
        if r["oldest_overdue_days"] is not None:
            detail += f" · oldest {r['oldest_overdue_days']} days"
        items.append({"kind": "overdue", "tone": "error", "amount": r["overdue"], "title": "overdue", "detail": detail,
                      "action": "Follow up", "href": "/debts/receivables?status=overdue"})
    if stock and stock["out"]:
        names = ", ".join(stock["out_names"])
        items.append({"kind": "out_of_stock", "tone": "error", "amount": None, "count": stock["out"],
                      "title": f"{stock['out']} product{'s' if stock['out'] != 1 else ''} out of stock", "detail": f"Incl. {names}" if names else None,
                      "action": "Reorder", "href": "/inventory/stock?status=out"})
    if stock and stock["low"]:
        items.append({"kind": "low_stock", "tone": "warning", "amount": None, "count": stock["low"],
                      "title": f"{stock['low']} product{'s' if stock['low'] != 1 else ''} running low", "detail": "Reorder soon",
                      "action": "View", "href": "/inventory/stock?status=low"})
    if await feature_enabled(db, tenant.id, "accounting") and _module_on(user, "accounting") and can(user, "banking:read"):
        unbanked = await _unbanked(db, tenant, branches, today)
        if unbanked:
            items.append({"kind": "unbanked", "tone": "warning", "amount": unbanked["amount"], "title": "cash not banked",
                          "detail": f"Taken at the till since {unbanked['since'].day} {MONTHS[unbanked['since'].month - 1]}",
                          "action": "Record deposit", "href": "/accounting/cash-bank?transfer=1"})
    p = debts.get("payables")
    if p and p.get("due_7_days", 0) > 0:
        n = p["due_7_days_count"]
        items.append({"kind": "bills_due", "tone": "warning", "amount": p["due_7_days"], "title": "due to suppliers this week",
                      "detail": f"{n} bill{'s' if n != 1 else ''} due within 7 days", "action": "Pay", "href": "/debts/payables"})
    if await feature_enabled(db, tenant.id, "sales") and _module_on(user, "sales") and can(user, "orders:read"):
        from app.modules.sales.models.target import Target
        month = f"{MONTHS[today.month - 1]} {today.year}"
        has_target = (await db.execute(select(func.count(Target.id)).where(Target.tenant_id == tenant.id, Target.period == month))).scalar_one()
        if not has_target:
            items.append({"kind": "no_target", "tone": "info", "amount": None, "title": f"No sales target for {month.split()[0]}",
                          "detail": "Set one to track progress", "action": "Set target", "href": "/sales/targets"})
    from app.modules.approvals.models import ApprovalRequest
    from app.modules.approvals.service import can_decide
    if can_decide(user):
        stmt = select(func.count(ApprovalRequest.id)).where(ApprovalRequest.tenant_id == tenant.id, ApprovalRequest.status == "pending")
        if branches is not None:
            stmt = stmt.where(ApprovalRequest.branch_id.in_(branches) | ApprovalRequest.branch_id.is_(None))
        pending = int((await db.execute(stmt)).scalar_one())
        if pending:
            items.append({"kind": "approvals", "tone": "info", "amount": None, "count": pending,
                          "title": f"{pending} request{'s' if pending != 1 else ''} waiting for approval", "detail": "Sales, credit and expenses",
                          "action": "Review", "href": "/approvals"})
    # Money at stake first (largest amount), then the rest in the order above.
    return sorted(items, key=lambda i: -(i["amount"] or 0))


def _method(name: str | None) -> str:
    m = (name or "").lower()
    if any(w in m for w in ("momo", "mobile", "mtn", "airtel")):
        return "momo"
    if m == "insurance":
        return "insurance"
    if "cash" in m:
        return "cash"
    if "card" in m:
        return "card"
    if "bank" in m or "transfer" in m or "cheque" in m:
        return "bank"
    return "other"


async def _payment_mix(db: AsyncSession, tenant: Tenant, branches, s: datetime, e: datetime) -> dict:
    """How the period's sales were paid: payments received for them by method (MoMo and bank apart, the daily report's rule),
    and what is still owed on them as credit."""
    from app.modules.sales.models.order_payment import OrderPayment

    rate = func.coalesce(Order.base_total / func.nullif(Order.total, 0), 1)
    paid = func.coalesce(OrderPayment.base_amount, OrderPayment.amount * func.coalesce(OrderPayment.exchange_rate, 1))
    rows = (await db.execute(_orders(select(OrderPayment.payment_method, func.coalesce(func.sum(paid), 0))
                                     .select_from(OrderPayment).join(Order, Order.id == OrderPayment.order_id)
                                     .where(OrderPayment.status == "Completed"), tenant.id, branches, s, e)
                             .group_by(OrderPayment.payment_method))).all()
    mix: dict[str, float] = defaultdict(float)
    for method, amount in rows:
        mix[_method(method)] += money(amount)
    owed = (await db.execute(_orders(select(func.coalesce(func.sum(func.greatest(Order.total - Order.amount_paid, 0) * rate), 0)),
                                     tenant.id, branches, s, e))).scalar_one()
    mix["credit"] += money(owed)
    sales_count = int((await db.execute(_orders(select(func.count(Order.id)), tenant.id, branches, s, e))).scalar_one())
    order = ("cash", "momo", "bank", "card", "insurance", "credit", "other")
    return {"sales": sales_count, "methods": [{"method": k, "amount": round(mix[k], 2)} for k in order if mix.get(k, 0) > 0]}


async def _party_debts(db: AsyncSession, tenant: Tenant, kind: str, branch_id, today: date) -> dict:
    """Per customer or supplier (party id): outstanding, overdue and paid, from the Debts projection."""
    from app.modules.accounting.repository.debt import DebtRepository
    from app.modules.currency.service import get_base_currency

    rows = DebtRepository(db).projection(tenant.id, kind, await get_base_currency(db, tenant.id), branch_id, today).subquery()
    data = (await db.execute(select(rows.c.party_id, func.coalesce(func.sum(rows.c.base_outstanding), 0),
                                    func.coalesce(func.sum(rows.c.base_outstanding).filter(rows.c.is_overdue), 0),
                                    func.coalesce(func.sum(rows.c.paid * rows.c.rate), 0))
                             .where(rows.c.party_id.is_not(None)).group_by(rows.c.party_id))).all()
    return {r[0]: {"owed": money(r[1]), "overdue": money(r[2]), "paid": money(r[3])} for r in data}


async def _customer_relations(db: AsyncSession, user: User, tenant: Tenant, branch_id, branches, s: datetime, e: datetime, today: date, ops_customers: dict | None) -> dict | None:
    """Customers: how many, new and returning in the period, who owes, and the ten who bought the most in the period with
    what they owe now (Debts) and when they last bought. Purchases and debt are separate figures, never added together."""
    if ops_customers is None or not _module_on(user, "sales", "customers"):
        return None
    total = int((await db.execute(select(func.count(Customer.id)).where(Customer.tenant_id == tenant.id))).scalar_one())
    zone = ZoneInfo(tenant.timezone)
    top = (await db.execute(_orders(select(Order.customer_id, Customer.name, func.coalesce(func.sum(SALES), 0), func.count(Order.id))
                                    .join(Customer, Customer.id == Order.customer_id), tenant.id, branches, s, e)
                            .group_by(Order.customer_id, Customer.name).order_by(func.sum(SALES).desc()).limit(10))).all()
    ids = [r[0] for r in top]
    last_stmt = select(Order.customer_id, func.max(Order.ordered_at)).where(Order.tenant_id == tenant.id, Order.status == "Completed", Order.customer_id.in_(ids)).group_by(Order.customer_id)
    if branches is not None:
        last_stmt = last_stmt.where(Order.branch_id.in_(branches))
    last = dict((await db.execute(last_stmt)).all()) if ids else {}
    debts = await _party_debts(db, tenant, "receivable", branch_id, today) if can(user, "accounts_receivable:read") and _module_on(user, "accounting", "debts") \
        and await feature_enabled(db, tenant.id, "accounting") else None
    return {
        "total": total, "new": ops_customers["new_customers"], "bought": ops_customers["buying_customers"], "returning": ops_customers["returning"],
        "with_balance": None if debts is None else sum(1 for d in debts.values() if d["owed"] > 0),
        "receivables": None if debts is None else round(sum(d["owed"] for d in debts.values()), 2),
        "top": [{"id": str(r[0]), "name": r[1], "purchases": money(r[2]), "orders": int(r[3]),
                 "owed": None if debts is None else debts.get(r[0], {}).get("owed", 0.0),
                 "overdue": None if debts is None else debts.get(r[0], {}).get("overdue", 0.0),
                 "last_purchase": last[r[0]].astimezone(zone).date().isoformat() if last.get(r[0]) else None} for r in top],
    }


async def _supplier_relations(db: AsyncSession, user: User, tenant: Tenant, branch_id, branches, s: datetime, e: datetime, today: date) -> dict | None:
    """Suppliers: how many, what was bought from them in the period (purchase orders, as Business Reports → Purchases), what is
    owed, paid and overdue (Debts), and the ten bought from most."""
    from app.modules.inventory.models.supplier import Supplier
    from app.modules.procurement.models.purchase_order import PurchaseOrder

    if not can(user, "purchase_orders:read") or not await feature_enabled(db, tenant.id, "procurement") or not _module_on(user, "procurement"):
        return None
    amount = func.coalesce(PurchaseOrder.base_total, PurchaseOrder.total * func.coalesce(PurchaseOrder.exchange_rate, 1))
    scope = (PurchaseOrder.branch_id.in_(branches),) if branches is not None else ()
    po = (PurchaseOrder.tenant_id == tenant.id, PurchaseOrder.created_at >= s, PurchaseOrder.created_at < e, PurchaseOrder.status != "Cancelled", *scope)
    total_suppliers = int((await db.execute(select(func.count(Supplier.id)).where(Supplier.tenant_id == tenant.id))).scalar_one())
    purchases = money((await db.execute(select(func.coalesce(func.sum(amount), 0)).where(*po))).scalar_one())
    top = (await db.execute(select(PurchaseOrder.supplier_id, Supplier.name, func.coalesce(func.sum(amount), 0), func.count(PurchaseOrder.id))
                            .join(Supplier, Supplier.id == PurchaseOrder.supplier_id).where(*po)
                            .group_by(PurchaseOrder.supplier_id, Supplier.name).order_by(func.sum(amount).desc()).limit(10))).all()
    ids = [r[0] for r in top]
    last = dict((await db.execute(select(PurchaseOrder.supplier_id, func.max(PurchaseOrder.created_at))
                                  .where(PurchaseOrder.tenant_id == tenant.id, PurchaseOrder.status != "Cancelled", PurchaseOrder.supplier_id.in_(ids), *scope)
                                  .group_by(PurchaseOrder.supplier_id))).all()) if ids else {}
    debts = await _party_debts(db, tenant, "payable", branch_id, today) if can(user, "accounts_payable:read") and _module_on(user, "accounting", "debts") \
        and await feature_enabled(db, tenant.id, "accounting") else None
    zone = ZoneInfo(tenant.timezone)
    return {
        "total": total_suppliers, "purchases": purchases,
        "payables": None if debts is None else round(sum(d["owed"] for d in debts.values()), 2),
        "overdue": None if debts is None else round(sum(d["overdue"] for d in debts.values()), 2),
        "top": [{"id": str(r[0]), "name": r[1], "purchases": money(r[2]), "orders": int(r[3]),
                 "owed": None if debts is None else debts.get(r[0], {}).get("owed", 0.0),
                 "paid": None if debts is None else debts.get(r[0], {}).get("paid", 0.0),
                 "overdue": None if debts is None else debts.get(r[0], {}).get("overdue", 0.0),
                 "last_purchase": last[r[0]].astimezone(zone).date().isoformat() if last.get(r[0]) else None} for r in top],
    }


async def _inventory_adjustments(db: AsyncSession, tenant_id: uuid.UUID, start: date, end: date, branch_id) -> Decimal:
    """Net debit on 5800 Inventory Adjustment in the period (a loss is positive, a gain negative), when it is an operating expense."""
    from sqlalchemy import case

    from app.modules.accounting.models import Account, Transaction, TransactionLine
    from app.modules.accounting.service.pnl_sections import OPERATING, section_sql
    stmt = (select(func.coalesce(func.sum(case((TransactionLine.type == "debit", TransactionLine.amount), else_=-TransactionLine.amount)), 0))
            .join(Transaction, Transaction.id == TransactionLine.transaction_id).join(Account, Account.id == TransactionLine.account_id)
            .where(Transaction.tenant_id == tenant_id, Transaction.status == "Posted", Transaction.transaction_date >= start,
                   Transaction.transaction_date <= end, Account.code == "5800", section_sql(Account) == OPERATING))
    if branch_id is not None:
        stmt = stmt.where(Transaction.branch_id == branch_id)
    return Decimal(str((await db.execute(stmt)).scalar_one()))


async def _profit(db: AsyncSession, user: User, tenant: Tenant, branch_id, start: date, end: date) -> dict | None:
    """Profit and loss from posted accounting entries: the Income Statement itself, so it matches Accounting → Reports."""
    from app.modules.accounting.service.statements import income_statement

    if not can(user, "journal_entries:read") or not await feature_enabled(db, tenant.id, "accounting") or not _module_on(user, "accounting"):
        return None
    st = await income_statement(db, tenant.id, start, end, branch_id)
    # Stock adjustments (5800 Inventory Adjustment: counts, damage, corrections) on their own line, out of operating expenses, so a
    # stock gain is never mistaken for trading profit. Net profit stays the Income Statement's, for the same period and branch.
    adjustments = await _inventory_adjustments(db, tenant.id, start, end, branch_id)
    return {"revenue": money(st.total_revenue), "cogs": money(st.total_cogs), "gross_profit": money(st.gross_profit),
            "inventory_adjustments": money(adjustments),
            "operating_expenses": money(Decimal(str(st.total_operating_expenses)) - adjustments), "other_income": money(st.total_other_income),
            "other_expenses": money(st.total_other_expenses), "net_profit": money(st.net_income),
            "net_margin": float(st.net_margin_pct) if st.net_margin_pct is not None else None}


async def overview(db: AsyncSession, user: User, start: date, end: date, branch_id: uuid.UUID | None) -> dict:
    """Everything on the Overview for the period except the money position: the headline figures (performance(), compared with
    the previous period), the Sales-by-day chart, Needs your attention, the six cards and the latest sales. One request."""
    if not can(user, "orders:read"):
        raise ForbiddenError("Permission required: orders:read")
    if start > end:
        raise ValidationError("The start date must not be after the end date")
    tenant, branches = await _scope(db, user, branch_id)
    zone = ZoneInfo(tenant.timezone)
    today = datetime.now(zone).date()
    s, e = datetime.combine(start, time.min, zone), datetime.combine(end + timedelta(days=1), time.min, zone)

    async def optional(work):
        try:
            return await work
        except ForbiddenError:
            return None

    debts = await _debts(db, user, tenant, branch_id, today)
    stock = await _stock(db, user, tenant, branches)
    report = Report(db, tenant, branches, False)

    categories = await optional(sales_breakdown(db, user, start, end, branch_id, "category", limit=6))
    from app.modules.reporting.service.salespeople import salespeople_report
    team = await optional(salespeople_report(db, user, start, end, branch_id, include_rows=False))
    expenses = None
    if _module_on(user, "accounting", "expenses"):
        expenses = await optional(financial(db, user, start, end, branch_id))
    ops = await operations(db, user, start, end, branch_id)
    people = ops["customers"]
    if people is not None:
        walk_ins = (await db.execute(_orders(select(func.count(Order.id)), tenant.id, branches, s, e).where(Order.customer_id.is_(None)))).scalar_one()
        people = {"bought": people["buying_customers"], "new": people["new_customers"], "came_back": people["returning"],
                  "walk_ins": int(walk_ins), "biggest": people["top"][0] if people["top"] else None}

    from app.modules.tenants.models.branch import Branch
    latest_stmt = (select(Order.id, Order.order_number, Order.payment_method, Order.ordered_at, SALES, Customer.name,
                          select(func.count(OrderItem.id)).where(OrderItem.order_id == Order.id).scalar_subquery(), Branch.name)
                   .outerjoin(Customer, Customer.id == Order.customer_id).outerjoin(Branch, Branch.id == Order.branch_id)
                   .where(Order.tenant_id == tenant.id, Order.status == "Completed").order_by(Order.ordered_at.desc()).limit(8))
    if branches is not None:
        latest_stmt = latest_stmt.where(Order.branch_id.in_(branches))
    latest = [{"id": str(r[0]), "order_number": r[1], "paid_by": r[2], "ordered_at": r[3].astimezone(zone).isoformat() if r[3] else None,
               "total": money(r[4]), "customer": r[5], "items": int(r[6] or 0), "branch": r[7]} for r in (await db.execute(latest_stmt)).all()]

    # The headline tiles are Business Reports' own figures and change against the previous period of the same length.
    from app.modules.reporting.service.performance import performance
    perf = await performance(db, user, start, end, branch_id, compare="previous")
    headline = {"current": perf["current"], "comparison": perf["comparison"], "series": perf["series"], "grain": perf["grain"],
                "can_see_expenses": perf["can_see_expenses"], "can_see_other_income": perf["can_see_other_income"]}

    return {
        "from_date": start, "to_date": end, "currency": tenant.currency, "timezone": tenant.timezone, "branch_id": str(branch_id) if branch_id else None,
        "headline": headline,
        "last_sale_at": latest[0]["ordered_at"] if latest else None,
        "chart": await _chart(db, tenant, branches, start, end),
        "attention": await _attention(db, user, tenant, branch_id, branches, today, debts, stock),
        "top_products": await report.top_products(start, end, limit=10),
        "customer_relations": await _customer_relations(db, user, tenant, branch_id, branches, s, e, today, ops["customers"]),
        "suppliers": await _supplier_relations(db, user, tenant, branch_id, branches, s, e, today),
        "profit": await _profit(db, user, tenant, branch_id, start, end),
        "categories": None if categories is None else {"total": categories["totals"]["sales"],
                                                       "rows": [{"name": c["name"], "sales": c["sales"], "quantity": c["quantity"]} for c in categories["rows"][:5]]},
        "team": None if team is None else [{"name": p["salesperson"], "sales": p["sales"], "orders": p["orders"]}
                                           for p in sorted(team["people"], key=lambda p: -p["sales"]) if p["sales"] > 0][:10],
        "payments": await _payment_mix(db, tenant, branches, s, e),
        "customers": people,
        "expenses": None if expenses is None else {"total": expenses["expenses_total"], "count": sum(c["count"] for c in expenses["by_category"]),
                                                   "rows": [{"name": c["name"], "amount": c["amount"]} for c in expenses["by_category"][:5]]},
        "latest": latest,
        "generated_at": datetime.now(UTC).isoformat(),
    }
