"""One branch's dashboard: every figure for the selected branch only, from the services the rest of PESAA already uses.

No figure is calculated here a second way:
- sales, number of sales, average sale, trend and comparison: the Business Performance report (`performance.Report`);
- stock: Inventory → Valuation (`performance.Report.stock`, the branch's own warehouses);
- profit and loss: the Income Statement (`accounting.statements.income_statement`, the branch's posted journals);
- cash, bank and mobile money: Accounting → Cash & bank (`accounting.dashboard.domain("cash")`, the branch's postings);
- receivables and payables: Debts (`accounting.debt.overview`), kept apart, never netted;
- expenses by category: approved expense records of the branch (the same rows Expenses lists).

Each section stands on its own: a person without permission for one section (or a business without that module) gets
"no_access" / "off" for it and still sees the rest. Customer deposits (advance payments) are not tracked in PESAA, so that
section says so instead of showing a number. Postings with no branch are not added to any branch; their count is reported.
"""
import uuid
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cost_visibility import at_cost
from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.core.logging import get_logger
from app.modules.tenants.models import Tenant, User

log = get_logger("reporting.branch_dashboard")


def _can(user: User, permission: str) -> bool:
    return user.is_superuser or permission in user.permissions_names


def _module_on(user: User, *modules: str) -> bool:
    """Every business user may view the modules the business uses; a person is kept out of one by turning it off for them
    (Users → access), the same list that hides it in their menu. A section follows its module and its sub-module."""
    off = set(getattr(user, "disabled_modules", None) or [])
    return not off.intersection(modules)


async def _section(name: str, work) -> dict[str, Any]:
    try:
        data = await work()
    except ForbiddenError:
        return {"status": "no_access"}
    except (NotFoundError, ValidationError) as e:
        return {"status": "unavailable", "reason": str(e)}
    except Exception:
        log.exception("branch_dashboard.section_failed", extra={"_extra_fields": {"section": name}})
        return {"status": "error"}
    if data is None:
        return {"status": "no_access"}
    return {"status": "ok", **data} if isinstance(data, dict) else {"status": "ok", "data": data}


async def resolve_dashboard_branch(db: AsyncSession, user: User, active: uuid.UUID | None, requested: uuid.UUID | None = None) -> uuid.UUID:
    """The branch this dashboard is about: the active branch, validated against the person's branches (the same rule as every
    branch-scoped report). A branch dashboard always has exactly one branch; the business-wide view is the main dashboard."""
    from app.modules.accounting.service.workspace import resolve_branch

    branch_id = await resolve_branch(db, user, requested, active)
    if branch_id is None:
        raise ValidationError("Choose a branch to see its dashboard")
    return branch_id


async def branch_dashboard(db: AsyncSession, user: User, start: date, end: date, active: uuid.UUID | None,
                           requested: uuid.UUID | None = None, only: set[str] | None = None) -> dict:
    """`requested` names the branch explicitly (a branch's own report page), validated like the active branch; `only` limits the
    work to some sections (the others come back as "skipped")."""
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant")
    if start > end:
        raise ValidationError("The start date must not be after the end date")
    from app.modules.accounting.models.expense import Expense
    from app.modules.accounting.models.transaction import Transaction
    from app.modules.reporting.service.performance import (
        EXPENSE,
        Report,
        performance,
        previous_period,
    )
    from app.modules.tenants.models.branch import Branch
    from app.modules.tenants.service.feature import feature_enabled

    branch_id = await resolve_dashboard_branch(db, user, active, requested)
    tenant = await db.get(Tenant, user.tenant_id)
    branch = await db.get(Branch, branch_id)
    features = {k: await feature_enabled(db, tenant.id, k) for k in ("sales", "inventory", "accounting")}

    async def sales():
        if not features["sales"]:
            return {"status_override": "off"}
        if not _can(user, "orders:read") or not _module_on(user, "sales"):
            return None
        perf = await performance(db, user, start, end, branch_id, compare="previous")
        cur = perf["current"]
        changes = (perf.get("comparison") or {}).get("changes") or {}
        return {
            "total": cur["sales"], "net": cur["net_sales"], "count": cur["orders"], "average": cur["average_order"],
            "returns": cur["returns"], "grain": perf["grain"],
            "trend": [{"date": p["date"], "sales": p["sales"], "orders": p["orders"], "expenses": p["expenses"], "profit": p["profit"]} for p in perf["series"]],
            "previous": {k: changes[k] for k in ("sales", "orders", "average_order") if k in changes},
            "previous_period": {"from": perf["comparison"]["from_date"], "to": perf["comparison"]["to_date"]} if perf.get("comparison") else None,
            "top_products": perf["top_products"][:5],
        }

    async def stock():
        if not features["inventory"]:
            return {"status_override": "off"}
        if not _can(user, "items:read") or not _module_on(user, "inventory"):
            return None
        report = Report(db, tenant, [branch_id], False)
        s = await report.stock()
        from app.modules.inventory.service import branch_stock
        from app.modules.inventory.service.valuation import inventory_valuation
        warehouses = await branch_stock.warehouses_for_branches(db, tenant.id, [branch_id])
        quantities = None if warehouses is None else await branch_stock.stock_in(db, tenant.id, warehouses)
        units = (await inventory_valuation(db, tenant.id, quantities)).summary.total_units
        return {"value": at_cost(s["valuation"]), "products": s["products"], "units": units, "low": s["low_stock"], "out": s["out_of_stock"],
                "largest": s["largest"], "uses_warehouses": warehouses is not None}

    async def profit():
        if not features["accounting"]:
            return {"status_override": "off"}
        from app.modules.accounting.service.statements import income_statement
        from app.modules.accounting.service.workspace import allow
        allow(user, "journal_entries")
        if not _module_on(user, "accounting"):
            return None
        st = await income_statement(db, tenant.id, start, end, branch_id)
        prev_from, prev_to = previous_period(start, end)
        prev = await income_statement(db, tenant.id, prev_from, prev_to, branch_id)
        return {"revenue": st.total_revenue, "sales_revenue": st.total_sales_revenue, "service_revenue": st.total_service_revenue,
                "cogs": st.total_cogs, "gross_profit": st.gross_profit, "operating_expenses": st.total_operating_expenses,
                "other_income": st.total_other_income, "other_expenses": st.total_other_expenses, "net_profit": st.net_income,
                "net_margin_pct": st.net_margin_pct, "previous_net_profit": prev.net_income}

    async def cash():
        if not features["accounting"]:
            return {"status_override": "off"}
        from app.modules.accounting.service.dashboard import domain
        if not _module_on(user, "accounting"):
            return None
        data = await domain(db, user, "cash", 1, 100, active_branch=branch_id)
        totals = data["totals"]
        accounts = [{"name": a["name"], "code": a["code"], "kind": a["kind"], "balance": a["balance"]} for a in data["items"] if a["is_active"] or float(a["balance"] or 0) != 0]
        return {"cash": totals.get("Cash"), "bank": totals.get("Bank"), "mobile_money": totals.get("Mobile money"), "total": totals.get("Total"),
                "accounts": accounts, "negative_count": data["negative_count"]}

    async def debts():
        from app.modules.accounting.service.debt import overview
        if not _module_on(user, "accounting", "debts"):
            return None
        data = await overview(db, user, branch_id)
        t = data["totals"]
        pick = lambda v: None if v is None else {"outstanding": v.get("outstanding"), "overdue": v.get("overdue"), "count": v.get("total"), "aging": v.get("aging")}
        return {"receivable": pick(t.get("receivable")), "payable": pick(t.get("payable"))}

    async def expenses():
        if not features["accounting"]:
            return {"status_override": "off"}
        if not _can(user, "expenses:read") or not _module_on(user, "accounting", "expenses"):
            return None
        rows = (await db.execute(select(Expense.category, func.coalesce(func.sum(EXPENSE), 0), func.count(Expense.id))
                                 .where(Expense.tenant_id == tenant.id, Expense.branch_id == branch_id, Expense.status == "Approved",
                                        Expense.expense_date >= start, Expense.expense_date <= end)
                                 .group_by(Expense.category).order_by(func.sum(EXPENSE).desc()))).all()
        return {"total": round(sum(float(r[1]) for r in rows), 2), "count": sum(int(r[2]) for r in rows),
                "categories": [{"name": r[0], "amount": round(float(r[1]), 2), "count": int(r[2])} for r in rows]}

    async def unallocated():
        """Posted journals in the period that belong to no branch: not in any branch's figures, only in the business totals."""
        if not features["accounting"] or not _can(user, "journal_entries:read") or not _module_on(user, "accounting"):
            return None
        n = (await db.execute(select(func.count()).select_from(Transaction).where(
            Transaction.tenant_id == tenant.id, Transaction.branch_id.is_(None), Transaction.status == "Posted",
            Transaction.transaction_date >= start, Transaction.transaction_date <= end))).scalar_one()
        return {"journals": int(n)}

    sections = {}
    for name, work in (("sales", sales), ("stock", stock), ("profit", profit), ("cash", cash), ("debts", debts), ("expenses", expenses), ("unallocated", unallocated)):
        if only is not None and name not in only:
            sections[name] = {"status": "skipped"}
            continue
        result = await _section(name, work)
        if result.pop("status_override", None) == "off":
            result = {"status": "off"}
        sections[name] = result
    sections["deposits"] = {"status": "not_tracked"}
    return {
        "branch": {"id": str(branch.id), "name": branch.name, "location": branch.location, "is_main": branch.is_main},
        "from_date": start, "to_date": end, "currency": tenant.currency, **sections,
    }
