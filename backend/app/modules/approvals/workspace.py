"""Approval Management: every request in one place, whatever module it belongs to, from the records themselves.

Sources: approval requests (price, stock, transfer, void, discount, debt), expenses, purchase requisitions and leave.
Nothing is copied or deleted: each list reads the source table, so a decided request stays findable for ever.
Tabs: mine (waiting for my decision), submitted (asked by me), pending, approved, rejected, completed (carried out), all."""
import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.modules.accounting.models.expense import Expense
from app.modules.approvals.models import ApprovalRequest
from app.modules.approvals.service import KIND_LABEL, _branch_ok, can_decide
from app.modules.audit.models import AuditLog
from app.modules.hr.models.employee import Employee
from app.modules.hr.models.leave import LeaveRequest
from app.modules.procurement.models.requisition import PurchaseRequisition
from app.modules.tenants.models import User

TABS = ("mine", "submitted", "pending", "approved", "rejected", "completed", "all")
STATUS = {"Pending": "pending", "Approved": "approved", "Rejected": "rejected", "Cancelled": "cancelled", "Reversed": "reversed"}
# An approved expense is posted and approved leave is in force (both done); an approved requisition still has to be bought.
DONE_WHEN_APPROVED = {"expense", "leave"}
SOURCES = ("approval", "expense", "requisition", "leave")


def _can(user: Any, perm: str) -> bool:
    return user.is_superuser or (user.role or "").lower() in ("admin", "owner") or perm in (user.permissions_names or [])


def _status_filter(col, tab: str, status: str | None, native=False):
    want = {"pending": "pending", "approved": "approved", "rejected": "rejected", "mine": "pending"}.get(tab) or status
    if not want:
        return None
    if native:
        return col == next((k for k, v in STATUS.items() if v == want), want)
    return col == want


async def _names(db: AsyncSession, ids: set) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {i: n for i, n in (await db.execute(select(User.id, User.full_name).where(User.id.in_(ids)))).all()}


async def requests(db: AsyncSession, user: Any, *, tab: str, search: str | None, source: str | None, kind: str | None, status: str | None,
                   branch_id: uuid.UUID | None, start: date | None, end: date | None, offset: int, limit: int) -> dict:
    t = user.tenant_id
    take = offset + limit
    like = f"%{search.strip()}%" if search else None
    from app.core.sod import _policy, is_owner_role
    owner_self = is_owner_role(user) and bool((await _policy(db, t)).get("owner_self_approve"))
    rows: list[dict] = []
    total = 0
    since = datetime.combine(start, time.min) if start else None
    until = datetime.combine(end, time.max) if end else None

    async def run(stmt, count_stmt, convert):
        nonlocal total
        total += (await db.execute(count_stmt)).scalar_one()
        for r in (await db.execute(stmt.limit(take))).all():
            rows.append(await convert(r))

    # 1. Approval requests
    if source in (None, "approval"):
        A = ApprovalRequest
        w = [A.tenant_id == t]
        decides = [k for k in KIND_LABEL if can_decide(user, k)]
        sees_all = _can(user, "approvals:read") or bool(decides)
        if tab == "mine":
            w += [A.status == "pending", A.kind.in_(decides), or_(A.requested_by.is_(None), A.requested_by != user.id)]
        elif tab == "submitted" or not sees_all:
            w.append(A.requested_by == user.id)
        if status in ("completed", "failed"):
            w += [A.status == "approved", A.execution_status == ("executed" if status == "completed" else "failed")]
        elif (f := _status_filter(A.status, tab, status)) is not None:
            w.append(f)
        if tab == "completed":
            w.append(A.execution_status == "executed")
        if kind:
            w.append(A.kind == kind)
        if branch_id:
            w.append(A.branch_id == branch_id)
        if like:
            w.append(or_(A.reference.ilike(like), A.title.ilike(like), A.requested_by_name.ilike(like), A.decided_by_name.ilike(like)))
        if since:
            w.append(A.created_at >= since)
        if until:
            w.append(A.created_at <= until)

        async def conv(r):
            a = r[0]
            return {"source": "approval", "id": str(a.id), "reference": a.reference, "type": KIND_LABEL.get(a.kind, a.kind), "kind": a.kind,
                    "title": a.title, "status": a.status, "execution": a.execution_status, "requested_by": a.requested_by_name,
                    "requested_by_id": str(a.requested_by) if a.requested_by else None, "requested_at": a.created_at, "decided_by": a.decided_by_name,
                    "decided_at": a.decided_at, "branch_id": str(a.branch_id) if a.branch_id else None, "amount": a.payload.get("new_price") or a.payload.get("total"),
                    "impact": impact(a.kind, a.payload),
                    "can_decide": a.status == "pending" and (a.requested_by != user.id or (owner_self and a.kind == "stock_adjustment"))
                                  and can_decide(user, a.kind) and _branch_ok(user, a.branch_id),
                    "self_approved": a.status == "approved" and a.decided_by is not None and a.decided_by == a.requested_by,
                    "link": f"/approvals?request={a.id}"}
        await run(select(A).where(*w).order_by(A.created_at.desc()), select(func.count()).select_from(A).where(*w), conv)

    # 2.–4. Expenses, purchase requisitions, leave: each module's own records and statuses.
    for src, model, perm_read, perm_decide, by, at_col in (
        ("expense", Expense, "expenses:read", "expenses:approve", "created_by", "created_at"),
        ("requisition", PurchaseRequisition, "requisitions:read", "requisitions:approve", "requested_by", "created_at"),
        ("leave", LeaveRequest, "leave:read", "leave:approve", None, "created_at"),
    ):
        if source not in (None, src) or kind or status == "failed":
            continue
        reads, decides = _can(user, perm_read), _can(user, perm_decide)
        owner = getattr(model, by) if by else None
        if not reads and owner is None:
            continue
        w = [model.tenant_id == t]
        if tab == "mine":
            if not decides:
                continue
            w.append(model.status == "Pending")
            if owner is not None:
                w.append(or_(owner.is_(None), owner != user.id))
        elif tab == "submitted" or not reads:
            if owner is None:
                continue
            w.append(owner == user.id)
        if status == "completed":
            if src not in DONE_WHEN_APPROVED:
                continue
            w.append(model.status == "Approved")
        elif (f := _status_filter(model.status, tab, status, native=True)) is not None:
            w.append(f)
        if tab == "completed":
            if src not in DONE_WHEN_APPROVED:
                continue
            w.append(model.status == "Approved")  # an approved expense is posted; an approved requisition or leave is in force
        if branch_id and hasattr(model, "branch_id"):
            w.append(model.branch_id == branch_id)
        if like:
            cols = [c for c in (getattr(model, "reference", None), getattr(model, "title", None), getattr(model, "item_name", None),
                                getattr(model, "leave_type", None)) if c is not None]
            w.append(or_(*(c.ilike(like) for c in cols)))
        if since:
            w.append(getattr(model, at_col) >= since)
        if until:
            w.append(getattr(model, at_col) <= until)
        stmt = select(model, Employee).outerjoin(Employee, Employee.id == model.employee_id) if src == "leave" else select(model)

        async def conv(r, src=src, decides=decides, owner_name=by):
            m = r[0]
            who = getattr(m, owner_name) if owner_name else None
            decider = getattr(m, "approved_by", None) or getattr(m, "decided_by", None)
            names = await _names(db, {who, decider})
            base = {"source": src, "id": str(m.id), "status": STATUS.get(m.status, m.status.lower()),
                    "execution": "executed" if m.status == "Approved" and src in DONE_WHEN_APPROVED else None, "requested_at": m.created_at,
                    "requested_by_id": str(who) if who else None, "decided_by": names.get(decider),
                    "decided_at": getattr(m, "approved_at", None) or getattr(m, "decided_at", None) or (m.updated_at if m.status != "Pending" else None),
                    "branch_id": str(m.branch_id) if getattr(m, "branch_id", None) else None, "kind": src,
                    "can_decide": m.status == "Pending" and decides and who != user.id,
                    "self_approved": m.status == "Approved" and decider is not None and decider == who}
            if src == "expense":
                return {**base, "impact": f"{float(m.amount):,.0f} {m.currency_code or ''}".strip(), "reference": m.reference, "type": "Expense", "title": m.title, "requested_by": names.get(who), "amount": float(m.amount),
                        "link": f"/expenses/list?expense={m.id}"}
            if src == "requisition":
                return {**base, "impact": f"{float(m.quantity):g} requested", "reference": m.reference, "type": "Purchase requisition", "title": f"{m.item_name} × {float(m.quantity):g}",
                        "requested_by": names.get(who), "amount": None, "link": "/procurement/requisitions"}
            emp = r[1]
            return {**base, "impact": f"{m.days} days", "reference": None, "type": "Leave", "title": f"{m.leave_type} leave · {m.days} days ({m.from_date} → {m.to_date})",
                    "requested_by": emp.full_name if emp else None, "amount": None, "link": "/hr/leave"}
        await run(stmt.where(*w).order_by(getattr(model, at_col).desc()), select(func.count()).select_from(model).where(*w), conv)

    rows.sort(key=lambda r: (r["requested_at"].timestamp() if r["requested_at"] else 0), reverse=True)
    return {"items": rows[offset:offset + limit], "total": total}


def _n(v) -> str:
    try:
        return f"{float(v):,.0f}"
    except (TypeError, ValueError):
        return "—"


def impact(kind: str, p: dict) -> str | None:
    """What the request changes, in one line, by kind."""
    if kind == "price_change":
        return f"{_n(p.get('old_price'))} → {_n(p.get('new_price'))}"
    if kind == "stock_adjustment":
        diff = float(p.get("new_stock") or 0) - float(p.get("old_stock") or 0)
        return f"{_n(p.get('old_stock'))} → {_n(p.get('new_stock'))} ({'+' if diff >= 0 else ''}{diff:g})"
    if kind == "sale_void":
        return f"Void {p.get('order_number', 'sale')} · {_n(p.get('total'))}"
    if kind == "discount":
        return f"{p.get('discount_percent', '—')}% off · {_n(p.get('discount_amount'))}"
    if kind == "debt_over_limit":
        return f"New debt {_n(p.get('amount'))} (limit {_n(p.get('limit'))})"
    if kind == "stock_transfer":
        return p.get("route") or "Move stock between branches"
    return None


async def summary(db: AsyncSession, user: Any) -> dict:
    """The four cards: counts of what this person may see. Overdue = still pending after 2 days."""
    from datetime import UTC, timedelta
    args = {"search": None, "source": None, "kind": None, "branch_id": None, "start": None, "offset": 0, "limit": 0}
    count = lambda **kw: requests(db, user, **{**args, **kw})
    old = (datetime.now(UTC) - timedelta(days=2)).date()
    return {"pending": (await count(tab="pending", status=None, end=None))["total"],
            "approved": (await count(tab="approved", status=None, end=None))["total"],
            "rejected": (await count(tab="rejected", status=None, end=None))["total"],
            "overdue": (await count(tab="pending", status=None, end=old))["total"],
            "mine": (await count(tab="mine", status=None, end=None))["total"]}


ENTITY = {"approval": "approval", "expense": "expense", "requisition": "purchase_requisition", "leave": "leave_request"}


async def detail(db: AsyncSession, user: Any, source: str, record_id: uuid.UUID) -> dict:
    """One request: who asked, for what, who decided, what was carried out, and its timeline from the audit log."""
    if source not in SOURCES:
        raise NotFoundError("Unknown kind of request")
    found = await requests(db, user, tab="all", search=None, source=source, kind=None, status=None, branch_id=None, start=None, end=None, offset=0, limit=100000) \
        if source != "approval" else None
    if source == "approval":
        a = (await db.execute(select(ApprovalRequest).where(ApprovalRequest.id == record_id, ApprovalRequest.tenant_id == user.tenant_id))).scalar_one_or_none()
        if a is None:
            raise NotFoundError("Request not found")
        if not (a.requested_by == user.id or _can(user, "approvals:read") or can_decide(user, a.kind)):
            raise ForbiddenError("You can't see this request")
        from app.modules.approvals.service import to_dict
        info = {**to_dict(a), "type": KIND_LABEL.get(a.kind, a.kind), "source": "approval",
                "can_decide": a.status == "pending" and a.requested_by != user.id and can_decide(user, a.kind) and _branch_ok(user, a.branch_id),
                "can_retry": a.status == "approved" and a.execution_status == "failed" and can_decide(user, a.kind)}
    else:
        info = next((r for r in found["items"] if r["id"] == str(record_id)), None)
        if info is None:
            raise NotFoundError("Request not found")
    logs = (await db.execute(select(AuditLog).where(AuditLog.tenant_id == user.tenant_id, AuditLog.entity_type == ENTITY[source],
                                                    AuditLog.entity_id == str(record_id)).order_by(AuditLog.created_at))).scalars().all()
    timeline = [{"at": x.created_at, "by": x.actor_name, "action": x.action, "summary": x.summary} for x in logs]
    return {"request": info, "timeline": timeline}


async def history(db: AsyncSession, user: Any, offset: int, limit: int) -> dict:
    """Every submission, decision and execution, newest first (for people who may see all requests)."""
    if not (_can(user, "approvals:read") or any(can_decide(user, k) for k in KIND_LABEL)):
        raise ForbiddenError("You can't see the request history")
    actions = or_(AuditLog.action.like("approval.%"), AuditLog.action.in_(("expense.create", "expense.approve", "expense.reject")),
                  AuditLog.action.like("requisition.%"), AuditLog.action.like("leave.%"))
    w = [AuditLog.tenant_id == user.tenant_id, actions]
    total = (await db.execute(select(func.count()).select_from(AuditLog).where(*w))).scalar_one()
    logs = (await db.execute(select(AuditLog).where(*w).order_by(AuditLog.created_at.desc()).offset(offset).limit(limit))).scalars().all()
    return {"total": total, "items": [{"at": x.created_at, "by": x.actor_name, "action": x.action, "summary": x.summary,
                                       "entity": x.entity_type, "entity_id": x.entity_id} for x in logs]}
