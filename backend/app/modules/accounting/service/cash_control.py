"""Undeposited funds and cash accountability (see models/cash_control.py for the design).

Money rules:
* A cash sale already debits Cash on Hand (1000); a collection here is that cash payment (sales_order_payments, method cash),
  never a second balance. Outstanding = what it collected - what confirmed deposits banked from it.
* A confirmed deposit posts the existing cash transfer journal: Dr the bank or mobile-money account / Cr Cash on Hand. It is
  an asset transfer: no revenue, no expense. A pending deposit reserves the cash it names but posts nothing yet.
* A deposit is allocated to the payments it banks, oldest first. A payment is never allocated beyond what it collected (the
  payment rows are locked while the deposit is made), so the same cash can't be banked twice.
* Reversing a confirmed deposit posts a reversing journal; the deposit, its allocations and its history stay.

Who (owners and business administrators may do everything):
* cash_deposits:create: bank one's own till cash and explain what is held. Without cash_deposits:read people see and bank
  only the cash they took themselves.
* cash_deposits:read: every collection in one's branches. cash_deposits:approve: review retained cash (within the policy's
  manager limit, never one's own case when independent approval is on). cash_deposits:update: the retention policy.
* banking:approve (finance): confirm, reject or reverse deposits and sign off cash reconciliations.
"""
import asyncio
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import and_, case, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.cash_control import (
    REASONS,
    CashCaseEvent,
    CashCaseReview,
    CashDeposit,
    CashDepositAllocation,
    CashPolicy,
    CashReconciliation,
    CashRetentionCase,
)
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.repository.reporting import ReportingRepository
from app.modules.accounting.service import cash_kinds
from app.modules.audit.service import record_audit
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_payment import OrderPayment
from app.modules.tenants.models import Branch, Tenant, User

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
REASON_LABELS = {"bank_closed": "Bank closed", "security": "Security reasons", "operating_cash": "Business operating cash",
                 "banking_challenge": "Deposit/banking challenge", "other": "Other"}
OPEN = ("draft", "pending_review", "approved", "rejected", "clarification")
MAX_FILE = 5 * 1024 * 1024


# ── Who ──────────────────────────────────────────────────────────────────────

def _admin(user: User) -> bool:
    return bool(user.is_superuser) or (user.role or "").lower() in ("admin", "owner")


def _has(user: User, permission: str) -> bool:
    return _admin(user) or permission in user.permissions_names


def _tenant(user: User) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no business")
    return user.tenant_id


def sees_all(user: User) -> bool:
    """Every collection in one's branches (not only one's own)."""
    return _has(user, "cash_deposits:read") or _has(user, "cash_deposits:approve") or _has(user, "banking:approve")


def may_deposit(user: User) -> bool:
    return _has(user, "cash_deposits:create")


def may_confirm(user: User) -> bool:
    return _has(user, "banking:approve")


def may_review(user: User) -> bool:
    return _has(user, "cash_deposits:approve")


def may_configure(user: User) -> bool:
    return _has(user, "cash_deposits:update")


def branch_scope(user: User) -> set[uuid.UUID] | None:
    """The branches this person works in; None = every branch."""
    if user.is_superuser:
        return None
    if user.branch_ids is not None:
        return {uuid.UUID(str(b)) for b in user.branch_ids if b}
    return {user.branch_id} if user.branch_id else None


def _in_scope(user: User, branch_id: uuid.UUID | None) -> bool:
    scope = branch_scope(user)
    return scope is None or branch_id in scope


def capabilities(user: User) -> dict:
    return {"sees_all": sees_all(user), "deposit": may_deposit(user), "confirm": may_confirm(user), "review": may_review(user),
            "configure": may_configure(user), "reconcile": may_review(user) or may_confirm(user)}


# ── Policy and time ──────────────────────────────────────────────────────────

async def _zone(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    name = (await db.execute(select(Tenant.timezone).where(Tenant.id == tenant_id))).scalar_one_or_none() or "UTC"
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        name = "UTC"
    return name


def _today(zone: str) -> date:
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(zone)).date()


async def policy(db: AsyncSession, tenant_id: uuid.UUID) -> CashPolicy:
    """The business's retention policy; created on first use, tracking cash from that day on."""
    row = await db.get(CashPolicy, tenant_id)
    if row is None:
        row = CashPolicy(tenant_id=tenant_id, tracking_from=_today(await _zone(db, tenant_id)), approval_threshold=ZERO,
                         max_retention_days=3, escalate_after_days=2, explanation_min=10, evidence_reasons=[],
                         independent_approval=True, confirm_deposits=False, aging_bands=[1, 3, 7, 14])
        db.add(row)
        await db.flush()
    return row


def _policy_view(row: CashPolicy) -> dict:
    return {"tracking_from": row.tracking_from, "approval_threshold": row.approval_threshold, "manager_limit": row.manager_limit,
            "max_retention_days": row.max_retention_days, "escalate_after_days": row.escalate_after_days,
            "explanation_min": row.explanation_min, "evidence_reasons": list(row.evidence_reasons or []),
            "independent_approval": row.independent_approval, "confirm_deposits": row.confirm_deposits,
            "approve_comment_above": row.approve_comment_above, "till_variance_threshold": row.till_variance_threshold,
            "aging_bands": list(row.aging_bands or [1, 3, 7, 14])}


async def get_policy(db: AsyncSession, user: User) -> dict:
    row = await policy(db, _tenant(user))
    await db.commit()
    return {**_policy_view(row), "reasons": [{"value": k, "label": v} for k, v in REASON_LABELS.items()], "can": capabilities(user)}


async def update_policy(db: AsyncSession, user: User, data) -> dict:
    tenant_id = _tenant(user)
    if not may_configure(user):
        raise ForbiddenError("Only the owner, an administrator or someone allowed to set the cash retention policy can change it")
    row = await policy(db, tenant_id)
    before = _policy_view(row)
    for key, value in data.model_dump(exclude={"tracking_from"}).items():
        setattr(row, key, value)
    if data.tracking_from is not None:
        row.tracking_from = data.tracking_from
    row.updated_by = user.id
    after = _policy_view(row)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="cash.policy",
                       entity_type="cash_policy", entity_id=str(tenant_id), summary="Cash retention policy changed",
                       changes=_json({"before": before, "after": after}))
    await db.commit()
    return await get_policy(db, user)


# ── Collections (the cash register) ──────────────────────────────────────────

def _collected():
    """A collection's cash in the ledger currency; a reversed payment collected nothing."""
    return case((OrderPayment.status == "Reversed", 0), else_=func.coalesce(OrderPayment.base_amount, OrderPayment.amount))


def _business_day(zone: str):
    return func.date(func.timezone(zone, OrderPayment.paid_at))


def _allocated(tenant_id: uuid.UUID):
    return (select(CashDepositAllocation.payment_id,
                   func.coalesce(func.sum(case((CashDeposit.status == "confirmed", CashDepositAllocation.amount), else_=0)), 0).label("banked"),
                   func.coalesce(func.sum(case((CashDeposit.status == "pending", CashDepositAllocation.amount), else_=0)), 0).label("pending"))
            .join(CashDeposit, CashDeposit.id == CashDepositAllocation.deposit_id)
            .where(CashDepositAllocation.tenant_id == tenant_id).group_by(CashDepositAllocation.payment_id).subquery())


def batch_key(day: date, branch_id, cashier_id) -> str:
    return f"{day.isoformat()}~{branch_id or '-'}~{cashier_id or '-'}"


def _key_of(c) -> str:
    """The collection batch a case belongs to."""
    return batch_key(c.business_date, c.branch_id, c.cashier_id)


def parse_batch(key: str) -> tuple[date, uuid.UUID | None, uuid.UUID | None]:
    try:
        day, branch, cashier = key.split("~")
        return date.fromisoformat(day), (None if branch == "-" else uuid.UUID(branch)), (None if cashier == "-" else uuid.UUID(cashier))
    except (ValueError, AttributeError) as exc:
        raise ValidationError("Unknown collection batch") from exc


async def _base(db: AsyncSession, user: User, filters: dict | None = None):
    """The collections this person may see, with their banked and reserved amounts. Returns (statement, zone, policy)."""
    tenant_id = _tenant(user)
    pol = await policy(db, tenant_id)
    zone = await _zone(db, tenant_id)
    alloc = _allocated(tenant_id)
    day = _business_day(zone).label("business_date")
    collected = _collected().label("collected")
    banked = func.coalesce(alloc.c.banked, 0).label("banked")
    pending = func.coalesce(alloc.c.pending, 0).label("pending")
    stmt = (select(OrderPayment.id, OrderPayment.reference, OrderPayment.order_id, Order.order_number, OrderPayment.paid_at,
                   OrderPayment.created_at.label("recorded_at"), day,
                   OrderPayment.branch_id, OrderPayment.received_by, OrderPayment.status, collected, banked, pending)
            .join(Order, Order.id == OrderPayment.order_id)
            .outerjoin(alloc, alloc.c.payment_id == OrderPayment.id)
            .where(OrderPayment.tenant_id == tenant_id, func.lower(OrderPayment.payment_method) == "cash",
                   _business_day(zone) >= pol.tracking_from))
    scope = branch_scope(user)
    if scope is not None:
        stmt = stmt.where(OrderPayment.branch_id.in_(scope))
    if not sees_all(user):
        stmt = stmt.where(OrderPayment.received_by == user.id)
    f = filters or {}
    if f.get("branch_id"):
        stmt = stmt.where(OrderPayment.branch_id == f["branch_id"])
    if f.get("cashier_id"):
        stmt = stmt.where(OrderPayment.received_by == f["cashier_id"])
    if f.get("start"):
        stmt = stmt.where(_business_day(zone) >= f["start"])
    if f.get("end"):
        stmt = stmt.where(_business_day(zone) <= f["end"])
    if f.get("search"):
        like = f"%{f['search'].strip()}%"
        stmt = stmt.where(or_(OrderPayment.reference.ilike(like), Order.order_number.ilike(like)))
    if f.get("open"):
        stmt = stmt.where(_collected() - func.coalesce(alloc.c.banked, 0) > 0)
    return stmt, zone, pol


async def _names(db: AsyncSession, tenant_id: uuid.UUID, users: set, branches: set) -> tuple[dict, dict]:
    users = {u for u in users if u}
    branches = {b for b in branches if b}
    people = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(users)))).all()) if users else {}
    places = dict((await db.execute(select(Branch.id, Branch.name).where(Branch.tenant_id == tenant_id, Branch.id.in_(branches)))).all()) if branches else {}
    return people, places


def _row(r, people: dict, places: dict) -> dict:
    collected, banked, pending = Decimal(r.collected), Decimal(r.banked), Decimal(r.pending)
    outstanding = collected - banked
    status = ("reversed" if r.status == "Reversed" else "banked" if outstanding <= 0 else "reserved" if outstanding - pending <= 0
              else "partly_banked" if banked > 0 else "held")
    return {"id": r.id, "receipt": r.reference, "order_id": r.order_id, "sale": r.order_number, "paid_at": r.paid_at,
            "business_date": r.business_date, "branch_id": r.branch_id, "branch": places.get(r.branch_id), "cashier_id": r.received_by,
            "cashier": people.get(r.received_by), "collected": collected, "banked": banked, "pending": pending,
            "outstanding": outstanding, "available": collected - banked - pending, "status": status,
            "batch": batch_key(r.business_date, r.branch_id, r.received_by)}


async def collections(db: AsyncSession, user: User, filters: dict, offset: int, limit: int, sort: str = "-paid_at") -> dict:
    stmt, _, _ = await _base(db, user, filters)
    sub = stmt.subquery()
    total = (await db.execute(select(func.count(), func.coalesce(func.sum(sub.c.collected), 0), func.coalesce(func.sum(sub.c.banked), 0),
                                     func.coalesce(func.sum(sub.c.pending), 0)).select_from(sub))).one()
    order = {"paid_at": sub.c.paid_at, "collected": sub.c.collected, "outstanding": sub.c.collected - sub.c.banked}
    key = sort.lstrip("-")
    column = order.get(key, sub.c.paid_at)
    rows = (await db.execute(select(sub).order_by(column.desc() if sort.startswith("-") else column.asc(), sub.c.id).offset(offset).limit(limit))).all()
    people, places = await _names(db, _tenant(user), {r.received_by for r in rows}, {r.branch_id for r in rows})
    await db.commit()
    return {"items": [_row(r, people, places) for r in rows], "total": total[0],
            "summary": {"collected": Decimal(total[1]), "banked": Decimal(total[2]), "pending": Decimal(total[3]),
                        "outstanding": Decimal(total[1]) - Decimal(total[2])}}


async def _batches(db: AsyncSession, user: User, filters: dict) -> list[dict]:
    """Collections grouped by business day, branch and cashier: every collection counts (an "only open" filter keeps batches
    that still hold cash, it never drops a batch's other sales). Each batch shows its latest case and any held cash that no case
    explains yet (cash collected after the last case was opened)."""
    open_only = bool(filters.get("open"))
    stmt, zone, pol = await _base(db, user, {k: v for k, v in filters.items() if k != "open"})
    sub = stmt.subquery()
    query = (select(sub.c.business_date, sub.c.branch_id, sub.c.received_by, func.count(),
                    func.sum(sub.c.collected), func.sum(sub.c.banked), func.sum(sub.c.pending),
                    func.min(sub.c.paid_at), func.max(sub.c.paid_at))
             .group_by(sub.c.business_date, sub.c.branch_id, sub.c.received_by)
             .order_by(sub.c.business_date.desc()))
    if open_only:
        query = query.having(func.sum(sub.c.collected) - func.sum(sub.c.banked) > 0)
    rows = (await db.execute(query)).all()
    tenant_id = _tenant(user)
    cases = await _cases_for(db, tenant_id, [(r[0], r[1], r[2]) for r in rows])
    people, places = await _names(db, tenant_id, {r[2] for r in rows}, {r[1] for r in rows})
    today = _today(zone)
    out = []
    for day, branch, cashier, count, collected, banked, pending, first, last in rows:
        collected, banked, pending = Decimal(collected), Decimal(banked), Decimal(pending)
        key = batch_key(day, branch, cashier)
        own = cases.get(key, [])
        # The batch row shows its open case; closed ones stay reachable from history (never shown as the batch's state).
        open_cases = [c for c in own if c.status == "open"]
        latest = open_cases[-1] if open_cases else None
        uncovered = await _uncovered(db, tenant_id, zone, day, branch, cashier, own)
        outstanding = collected - banked
        out.append({"key": key, "business_date": day, "branch_id": branch, "branch": places.get(branch), "cashier_id": cashier,
                    "cashier": people.get(cashier), "collections": count, "collected": collected, "banked": banked, "pending": pending,
                    "outstanding": outstanding, "available": collected - banked - pending, "first_at": first, "last_at": last,
                    "age_days": (today - day).days, "unexplained": uncovered,
                    "case": _case_brief(latest, await _case_totals(db, latest, zone), today, pol) if latest else None,
                    "cases": len(own), "closed_cases": [{"id": c.id, "reference": c.reference} for c in own if c.status == "closed"],
                    "needs_explanation": uncovered > 0 and day < today})
    return out


async def batches(db: AsyncSession, user: User, filters: dict) -> list[dict]:
    result = await _batches(db, user, filters)
    await db.commit()
    return result


# ── Cases ────────────────────────────────────────────────────────────────────
# A case explains one stretch of a batch's held cash: the collections in (covers_from, covers_until], fixed when it is opened.
# Its review (draft, pending_review, approved, rejected, clarification) and its deposit progress (held, partial, deposited)
# are separate; Overdue is worked out from the expected date and the balance. The lifecycle status is open, closed or reversed.

async def _cases_for(db: AsyncSession, tenant_id: uuid.UUID, keys: list[tuple]) -> dict[str, list[CashRetentionCase]]:
    """The live (not reversed) cases of these batches, oldest first."""
    if not keys:
        return {}
    days = {k[0] for k in keys}
    rows = (await db.execute(select(CashRetentionCase).where(CashRetentionCase.tenant_id == tenant_id, CashRetentionCase.status != "reversed",
                                                             CashRetentionCase.business_date.in_(days))
                             .order_by(CashRetentionCase.covers_until, CashRetentionCase.created_at))).scalars().all()
    out: dict[str, list[CashRetentionCase]] = defaultdict(list)
    for c in rows:
        out[batch_key(c.business_date, c.branch_id, c.cashier_id)].append(c)
    return out


def _batch_where(tenant_id: uuid.UUID, zone: str, day: date, branch_id, cashier_id, after: datetime | None = None, until: datetime | None = None):
    where = [OrderPayment.tenant_id == tenant_id, func.lower(OrderPayment.payment_method) == "cash", _business_day(zone) == day,
             OrderPayment.branch_id == branch_id if branch_id else OrderPayment.branch_id.is_(None),
             OrderPayment.received_by == cashier_id if cashier_id else OrderPayment.received_by.is_(None)]
    # Coverage follows when the payment was recorded (not the sale's own time), so a sale synced late can't slip into an older case.
    if after is not None:
        where.append(OrderPayment.created_at > after)
    if until is not None:
        where.append(OrderPayment.created_at <= until)
    return where


async def _batch_totals(db: AsyncSession, tenant_id: uuid.UUID, zone: str, day: date, branch_id, cashier_id,
                        after: datetime | None = None, until: datetime | None = None) -> tuple[Decimal, Decimal, Decimal]:
    """(collected, banked, reserved by pending deposits) for a batch, or the part of it collected in (after, until]."""
    alloc = _allocated(tenant_id)
    row = (await db.execute(select(func.coalesce(func.sum(_collected()), 0), func.coalesce(func.sum(alloc.c.banked), 0),
                                   func.coalesce(func.sum(alloc.c.pending), 0))
                            .select_from(OrderPayment).outerjoin(alloc, alloc.c.payment_id == OrderPayment.id)
                            .where(*_batch_where(tenant_id, zone, day, branch_id, cashier_id, after, until)))).one()
    return Decimal(row[0]), Decimal(row[1]), Decimal(row[2])


async def _case_totals(db: AsyncSession, c: CashRetentionCase, zone: str) -> tuple[Decimal, Decimal, Decimal]:
    return await _batch_totals(db, c.tenant_id, zone, c.business_date, c.branch_id, c.cashier_id, c.covers_from, c.covers_until)


async def _uncovered(db: AsyncSession, tenant_id: uuid.UUID, zone: str, day: date, branch_id, cashier_id,
                     own: list[CashRetentionCase]) -> Decimal:
    """Held cash of a batch that no case explains: collected after the last case was opened, not banked or reserved."""
    after = own[-1].covers_until if own else None
    collected, banked, pending = await _batch_totals(db, tenant_id, zone, day, branch_id, cashier_id, after=after)
    return max(collected - banked - pending, ZERO)


def _progress(c: CashRetentionCase, outstanding: Decimal) -> str:
    """Deposit progress of the RETAINED amount: held (none of it deposited), partial, deposited."""
    if outstanding <= 0:
        return "deposited"
    return "partial" if outstanding < c.retained else "held"


def _flags(c: CashRetentionCase, outstanding: Decimal, today: date, pol: CashPolicy) -> tuple[bool, bool]:
    """(overdue, escalated). Overdue: past the expected date with a balance. Escalated: overdue for the configured days, or no
    independent manager could be assigned."""
    overdue = c.status == "open" and outstanding > 0 and c.expected_date < today
    escalated = c.status == "open" and (c.escalated_at is not None or (overdue and (today - c.expected_date).days >= (pol.escalate_after_days or 0)))
    return overdue, escalated


def _case_brief(c: CashRetentionCase, totals: tuple[Decimal, Decimal, Decimal], today: date, pol: CashPolicy) -> dict:
    collected, banked, _ = totals
    outstanding = collected - banked
    overdue, escalated = _flags(c, outstanding, today, pol)
    return {"id": c.id, "reference": c.reference, "status": c.status, "review_status": c.review_status,
            "deposit_progress": _progress(c, outstanding), "overdue": overdue, "escalated": escalated,
            "reason": c.reason, "reason_label": REASON_LABELS.get(c.reason, c.reason), "explanation": c.explanation,
            "expected_date": c.expected_date, "retained": c.retained, "outstanding": max(outstanding, ZERO),
            "deposited": max(min(c.retained - outstanding, c.retained), ZERO), "needs_review": c.needs_review}


async def _next_ref(db: AsyncSession, model, tenant_id: uuid.UUID, prefix: str) -> str:
    count = (await db.execute(select(func.count()).select_from(model).where(model.tenant_id == tenant_id))).scalar_one()
    return f"{prefix}-{count + 1:06d}"


async def _event(db: AsyncSession, c: CashRetentionCase, user: User | None, kind: str, comment: str | None = None, **data) -> None:
    db.add(CashCaseEvent(tenant_id=c.tenant_id, case_id=c.id, kind=kind, actor_id=getattr(user, "id", None),
                         actor_name=getattr(user, "full_name", None), comment=comment, data=_json(data) or None,
                         created_at=datetime.now(UTC)))  # the moment it happened (now() would be the request's start for every event)


def _json(value):
    from app.modules.accounting.service.workspace import encoded
    return encoded(value)


async def _approvers(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None) -> list[User]:
    """People offered to review retained cash in this branch, each once: owners, administrators, and active people whose role is
    granted cash_deposits:approve and who are assigned to that branch."""
    from app.modules.tenants.models import Permission, Role
    granted = select(Role.id).join(Role.permissions).where(Role.tenant_id == tenant_id, Permission.name == "cash_deposits:approve")
    people = (await db.execute(select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True), or_(
        User.is_superuser.is_(True), func.lower(User.role).in_(("admin", "owner")), User.role_id.in_(granted))).order_by(User.full_name))).scalars().all()
    out: dict[uuid.UUID, User] = {}
    for p in people:
        if p.is_superuser or (p.role or "").lower() in ("admin", "owner"):
            out[p.id] = p
            continue
        # Only managers assigned to this branch (someone with no branch assignment is not offered for a branch's cash).
        ids = p.branch_ids if p.branch_ids is not None else ([p.branch_id] if p.branch_id else [])
        if branch_id is not None and str(branch_id) in {str(i) for i in ids}:
            out[p.id] = p
    return list(out.values())


async def reviewers(db: AsyncSession, user: User, branch_id: uuid.UUID | None, cashier_id: uuid.UUID | None = None) -> list[dict]:
    """Managers who can review this cash. With independent approval on, the person asking and the cashier are left out."""
    tenant_id = _tenant(user)
    pol = await policy(db, tenant_id)
    excluded = {user.id, cashier_id} if pol.independent_approval else set()
    people = [p for p in await _approvers(db, tenant_id, branch_id) if p.id not in excluded]
    from app.modules.tenants.models import Role
    roles = dict((await db.execute(select(Role.id, Role.name).where(Role.id.in_({p.role_id for p in people if p.role_id})))).all()) if people else {}
    await db.commit()
    return [{"id": p.id, "name": p.full_name, "role": roles.get(p.role_id) or (p.role or "").capitalize() or None, "email": p.email} for p in people]


def _self(pol: CashPolicy, user: User, c: CashRetentionCase) -> bool:
    """Independent approval: nobody, owners included, decides on cash they collected or explained."""
    return bool(pol.independent_approval) and user.id in (c.prepared_by, c.cashier_id)


SELF_REVIEW = "You can't approve cash you collected or explained. Another manager must review it."


async def _check_retention(db: AsyncSession, user: User, pol: CashPolicy, data, day: date, branch_id, cashier_id, today: date,
                           retained: Decimal) -> tuple[bool, uuid.UUID | None, bool]:
    """Validates a retention explanation; returns (needs a manager's review, reviewer, escalate: no independent manager exists)."""
    if data.reason not in REASONS:
        raise ValidationError("Choose a reason for the cash still held")
    least = max(pol.explanation_min, 20) if data.reason == "other" else pol.explanation_min
    if len(data.explanation) < least:
        raise ValidationError(f"Explain in at least {least} characters why the cash is still held" + (" (\"Other\" needs a detailed explanation)" if data.reason == "other" else ""))
    if data.expected_date < today:
        raise ValidationError("The expected deposit date can't be earlier than today")
    needs_review = retained >= (pol.approval_threshold or ZERO)
    if not needs_review:
        return False, None, False
    allowed = {p.id for p in await _approvers(db, user.tenant_id, branch_id)}
    if pol.independent_approval:
        allowed -= {user.id, cashier_id}
        if not allowed:
            return True, None, True  # nobody independent can review: it waits, escalated to the owner
    reviewer = data.reviewer_id
    if reviewer is None:
        raise ValidationError("Choose the manager who will review the cash still held")
    if reviewer not in allowed:
        raise ValidationError("Choose another manager: you can't review cash you collected or explained" if reviewer in (user.id, cashier_id)
                              else "The reviewer must be a manager allowed to review retained cash in this branch")
    return True, reviewer, False


async def _open_case(db: AsyncSession, user: User, pol: CashPolicy, data, key: str, zone: str, client_key: str | None,
                     submit: bool = True, deposit: CashDeposit | None = None) -> CashRetentionCase:
    """A new case for the batch's held cash that no case explains yet (collected after the last case was opened)."""
    day, branch_id, cashier_id = parse_batch(key)
    tenant_id = user.tenant_id
    own = (await _cases_for(db, tenant_id, [(day, branch_id, cashier_id)])).get(key, [])
    covers_from = own[-1].covers_until if own else None
    covers_until = datetime.now(UTC)
    collected, banked, pending = await _batch_totals(db, tenant_id, zone, day, branch_id, cashier_id, covers_from, covers_until)
    retained = collected - banked - pending
    if retained <= 0:
        raise ValidationError("All this cash is deposited or already explained: there is nothing new to explain")
    today = _today(zone)
    needs_review, reviewer, escalate = await _check_retention(db, user, pol, data, day, branch_id, cashier_id, today, retained)
    evidence = data.reason in (pol.evidence_reasons or [])
    review_status = "draft" if (not submit or evidence) else ("pending_review" if needs_review else "approved")
    c = CashRetentionCase(tenant_id=tenant_id, reference=await _next_ref(db, CashRetentionCase, tenant_id, "RET"), client_key=client_key,
                          branch_id=branch_id, cashier_id=cashier_id, business_date=day, collected=collected, retained=retained,
                          covers_from=covers_from, covers_until=covers_until, reason=data.reason, explanation=data.explanation,
                          expected_date=data.expected_date, reviewer_id=reviewer, prepared_by=user.id, status="open",
                          review_status=review_status, deposit_progress="held", needs_review=needs_review,
                          escalated_at=datetime.now(UTC) if escalate else None)
    db.add(c)
    await db.flush()
    await _event(db, c, user, "opened", data.explanation, reason=data.reason, retained=retained, collected=collected,
                 expected_date=data.expected_date, reviewer_id=reviewer, deposit=getattr(deposit, "reference", None),
                 follows=own[-1].reference if own else None)
    if escalate:
        await _event(db, c, None, "escalated", "No independent manager can review this cash: the owner must assign one or turn independent approval off")
    if review_status == "pending_review":
        await _notify_review(db, c)
    if review_status == "approved":
        await _event(db, c, None, "approved", "Accepted without review: below the approval threshold", threshold=pol.approval_threshold)
    elif review_status == "pending_review":
        await _event(db, c, user, "submitted")
    elif evidence and submit:
        await _event(db, c, user, "note", "Waiting for supporting evidence before it can be submitted")
    return c


# ── Notifications ────────────────────────────────────────────────────────────

CASE_LINK = "/cash-management/undeposited?case={id}"


def _is_admin_person(p: User) -> bool:
    return bool(p.is_superuser) or (p.role or "").lower() in ("admin", "owner")


async def _notify_review(db: AsyncSession, c: CashRetentionCase) -> None:
    """A case waits for review: its reviewer, or (escalated, no reviewer) the owners and administrators."""
    from app.modules.notifications.service import notify
    if c.reviewer_id:
        people = [c.reviewer_id]
    else:
        pol = await policy(db, c.tenant_id)
        excluded = {c.prepared_by, c.cashier_id} if pol.independent_approval else set()
        people = [p.id for p in await _approvers(db, c.tenant_id, c.branch_id) if p.id not in excluded and _is_admin_person(p)]
    await notify(db, c.tenant_id, people, kind="cash_case_review", title=f"Retained cash waiting for your review: {c.reference}",
                 body=f"{c.retained:,.2f} held · {REASON_LABELS.get(c.reason, c.reason)}. {c.explanation[:140]}",
                 link=CASE_LINK.format(id=c.id), dedupe_key=f"case-review:{c.id}:{datetime.now(UTC):%Y%m%d%H%M%S%f}")


async def _notify_returned(db: AsyncSession, c: CashRetentionCase, decision: str, comment: str | None) -> None:
    from app.modules.notifications.service import notify
    what = "rejected" if decision == "rejected" else "needs clarification"
    await notify(db, c.tenant_id, [c.prepared_by, c.cashier_id], kind=f"cash_case_{decision}", title=f"Retained cash {c.reference} {what}",
                 body=comment, link=CASE_LINK.format(id=c.id), dedupe_key=f"case-{decision}:{c.id}:{datetime.now(UTC):%Y%m%d%H%M%S%f}")


async def notify_overdue(db: AsyncSession, tenant_id: uuid.UUID | None = None) -> int:
    """Open cases past their expected date with cash still held: the preparer, the cashier and the branch's managers are told,
    once per expected date (a new date that passes notifies again). Safe to run as often as wanted."""
    from app.modules.notifications.service import notify
    stmt = select(CashRetentionCase).where(CashRetentionCase.status == "open", CashRetentionCase.expected_date <= func.current_date())
    if tenant_id is not None:
        stmt = stmt.where(CashRetentionCase.tenant_id == tenant_id)
    sent = 0
    zones: dict[uuid.UUID, str] = {}
    for c in (await db.execute(stmt)).scalars().all():
        if c.tenant_id not in zones:
            zones[c.tenant_id] = await _zone(db, c.tenant_id)
        zone = zones[c.tenant_id]
        if c.expected_date >= _today(zone):
            continue
        collected, banked, _ = await _case_totals(db, c, zone)
        held = collected - banked
        if held <= 0:
            continue
        managers = [p.id for p in await _approvers(db, c.tenant_id, c.branch_id) if not _is_admin_person(p)]
        sent += await notify(db, c.tenant_id, [c.prepared_by, c.cashier_id, *managers], kind="cash_case_overdue",
                             title=f"Retained cash overdue: {c.reference}", body=f"{held:,.2f} was expected in the bank by {c.expected_date:%d %b %Y}.",
                             link=CASE_LINK.format(id=c.id), dedupe_key=f"case-overdue:{c.id}:{c.expected_date.isoformat()}")
    return sent


async def run_overdue_forever() -> None:
    """The hourly overdue check (started with the app when CASH_NOTIFICATIONS_BACKGROUND is on)."""
    import asyncio

    from app.core.database import AsyncSessionLocal
    from app.core.logging import get_logger
    log = get_logger("cash.overdue")
    while True:
        try:
            async with AsyncSessionLocal() as session:
                if await notify_overdue(session):
                    await session.commit()
        except Exception:
            log.exception("cash.overdue_check_failed")
        await asyncio.sleep(max(300, settings.CASH_OVERDUE_INTERVAL_SECONDS))


async def _settle(db: AsyncSession, c: CashRetentionCase, zone: str, user: User | None) -> None:
    """After a deposit, a reversal or a decision: record the deposit progress; close a case whose retained cash is all deposited
    and whose explanation is approved; reopen a closed case whose deposit was reversed. A zero balance never skips a review."""
    collected, banked, _ = await _case_totals(db, c, zone)
    outstanding = collected - banked
    c.deposit_progress = _progress(c, outstanding)
    if c.status == "open" and c.review_status == "approved" and outstanding <= 0:
        c.status, c.closed_at = "closed", datetime.now(UTC)
        await _event(db, c, user, "closed", "All the retained cash has been deposited and confirmed")
    elif c.status == "closed" and outstanding > 0:
        c.status, c.closed_at = "open", None
        if c.needs_review:
            c.review_status = "pending_review"
        await _event(db, c, user, "reopened", "A deposit was reversed: cash is held again", outstanding=outstanding)
        if c.review_status == "pending_review":
            await _notify_review(db, c)


async def _case(db: AsyncSession, user: User, case_id: uuid.UUID, lock: bool = False) -> CashRetentionCase:
    stmt = select(CashRetentionCase).where(CashRetentionCase.id == case_id, CashRetentionCase.tenant_id == _tenant(user))
    c = (await db.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if c is None or not _in_scope(user, c.branch_id) or not (sees_all(user) or c.cashier_id == user.id or c.prepared_by == user.id
                                                            or c.reviewer_id == user.id):
        raise NotFoundError("Retention case not found")
    return c


async def open_case(db: AsyncSession, user: User, data) -> dict:
    tenant_id = _tenant(user)
    if not may_deposit(user):
        raise ForbiddenError("You don't have permission to explain held cash. Ask the owner for \"Bank own till cash\".")
    await ReportingRepository(db).lock_tenant(tenant_id)
    prior = (await db.execute(select(CashRetentionCase).where(CashRetentionCase.tenant_id == tenant_id,
                                                              CashRetentionCase.client_key == data.client_key))).scalar_one_or_none()
    if prior is not None:
        return await case_detail(db, user, prior.id)
    day, branch_id, cashier_id = parse_batch(data.batch_key)
    _guard_batch(user, branch_id, cashier_id)
    pol = await policy(db, tenant_id)
    zone = await _zone(db, tenant_id)
    own = (await _cases_for(db, tenant_id, [(day, branch_id, cashier_id)])).get(data.batch_key, [])
    if await _uncovered(db, tenant_id, zone, day, branch_id, cashier_id, own) <= 0:
        raise ConflictError("The cash held in this batch is already explained: add a note to its case instead")
    c = await _open_case(db, user, pol, data, data.batch_key, zone, data.client_key, submit=data.submit)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="cash.case_opened",
                       entity_type="cash_case", entity_id=str(c.id), summary=f"Retained cash {c.reference}: {c.retained} ({REASON_LABELS[c.reason]})")
    await db.commit()
    return await case_detail(db, user, c.id)


def _guard_batch(user: User, branch_id, cashier_id) -> None:
    if not _in_scope(user, branch_id):
        raise ForbiddenError("This cash belongs to a branch you don't work in")
    if not sees_all(user) and cashier_id != user.id:
        raise ForbiddenError("You can only bank and explain the cash you collected yourself")


async def submit_case(db: AsyncSession, user: User, case_id: uuid.UUID) -> dict:
    c = await _case(db, user, case_id, lock=True)
    if c.review_status != "draft" or c.status != "open":
        raise ValidationError("Only a draft can be submitted")
    if c.prepared_by != user.id and not _admin(user):
        raise ForbiddenError("Only the person who prepared it can submit it")
    pol = await policy(db, c.tenant_id)
    if c.reason in (pol.evidence_reasons or []) and not c.evidence_key:
        raise ValidationError(f"Attach supporting evidence: it is required for \"{REASON_LABELS[c.reason]}\"")
    c.review_status = "pending_review" if c.needs_review else "approved"
    await _event(db, c, user, "submitted" if c.needs_review else "approved", None if c.needs_review else "Accepted without review: below the approval threshold")
    if c.review_status == "pending_review":
        await _notify_review(db, c)
    await _settle(db, c, await _zone(db, c.tenant_id), user)
    await db.commit()
    return await case_detail(db, user, c.id)


async def decide_case(db: AsyncSession, user: User, case_id: uuid.UUID, data) -> dict:
    if not may_review(user):
        raise ForbiddenError("You don't have permission to review retained cash")
    c = await _case(db, user, case_id, lock=True)
    if c.status != "open" or c.review_status != "pending_review":
        raise ValidationError("Only a case waiting for review can be decided")
    pol = await policy(db, c.tenant_id)
    if _self(pol, user, c):
        raise ForbiddenError(SELF_REVIEW)
    comment = (data.comment or "").strip() or None
    if data.action != "approve" and not comment:
        raise ValidationError("Add a comment explaining the decision")
    if data.action == "approve" and pol.approve_comment_above is not None and c.retained >= pol.approve_comment_above and not comment:
        raise ValidationError(f"Add a comment: approving {c.retained:,.2f} or more needs one")
    owner_needed = (pol.manager_limit is not None and c.retained > pol.manager_limit) or \
        (c.expected_date - c.business_date).days > (pol.max_retention_days or 0)
    if data.action == "approve" and owner_needed and not _admin(user):
        raise ForbiddenError("This amount or holding period is above the manager limit: the owner or an administrator must approve it")
    decision = {"approve": "approved", "reject": "rejected", "clarify": "clarification"}[data.action]
    c.review_status = decision
    c.decided_by, c.decided_at = user.id, datetime.now(UTC)
    db.add(CashCaseReview(tenant_id=c.tenant_id, case_id=c.id, reviewer_id=user.id, decision=decision, comments=comment, reviewed_at=datetime.now(UTC)))
    await _event(db, c, user, decision, comment)
    if decision in ("rejected", "clarification"):
        await _notify_returned(db, c, decision, comment)
    await _settle(db, c, await _zone(db, c.tenant_id), user)
    await record_audit(db, tenant_id=c.tenant_id, actor_user_id=user.id, actor_name=user.full_name, action=f"cash.case_{data.action}",
                       entity_type="cash_case", entity_id=str(c.id), summary=f"Retained cash {c.reference}: {decision}", changes=_json({"comment": comment}))
    await db.commit()
    return await case_detail(db, user, c.id)


async def respond_case(db: AsyncSession, user: User, case_id: uuid.UUID, data) -> dict:
    """A note, a new expected date or the answer to a rejection/clarification. The original explanation is never changed."""
    c = await _case(db, user, case_id, lock=True)
    if c.status != "open":
        raise ValidationError("This case is closed")
    if user.id not in (c.prepared_by, c.cashier_id) and not (may_review(user) or _admin(user)):
        raise ForbiddenError("Only the cashier, the preparer or a reviewer can add to this case")
    zone = await _zone(db, c.tenant_id)
    answering = c.review_status in ("rejected", "clarification")
    if data.expected_date is not None and data.expected_date != c.expected_date:
        if data.expected_date < _today(zone):
            raise ValidationError("The expected deposit date can't be earlier than today")
        await _event(db, c, user, "expected_date", data.comment, before=c.expected_date, after=data.expected_date)
        c.expected_date = data.expected_date
    else:
        await _event(db, c, user, "response" if answering else "note", data.comment)
    if data.resubmit and answering and user.id in (c.prepared_by, c.cashier_id):
        c.review_status = "pending_review"
        await _event(db, c, user, "submitted")
        await _notify_review(db, c)
    await db.commit()
    return await case_detail(db, user, c.id)


def _review_block(user: User, c: CashRetentionCase, pol: CashPolicy) -> str | None:
    """Why this person can't decide on the case (None: they can, or there is nothing to decide)."""
    if c.status != "open" or c.review_status != "pending_review":
        return None
    if not may_review(user):
        return "Waiting for a manager's review"
    if _self(pol, user, c):
        return SELF_REVIEW
    return None


async def _case_collections(db: AsyncSession, user: User, c: CashRetentionCase, zone: str) -> list[dict]:
    stmt, _, _ = await _base(db, user)
    rows = (await db.execute(stmt.where(*_batch_where(c.tenant_id, zone, c.business_date, c.branch_id, c.cashier_id, c.covers_from, c.covers_until))
                             .order_by(OrderPayment.paid_at))).all()
    people, places = await _names(db, c.tenant_id, {r.received_by for r in rows}, {r.branch_id for r in rows})
    return [_row(r, people, places) for r in rows]


async def batch_summary(db: AsyncSession, user: User, key: str) -> dict | None:
    """One batch's collected / deposited / held, from the same calculation as the batch rows, the dashboard and the reports."""
    day, branch_id, cashier_id = parse_batch(key)
    rows = await _batches(db, user, {"start": day, "end": day, "branch_id": branch_id, "cashier_id": cashier_id})
    return next((b for b in rows if b["key"] == key), None)


async def case_detail(db: AsyncSession, user: User, case_id: uuid.UUID) -> dict:
    c = await _case(db, user, case_id)
    batch = await batch_summary(db, user, _key_of(c))
    zone = await _zone(db, c.tenant_id)
    pol = await policy(db, c.tenant_id)
    totals = await _case_totals(db, c, zone)
    collected, banked, pending = totals
    events = (await db.execute(select(CashCaseEvent).where(CashCaseEvent.case_id == c.id).order_by(CashCaseEvent.created_at, CashCaseEvent.id))).scalars().all()
    reviews = (await db.execute(select(CashCaseReview).where(CashCaseReview.case_id == c.id).order_by(CashCaseReview.reviewed_at))).scalars().all()
    people, places = await _names(db, c.tenant_id, {c.cashier_id, c.prepared_by, c.reviewer_id, c.decided_by} | {r.reviewer_id for r in reviews}, {c.branch_id})
    deps = await _deposits_for_case(db, c, zone)
    regs = await _case_collections(db, user, c, zone)
    today = _today(zone)
    block = _review_block(user, c, pol)
    await db.commit()
    return {**_case_brief(c, totals, today, pol), "branch_id": c.branch_id, "branch": places.get(c.branch_id),
            "cashier_id": c.cashier_id, "cashier": people.get(c.cashier_id), "business_date": c.business_date, "collected": collected,
            "banked": banked, "pending": pending, "prepared_by": people.get(c.prepared_by), "reviewer_id": c.reviewer_id,
            "reviewer": people.get(c.reviewer_id), "decided_by": people.get(c.decided_by), "decided_at": c.decided_at,
            "created_at": c.created_at, "closed_at": c.closed_at, "age_days": (today - c.business_date).days,
            "covers_from": c.covers_from, "covers_until": c.covers_until,
            "evidence": {"name": c.evidence_name, "type": c.evidence_type} if c.evidence_key else None,
            "evidence_required": c.reason in (pol.evidence_reasons or []),
            "comment_required_from": pol.approve_comment_above,
            "events": [{"id": e.id, "kind": e.kind, "actor": e.actor_name, "comment": e.comment, "data": e.data, "at": e.created_at} for e in events],
            "reviews": [{"id": r.id, "reviewer": people.get(r.reviewer_id), "decision": r.decision, "comments": r.comments, "reviewed_at": r.reviewed_at} for r in reviews],
            "collections": regs, "deposits": deps, "review_blocked": block,
            "batch": {"key": _key_of(c), "collected": batch["collected"], "banked": batch["banked"], "pending": batch["pending"],
                      "outstanding": batch["outstanding"], "collections": batch["collections"], "cases": batch["cases"],
                      "unexplained": batch["unexplained"]} if batch else None,
            "can": {"review": c.status == "open" and c.review_status == "pending_review" and may_review(user) and not _self(pol, user, c),
                    "respond": c.status == "open" and (user.id in (c.prepared_by, c.cashier_id) or may_review(user)),
                    "submit": c.status == "open" and c.review_status == "draft" and (c.prepared_by == user.id or _admin(user))}}


async def _deposits_for_case(db: AsyncSession, c: CashRetentionCase, zone: str) -> list[dict]:
    payments = select(OrderPayment.id).where(*_batch_where(c.tenant_id, zone, c.business_date, c.branch_id, c.cashier_id, c.covers_from, c.covers_until))
    rows = (await db.execute(select(CashDeposit, func.sum(CashDepositAllocation.amount))
                             .join(CashDepositAllocation, CashDepositAllocation.deposit_id == CashDeposit.id)
                             .where(CashDepositAllocation.payment_id.in_(payments)).group_by(CashDeposit.id)
                             .order_by(CashDeposit.created_at))).all()
    return [{"id": d.id, "reference": d.reference, "deposit_date": d.deposit_date, "status": d.status, "amount": d.amount,
             "for_batch": Decimal(part), "bank_reference": d.bank_reference} for d, part in rows]


def _match(brief: dict, wanted: str | None) -> bool:
    """Status filter: "review:<status>", "progress:<progress>", "overdue", "open", "closed" (or a review status alone)."""
    if not wanted or wanted == "all":
        return True
    if wanted == "overdue":
        return brief["overdue"]
    if wanted in ("open", "closed", "reversed"):
        return brief["status"] == wanted
    kind, _, value = wanted.partition(":")
    if kind == "progress":
        return brief["deposit_progress"] == value and brief["status"] != "reversed"
    if kind == "review":
        return brief["review_status"] == value and brief["status"] == "open"
    return brief["review_status"] == wanted and brief["status"] == "open"


def _count_keys(brief: dict) -> list[str]:
    keys = ["all", brief["status"], f"progress:{brief['deposit_progress']}"]
    if brief["status"] == "open":
        keys.append(f"review:{brief['review_status']}")
    if brief["overdue"]:
        keys.append("overdue")
    return keys


async def cases(db: AsyncSession, user: User, filters: dict, offset: int, limit: int) -> dict:
    tenant_id = _tenant(user)
    pol = await policy(db, tenant_id)
    zone = await _zone(db, tenant_id)
    stmt = select(CashRetentionCase).where(CashRetentionCase.tenant_id == tenant_id)
    scope = branch_scope(user)
    if scope is not None:
        stmt = stmt.where(CashRetentionCase.branch_id.in_(scope))
    if not sees_all(user):
        stmt = stmt.where(or_(CashRetentionCase.cashier_id == user.id, CashRetentionCase.prepared_by == user.id, CashRetentionCase.reviewer_id == user.id))
    if filters.get("branch_id"):
        stmt = stmt.where(CashRetentionCase.branch_id == filters["branch_id"])
    if filters.get("cashier_id"):
        stmt = stmt.where(CashRetentionCase.cashier_id == filters["cashier_id"])
    if filters.get("reason"):
        stmt = stmt.where(CashRetentionCase.reason == filters["reason"])
    if filters.get("start"):
        stmt = stmt.where(CashRetentionCase.business_date >= filters["start"])
    if filters.get("end"):
        stmt = stmt.where(CashRetentionCase.business_date <= filters["end"])
    rows = (await db.execute(stmt.order_by(CashRetentionCase.business_date.desc(), CashRetentionCase.created_at.desc()))).scalars().all()
    today = _today(zone)
    out = []
    counts: dict[str, int] = defaultdict(int)
    people, places = await _names(db, tenant_id, {c.cashier_id for c in rows} | {c.reviewer_id for c in rows} | {c.prepared_by for c in rows},
                                  {c.branch_id for c in rows})
    for c in rows:
        totals = await _case_totals(db, c, zone)
        brief = _case_brief(c, totals, today, pol)
        for key in _count_keys(brief):
            counts[key] += 1
        if not _match(brief, filters.get("status")):
            continue
        out.append({**brief, "next_action": _next_action(user, c, brief, pol), "review_blocked": _review_block(user, c, pol),
                    "branch": places.get(c.branch_id), "cashier": people.get(c.cashier_id), "cashier_id": c.cashier_id,
                    "reviewer": people.get(c.reviewer_id), "reviewer_id": c.reviewer_id, "prepared_by": people.get(c.prepared_by),
                    "prepared_by_id": c.prepared_by, "business_date": c.business_date,
                    "collected": totals[0], "banked": totals[1], "age_days": (today - c.business_date).days, "created_at": c.created_at})
    await db.commit()
    return {"items": out[offset:offset + limit], "total": len(out), "counts": dict(counts)}


def _next_action(user: User, c: CashRetentionCase, brief: dict, pol: CashPolicy) -> str | None:
    """What should happen next on a case, for the person looking at it (None: nothing is waiting)."""
    mine = user.id in (c.cashier_id, c.prepared_by)
    if c.status != "open":
        return None
    if c.review_status == "draft":
        return "Submit for review" if mine else "Waiting for the preparer"
    if c.review_status in ("rejected", "clarification"):
        return "Answer the reviewer" if mine else "Waiting for the cashier"
    if c.review_status == "pending_review":
        if brief["escalated"] and c.reviewer_id is None:
            return "Assign an independent reviewer" if _admin(user) else "Escalated: waiting for the owner"
        return "Review" if may_review(user) and not _self(pol, user, c) else "Waiting for review"
    if brief["outstanding"] > 0:
        return "Deposit overdue cash" if brief["overdue"] else "Deposit by the expected date"
    return None


def pending_summary(rows: list[dict]) -> dict:
    """The one rule for "pending approval": open cases waiting on a review step (draft, pending review, clarification)."""
    waiting = [c for c in rows if c["status"] == "open" and c["review_status"] in ("draft", "pending_review", "clarification")]
    return {"count": len(waiting), "amount": sum((Decimal(c["outstanding"]) for c in waiting), ZERO)}


# ── Deposits ─────────────────────────────────────────────────────────────────

async def _cash_account(db: AsyncSession, tenant_id: uuid.UUID, account_id: uuid.UUID | None, kinds: tuple[str, ...], label: str) -> Account:
    if account_id is None:
        from app.modules.accounting.service.transaction import _posting_account
        account_id = await _posting_account(db, tenant_id, "1000", "Cash")
    acc = (await db.execute(select(Account).where(Account.id == account_id, Account.tenant_id == tenant_id))).scalar_one_or_none()
    if acc is None or not acc.is_active or cash_kinds.of(acc) not in kinds:
        raise ValidationError(f"Choose an active {label} account of this business")
    return acc


async def create_deposit(db: AsyncSession, user: User, data) -> dict:
    tenant_id = _tenant(user)
    if not may_deposit(user):
        raise ForbiddenError("You don't have permission to record deposits. Ask the owner for \"Bank own till cash\".")
    await ReportingRepository(db).lock_tenant(tenant_id)
    prior = (await db.execute(select(CashDeposit).where(CashDeposit.tenant_id == tenant_id, CashDeposit.client_key == data.client_key))).scalar_one_or_none()
    if prior is not None:
        return await deposit_detail(db, user, prior.id)  # the same submit again (double click, retry): nothing new is recorded
    pol = await policy(db, tenant_id)
    zone = await _zone(db, tenant_id)
    today = _today(zone)
    if data.deposit_date > today:
        raise ValidationError("The deposit date can't be in the future")
    bank = await _cash_account(db, tenant_id, data.bank_account_id, (cash_kinds.BANK, cash_kinds.MOBILE_MONEY), "bank or mobile-money")
    cash = await _cash_account(db, tenant_id, data.cash_account_id, (cash_kinds.CASH_IN_HAND,), "cash in hand")

    # The payments to bank, locked so no other deposit can take the same cash meanwhile.
    ids = set(data.payment_ids)
    for key in data.batch_keys:
        day, branch_id, cashier_id = parse_batch(key)
        stmt, _, _ = await _base(db, user, {"start": day, "end": day, "branch_id": branch_id, "cashier_id": cashier_id})
        ids |= {r.id for r in (await db.execute(stmt)).all() if (r.received_by == cashier_id and r.branch_id == branch_id)}
    if not ids:
        raise ValidationError("Choose the cash collections this deposit banks")
    await db.execute(select(OrderPayment.id).where(OrderPayment.tenant_id == tenant_id, OrderPayment.id.in_(ids)).with_for_update())
    stmt, _, _ = await _base(db, user)
    rows = (await db.execute(stmt.where(OrderPayment.id.in_(ids)).order_by(OrderPayment.paid_at, OrderPayment.id))).all()
    if len(rows) != len(ids):
        raise NotFoundError("A chosen collection isn't a cash payment you can deposit")
    branches = {r.branch_id for r in rows}
    if len(branches) != 1:
        raise ValidationError("A deposit banks the cash of one branch: choose collections from a single branch")
    branch_id = next(iter(branches))
    for r in rows:
        _guard_batch(user, r.branch_id, r.received_by)
    first_day = min(r.business_date for r in rows)
    if data.deposit_date < first_day:  # banking cash before it was taken would show the till short and the bank long on those days
        raise ValidationError(f"The deposit date ({data.deposit_date:%d %b %Y}) is before the cash was collected ({first_day:%d %b %Y})")
    available = sum((Decimal(r.collected) - Decimal(r.banked) - Decimal(r.pending) for r in rows), ZERO)
    amount = Decimal(data.amount).quantize(CENT)
    if amount > available:
        raise ValidationError(f"The deposit ({amount:,.2f}) is more than the cash still to bank in these collections ({available:,.2f})")

    # Which batches keep cash after this deposit, and whether they are explained.
    plan: list[tuple[Any, Decimal]] = []
    left = amount
    for r in rows:
        free = Decimal(r.collected) - Decimal(r.banked) - Decimal(r.pending)
        take = min(free, left)
        if take > 0:
            plan.append((r, take))
            left -= take
    taken = {r.id: take for r, take in plan}
    keys = {batch_key(r.business_date, r.branch_id, r.received_by) for r in rows}
    live = await _cases_for(db, tenant_id, [parse_batch(k) for k in keys])
    # Held cash no case explains (collected after the batch's last case was opened) and still held after this deposit needs a
    # new explanation: an earlier case never takes on new cash.
    remaining: dict[str, Decimal] = {}
    for key in keys:
        day, b, cashier = parse_batch(key)
        cutoff = live[key][-1].covers_until if live.get(key) else None
        batch_stmt, _, _ = await _base(db, user, {"start": day, "end": day, "branch_id": b, "cashier_id": cashier})
        left_over = ZERO
        for p in (await db.execute(batch_stmt)).all():
            if p.received_by != cashier or p.branch_id != b or (cutoff is not None and p.recorded_at <= cutoff):
                continue
            left_over += Decimal(p.collected) - Decimal(p.banked) - Decimal(p.pending) - taken.get(p.id, ZERO)
        remaining[key] = left_over
    unexplained = [k for k, rest in remaining.items() if rest > 0]
    if unexplained and data.retention is None:
        held = sum((remaining[k] for k in unexplained), ZERO)
        raise ValidationError(f"{held:,.2f} of this cash stays undeposited and is not explained yet: give the reason, an explanation, the expected deposit date and the reviewing manager")
    for key in unexplained:  # every check before anything is written
        day, b, cashier = parse_batch(key)
        await _check_retention(db, user, pol, data.retention, day, b, cashier, today, remaining[key])

    # The till handover a deposit banks, when Till Management is on. The routes check it belongs to this business (Undeposited
    # Funds itself never reads till data).
    handover_id = getattr(data, "handover_id", None)
    confirm_now = may_confirm(user) or not pol.confirm_deposits
    deposit = CashDeposit(tenant_id=tenant_id, reference=await _next_ref(db, CashDeposit, tenant_id, "DEP"), client_key=data.client_key,
                          branch_id=branch_id, deposit_date=data.deposit_date, cash_account_id=cash.id, bank_account_id=bank.id, amount=amount,
                          bank_reference=(data.bank_reference or "").strip() or None, notes=(data.notes or "").strip() or None,
                          status="pending", created_by=user.id, handover_id=handover_id,
                          created_at=datetime.now(UTC))  # the same clock as till sessions, which count the deposits made during a shift
    db.add(deposit)
    await db.flush()
    for r, take in plan:
        db.add(CashDepositAllocation(tenant_id=tenant_id, deposit_id=deposit.id, payment_id=r.id, amount=take))
    await db.flush()
    if confirm_now:
        await _post(db, user, deposit, bank, cash)
    # The cases whose cash this deposit banks get it in their history; their progress is recalculated.
    for key, own in live.items():
        for c in own:
            part = sum((t for r, t in plan if batch_key(r.business_date, r.branch_id, r.received_by) == key
                        and (c.covers_from is None or r.recorded_at > c.covers_from) and r.recorded_at <= c.covers_until), ZERO)
            if part > 0:
                await _event(db, c, user, "deposit", data.notes, deposit=deposit.reference, amount=part, status=deposit.status)
                await _settle(db, c, zone, user)
    for key in unexplained:
        await _open_case(db, user, pol, data.retention, key, zone, None, deposit=deposit)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="cash.deposit",
                       entity_type="cash_deposit", entity_id=str(deposit.id),
                       summary=f"Deposit {deposit.reference}: {amount:,.2f} to {bank.name} ({deposit.status})",
                       changes=_json({"amount": amount, "bank": bank.name, "allocations": [{"payment": r.reference, "amount": t} for r, t in plan]}))
    await db.commit()
    return await deposit_detail(db, user, deposit.id)


async def _post(db: AsyncSession, user: User, deposit: CashDeposit, bank: Account, cash: Account) -> None:
    """Confirm: the existing cash transfer journal, Dr bank / Cr cash on hand. Asset to asset: no revenue, no expense."""
    from app.modules.accounting.service.operations import journal
    txn = await journal(db, user, deposit.reference, deposit.deposit_date, f"Cash deposit {deposit.reference} to {bank.name}"
                        + (f" (bank ref {deposit.bank_reference})" if deposit.bank_reference else ""),
                        [(cash.id, "credit", deposit.amount), (bank.id, "debit", deposit.amount)], deposit.branch_id, "cash_transfer")
    deposit.status, deposit.transaction_id = "confirmed", txn.id
    deposit.confirmed_by, deposit.confirmed_at = user.id, datetime.now(UTC)
    await db.flush()


async def _deposit(db: AsyncSession, user: User, deposit_id: uuid.UUID, lock: bool = False) -> CashDeposit:
    stmt = select(CashDeposit).where(CashDeposit.id == deposit_id, CashDeposit.tenant_id == _tenant(user))
    d = (await db.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if d is None or not _in_scope(user, d.branch_id) or not (sees_all(user) or d.created_by == user.id):
        raise NotFoundError("Deposit not found")
    return d


async def _cases_of_deposit(db: AsyncSession, d: CashDeposit) -> list[CashRetentionCase]:
    """The cases whose cash (by coverage) this deposit banks."""
    zone = await _zone(db, d.tenant_id)
    paid = (await db.execute(select(_business_day(zone), OrderPayment.branch_id, OrderPayment.received_by, OrderPayment.created_at)
                             .join(CashDepositAllocation, CashDepositAllocation.payment_id == OrderPayment.id)
                             .where(CashDepositAllocation.deposit_id == d.id))).all()
    found = await _cases_for(db, d.tenant_id, list({(r[0], r[1], r[2]) for r in paid}))
    out: dict[uuid.UUID, CashRetentionCase] = {}
    for day, branch, cashier, at in paid:
        for c in found.get(batch_key(day, branch, cashier), []):
            if (c.covers_from is None or at > c.covers_from) and at <= c.covers_until:
                out[c.id] = c
    return list(out.values())


async def decide_deposit(db: AsyncSession, user: User, deposit_id: uuid.UUID, data) -> dict:
    if not may_confirm(user):
        raise ForbiddenError("Only finance (banking approval) can confirm, reject or reverse deposits")
    tenant_id = _tenant(user)
    await ReportingRepository(db).lock_tenant(tenant_id)
    d = await _deposit(db, user, deposit_id, lock=True)
    reason = (data.reason or "").strip()
    zone = await _zone(db, tenant_id)
    if data.action == "confirm":
        if d.status != "pending":
            raise ValidationError(f"This deposit is already {d.status}")
        await _post(db, user, d, await _cash_account(db, tenant_id, d.bank_account_id, (cash_kinds.BANK, cash_kinds.MOBILE_MONEY), "bank"),
                    await _cash_account(db, tenant_id, d.cash_account_id, (cash_kinds.CASH_IN_HAND,), "cash"))
    elif data.action == "reject":
        if d.status != "pending":
            raise ValidationError("Only a deposit waiting for confirmation can be rejected; reverse a confirmed one")
        if len(reason) < 5:
            raise ValidationError("Say why the deposit is rejected")
        d.status, d.decided_reason = "rejected", reason
    else:
        if d.status != "confirmed":
            raise ValidationError("Only a confirmed deposit can be reversed")
        if len(reason) < 5:
            raise ValidationError("Say why the deposit is reversed")
        from app.modules.accounting.service.transaction import reverse_journal
        original = await db.get(Transaction, d.transaction_id)
        ref = f" (bank ref {d.bank_reference})" if d.bank_reference else ""
        text_ = f"Reversal of {d.reference}{ref} — reason: {reason}"
        rev = await reverse_journal(db, tenant_id, user.id, original, reason, description=text_, line_text=text_)
        d.status, d.decided_reason, d.reversal_transaction_id = "reversed", reason, rev.id
        d.reversed_by, d.reversed_at = user.id, datetime.now(UTC)
    await db.flush()
    for c in await _cases_of_deposit(db, d):
        if data.action != "confirm":
            await _event(db, c, user, "deposit_reversed" if data.action == "reverse" else "deposit_rejected", reason, deposit=d.reference, amount=d.amount)
        await _settle(db, c, zone, user)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action=f"cash.deposit_{data.action}",
                       entity_type="cash_deposit", entity_id=str(d.id), summary=f"Deposit {d.reference} {d.status}", changes=_json({"reason": reason or None}))
    await db.commit()
    return await deposit_detail(db, user, d.id)


async def deposit_detail(db: AsyncSession, user: User, deposit_id: uuid.UUID) -> dict:
    d = await _deposit(db, user, deposit_id)
    rows = (await db.execute(select(CashDepositAllocation, OrderPayment, Order.order_number)
                             .join(OrderPayment, OrderPayment.id == CashDepositAllocation.payment_id)
                             .join(Order, Order.id == OrderPayment.order_id)
                             .where(CashDepositAllocation.deposit_id == d.id).order_by(OrderPayment.paid_at))).all()
    accounts = dict((await db.execute(select(Account.id, Account.name).where(Account.id.in_([d.bank_account_id, d.cash_account_id])))).all())
    people, places = await _names(db, d.tenant_id, {d.created_by, d.confirmed_by, d.reversed_by} | {p.received_by for _, p, _ in rows}, {d.branch_id})
    refs = dict((await db.execute(select(Transaction.id, Transaction.reference).where(
        Transaction.id.in_([i for i in (d.transaction_id, d.reversal_transaction_id) if i])))).all()) if d.transaction_id else {}
    cases_ = [{"id": c.id, "reference": c.reference, "status": c.status, "review_status": c.review_status} for c in await _cases_of_deposit(db, d)]
    await db.commit()
    return {"id": d.id, "reference": d.reference, "status": d.status, "branch_id": d.branch_id, "branch": places.get(d.branch_id),
            "deposit_date": d.deposit_date, "amount": d.amount, "bank_account_id": d.bank_account_id, "bank_account": accounts.get(d.bank_account_id),
            "cash_account": accounts.get(d.cash_account_id), "bank_reference": d.bank_reference, "notes": d.notes,
            "created_by": people.get(d.created_by), "created_at": d.created_at, "confirmed_by": people.get(d.confirmed_by),
            "confirmed_at": d.confirmed_at, "reversed_by": people.get(d.reversed_by), "reversed_at": d.reversed_at, "reason": d.decided_reason,
            "journal": refs.get(d.transaction_id), "reversal_journal": refs.get(d.reversal_transaction_id),
            "slip": {"name": d.slip_name, "type": d.slip_type} if d.slip_key else None, "cases": cases_,
            "allocations": [{"payment_id": p.id, "receipt": p.reference, "sale": number, "paid_at": p.paid_at, "cashier": people.get(p.received_by),
                             "amount": a.amount} for a, p, number in rows],
            "can": {"confirm": may_confirm(user) and d.status == "pending", "reject": may_confirm(user) and d.status == "pending",
                    "reverse": may_confirm(user) and d.status == "confirmed", "attach": d.status in ("pending", "confirmed")
                    and (d.created_by == user.id or may_confirm(user))}}


async def deposits(db: AsyncSession, user: User, filters: dict, offset: int, limit: int) -> dict:
    tenant_id = _tenant(user)
    stmt = select(CashDeposit).where(CashDeposit.tenant_id == tenant_id)
    scope = branch_scope(user)
    if scope is not None:
        stmt = stmt.where(CashDeposit.branch_id.in_(scope))
    if not sees_all(user):
        stmt = stmt.where(CashDeposit.created_by == user.id)
    for key, column in (("branch_id", CashDeposit.branch_id), ("status", CashDeposit.status)):
        if filters.get(key):
            stmt = stmt.where(column == filters[key])
    if filters.get("start"):
        stmt = stmt.where(CashDeposit.deposit_date >= filters["start"])
    if filters.get("end"):
        stmt = stmt.where(CashDeposit.deposit_date <= filters["end"])
    if filters.get("search"):
        like = f"%{filters['search'].strip()}%"
        stmt = stmt.where(or_(CashDeposit.reference.ilike(like), CashDeposit.bank_reference.ilike(like)))
    sub = stmt.subquery()
    total, amount = (await db.execute(select(func.count(), func.coalesce(func.sum(sub.c.amount), 0)).select_from(sub))).one()
    rows = (await db.execute(stmt.order_by(CashDeposit.deposit_date.desc(), CashDeposit.created_at.desc()).offset(offset).limit(limit))).scalars().all()
    accounts = dict((await db.execute(select(Account.id, Account.name).where(Account.id.in_({r.bank_account_id for r in rows})))).all()) if rows else {}
    people, places = await _names(db, tenant_id, {r.created_by for r in rows}, {r.branch_id for r in rows})
    await db.commit()
    return {"items": [{"id": r.id, "reference": r.reference, "status": r.status, "deposit_date": r.deposit_date, "amount": r.amount,
                       "branch": places.get(r.branch_id), "bank_account": accounts.get(r.bank_account_id), "bank_reference": r.bank_reference,
                       "created_by": people.get(r.created_by), "created_at": r.created_at, "slip": bool(r.slip_key)} for r in rows],
            "total": total, "summary": {"amount": Decimal(amount)}}


# ── Attachments ──────────────────────────────────────────────────────────────

def _kind(content: bytes) -> str:
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    raise ValidationError("Attach a PDF, PNG, JPEG or WebP file")


def _folder(tenant_id: uuid.UUID) -> Path:
    return Path(getattr(settings, "EXPENSE_RECEIPT_DIR", "uploads/receipts")).resolve().parent / "cash-control" / str(tenant_id)


async def _store(tenant_id: uuid.UUID, content: bytes) -> tuple[str, str]:
    if not content or len(content) > MAX_FILE:
        raise ValidationError("The file must be between 1 byte and 5 MB")
    kind = _kind(content)
    key = uuid.uuid4().hex
    folder = _folder(tenant_id)

    def write() -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / key).write_bytes(content)
    await asyncio.to_thread(write)
    return key, kind


async def attach_slip(db: AsyncSession, user: User, deposit_id: uuid.UUID, content: bytes, filename: str) -> dict:
    d = await _deposit(db, user, deposit_id, lock=True)
    if d.status not in ("pending", "confirmed") or not (d.created_by == user.id or may_confirm(user)):
        raise ForbiddenError("You can't attach a slip to this deposit")
    d.slip_key, d.slip_type = await _store(d.tenant_id, content)
    d.slip_name = Path(filename).name[:255] or "deposit-slip"
    await record_audit(db, tenant_id=d.tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="cash.deposit_slip",
                       entity_type="cash_deposit", entity_id=str(d.id), summary=f"Deposit slip attached to {d.reference}")
    await db.commit()
    return await deposit_detail(db, user, d.id)


async def attach_evidence(db: AsyncSession, user: User, case_id: uuid.UUID, content: bytes, filename: str) -> dict:
    c = await _case(db, user, case_id, lock=True)
    if c.status != "open" or user.id not in (c.prepared_by, c.cashier_id) and not _admin(user):
        raise ForbiddenError("You can't add evidence to this case")
    c.evidence_key, c.evidence_type = await _store(c.tenant_id, content)
    c.evidence_name = Path(filename).name[:255] or "evidence"
    await _event(db, c, user, "evidence", None, file=c.evidence_name)
    await db.commit()
    return await case_detail(db, user, c.id)


async def file_of(db: AsyncSession, user: User, kind: str, identity: uuid.UUID) -> tuple[Path, str, str]:
    if kind == "slip":
        d = await _deposit(db, user, identity)
        key, name, media = d.slip_key, d.slip_name, d.slip_type
        tenant_id = d.tenant_id
    else:
        c = await _case(db, user, identity)
        key, name, media = c.evidence_key, c.evidence_name, c.evidence_type
        tenant_id = c.tenant_id
    if not key:
        raise NotFoundError("Nothing is attached")
    path = _folder(tenant_id) / key
    if not await asyncio.to_thread(path.is_file):
        raise NotFoundError("The attached file is unavailable")
    return path, name, media


# ── Reconciliation ───────────────────────────────────────────────────────────

async def _outstanding(db: AsyncSession, user: User, branch_id: uuid.UUID | None, to: date | None = None) -> Decimal:
    stmt, _, _ = await _base(db, user, {"branch_id": branch_id, "end": to})
    sub = stmt.subquery()
    return Decimal((await db.execute(select(func.coalesce(func.sum(sub.c.collected - sub.c.banked), 0)))).scalar_one())


async def create_reconciliation(db: AsyncSession, user: User, data) -> dict:
    tenant_id = _tenant(user)
    if not (may_review(user) or may_confirm(user)):
        raise ForbiddenError("Only branch managers and finance can reconcile cash")
    await ReportingRepository(db).lock_tenant(tenant_id)
    prior = (await db.execute(select(CashReconciliation).where(CashReconciliation.tenant_id == tenant_id,
                                                               CashReconciliation.client_key == data.client_key))).scalar_one_or_none()
    if prior is not None:
        return (await reconciliations(db, user, {"id": prior.id}, 0, 1))["items"][0]
    from app.modules.accounting.service.workspace import resolve_branch
    branch_id = await resolve_branch(db, user, data.branch_id)
    zone = await _zone(db, tenant_id)
    if data.as_of > _today(zone):
        raise ValidationError("Reconcile a day that has started")
    cash = await _cash_account(db, tenant_id, data.cash_account_id, (cash_kinds.CASH_IN_HAND,), "cash in hand")
    balances = await ReportingRepository(db).balances(tenant_id, to_date=data.as_of, branch_id=branch_id)
    system = Decimal(balances.get(cash.id, {}).get("balance", ZERO)).quantize(CENT)
    counted = Decimal(data.counted).quantize(CENT)
    variance = counted - system
    explanation = (data.explanation or "").strip() or None
    if variance != 0 and (explanation is None or len(explanation) < 10):
        raise ValidationError(f"The count differs from the books by {variance:,.2f}: explain the difference (at least 10 characters)")
    deposited = Decimal((await db.execute(select(func.coalesce(func.sum(CashDeposit.amount), 0)).where(
        CashDeposit.tenant_id == tenant_id, CashDeposit.status == "confirmed", CashDeposit.deposit_date == data.as_of,
        CashDeposit.branch_id == branch_id if branch_id else true()))).scalar_one())
    row = CashReconciliation(tenant_id=tenant_id, reference=await _next_ref(db, CashReconciliation, tenant_id, "CRC"), client_key=data.client_key,
                             branch_id=branch_id, cash_account_id=cash.id, as_of=data.as_of, system_balance=system,
                             undeposited=await _outstanding(db, user, branch_id, data.as_of), deposits_confirmed=deposited, counted=counted,
                             variance=variance, deposit_reference=(data.deposit_reference or "").strip() or None, explanation=explanation,
                             status="submitted", prepared_by=user.id)
    db.add(row)
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="cash.reconciliation",
                       entity_type="cash_reconciliation", entity_id=str(row.id),
                       summary=f"Cash count {row.reference}: counted {counted:,.2f}, books {system:,.2f}, variance {variance:,.2f}")
    await db.commit()
    return (await reconciliations(db, user, {"id": row.id}, 0, 1))["items"][0]


async def review_reconciliation(db: AsyncSession, user: User, rec_id: uuid.UUID, data) -> dict:
    if not may_confirm(user):
        raise ForbiddenError("Only finance (banking approval) can sign off a cash reconciliation")
    tenant_id = _tenant(user)
    row = (await db.execute(select(CashReconciliation).where(CashReconciliation.id == rec_id, CashReconciliation.tenant_id == tenant_id)
                            .with_for_update())).scalar_one_or_none()
    if row is None or not _in_scope(user, row.branch_id):
        raise NotFoundError("Reconciliation not found")
    if row.status != "submitted":
        raise ValidationError(f"This reconciliation is already {row.status.replace('_', ' ')}")
    pol = await policy(db, tenant_id)
    if pol.independent_approval and row.prepared_by == user.id:
        raise ForbiddenError("Independent sign-off is required: someone other than the preparer must review it")
    if data.action == "return" and not (data.comment or "").strip():
        raise ValidationError("Say what needs to be checked again")
    row.status = "signed_off" if data.action == "sign_off" else "returned"
    row.reviewed_by, row.reviewed_at, row.review_comment = user.id, datetime.now(UTC), (data.comment or "").strip() or None
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action=f"cash.reconciliation_{data.action}",
                       entity_type="cash_reconciliation", entity_id=str(row.id), summary=f"Cash count {row.reference} {row.status.replace('_', ' ')}")
    await db.commit()
    return (await reconciliations(db, user, {"id": row.id}, 0, 1))["items"][0]


async def reconciliation_preview(db: AsyncSession, user: User, branch_id: uuid.UUID | None, as_of: date, cash_account_id: uuid.UUID | None) -> dict:
    """What the books say before the count is entered."""
    tenant_id = _tenant(user)
    from app.modules.accounting.service.workspace import resolve_branch
    branch_id = await resolve_branch(db, user, branch_id)
    cash = await _cash_account(db, tenant_id, cash_account_id, (cash_kinds.CASH_IN_HAND,), "cash in hand")
    balances = await ReportingRepository(db).balances(tenant_id, to_date=as_of, branch_id=branch_id)
    deposited = Decimal((await db.execute(select(func.coalesce(func.sum(CashDeposit.amount), 0)).where(
        CashDeposit.tenant_id == tenant_id, CashDeposit.status == "confirmed", CashDeposit.deposit_date == as_of,
        CashDeposit.branch_id == branch_id if branch_id else true()))).scalar_one())
    day_deposits = await deposits(db, user, {"start": as_of, "end": as_of, "branch_id": branch_id}, 0, 50)
    result = {"cash_account_id": cash.id, "cash_account": cash.name, "branch_id": branch_id,
              "system_balance": Decimal(balances.get(cash.id, {}).get("balance", ZERO)).quantize(CENT),
              "undeposited": await _outstanding(db, user, branch_id, as_of), "deposits_confirmed": deposited,
              "deposits": day_deposits["items"]}
    await db.commit()
    return result


async def reconciliations(db: AsyncSession, user: User, filters: dict, offset: int, limit: int) -> dict:
    tenant_id = _tenant(user)
    stmt = select(CashReconciliation).where(CashReconciliation.tenant_id == tenant_id)
    scope = branch_scope(user)
    if scope is not None:
        stmt = stmt.where(CashReconciliation.branch_id.in_(scope))
    if not sees_all(user):
        stmt = stmt.where(CashReconciliation.prepared_by == user.id)
    for key, column in (("id", CashReconciliation.id), ("branch_id", CashReconciliation.branch_id), ("status", CashReconciliation.status)):
        if filters.get(key):
            stmt = stmt.where(column == filters[key])
    if filters.get("start"):
        stmt = stmt.where(CashReconciliation.as_of >= filters["start"])
    if filters.get("end"):
        stmt = stmt.where(CashReconciliation.as_of <= filters["end"])
    if filters.get("variance"):
        stmt = stmt.where(CashReconciliation.variance != 0)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(CashReconciliation.as_of.desc(), CashReconciliation.created_at.desc()).offset(offset).limit(limit))).scalars().all()
    people, places = await _names(db, tenant_id, {r.prepared_by for r in rows} | {r.reviewed_by for r in rows}, {r.branch_id for r in rows})
    pol = await policy(db, tenant_id)
    return {"items": [{"id": r.id, "reference": r.reference, "branch_id": r.branch_id, "branch": places.get(r.branch_id), "as_of": r.as_of,
                       "system_balance": r.system_balance, "undeposited": r.undeposited, "deposits_confirmed": r.deposits_confirmed,
                       "counted": r.counted, "variance": r.variance, "deposit_reference": r.deposit_reference, "explanation": r.explanation,
                       "status": r.status, "prepared_by": people.get(r.prepared_by), "reviewed_by": people.get(r.reviewed_by),
                       "reviewed_at": r.reviewed_at, "review_comment": r.review_comment, "created_at": r.created_at,
                       "can_review": may_confirm(user) and r.status == "submitted" and not (pol.independent_approval and r.prepared_by == user.id)}
                      for r in rows], "total": total}


# ── Dashboard, inbox and reports ─────────────────────────────────────────────

def band_label(age: int, bands: list[int]) -> str:
    low = 0
    for top in bands:
        if age <= top:
            return f"{low}–{top} days" if low != top else f"{top} days"
        low = top + 1
    return f"Over {bands[-1]} days"


async def dashboard(db: AsyncSession, user: User, start: date, end: date) -> dict:
    tenant_id = _tenant(user)
    await notify_overdue(db, tenant_id)  # cheap and idempotent; the hourly background check covers people who don't open it
    zone = await _zone(db, tenant_id)
    pol = await policy(db, tenant_id)
    today = _today(zone)
    period = await _batches(db, user, {"start": start, "end": end})
    held = await _batches(db, user, {"open": True})
    case_rows = (await cases(db, user, {}, 0, 1000))["items"]
    live = [c for c in case_rows if c["status"] == "open"]
    dep = await deposits(db, user, {"start": today, "end": today}, 0, 100)
    recent = await deposits(db, user, {}, 0, 8)
    by_branch: dict = defaultdict(lambda: {"collected": ZERO, "banked": ZERO, "outstanding": ZERO})
    by_cashier: dict = defaultdict(lambda: {"collected": ZERO, "banked": ZERO, "outstanding": ZERO})
    for b in period:
        for bucket, key, name in ((by_branch, b["branch_id"], b["branch"]), (by_cashier, b["cashier_id"], b["cashier"])):
            bucket[key]["name"] = name or "Unassigned"
            bucket[key]["collected"] += b["collected"]
            bucket[key]["banked"] += b["banked"]
    for b in held:
        for bucket, key, name in ((by_branch, b["branch_id"], b["branch"]), (by_cashier, b["cashier_id"], b["cashier"])):
            bucket[key]["name"] = name or "Unassigned"
            bucket[key]["outstanding"] += b["outstanding"]
    pending = [c for c in live if c["review_status"] in ("draft", "pending_review", "clarification")]
    summary = pending_summary(case_rows)
    overdue = [c for c in live if c["overdue"]]
    result = {
        "period": {"start": start, "end": end}, "today": today, "tracking_from": pol.tracking_from, "can": capabilities(user),
        "kpis": {"collected": sum((b["collected"] for b in period), ZERO), "collections": sum(b["collections"] for b in period),
                 "undeposited": sum((b["outstanding"] for b in held), ZERO), "batches_held": len(held),
                 "pending_approval": summary["amount"], "pending_count": summary["count"],
                 "overdue": sum((c["outstanding"] for c in overdue), ZERO), "overdue_count": len(overdue),
                 "deposits_today": sum((d["amount"] for d in dep["items"] if d["status"] == "confirmed"), ZERO),
                 "deposits_today_count": len([d for d in dep["items"] if d["status"] == "confirmed"]),
                 "unexplained": sum((b["unexplained"] for b in held if b["needs_explanation"]), ZERO),
                 "unexplained_count": len([b for b in held if b["needs_explanation"]])},
        "by_branch": sorted(({"id": k, **v} for k, v in by_branch.items()), key=lambda r: -r["outstanding"]),
        "by_cashier": sorted(({"id": k, **v} for k, v in by_cashier.items()), key=lambda r: -r["outstanding"])[:12],
        "pending": pending[:8], "overdue": sorted(overdue, key=lambda c: c["expected_date"])[:8],
        "upcoming": sorted((c for c in live if not c["overdue"] and c["outstanding"] > 0), key=lambda c: c["expected_date"])[:8],
        "unexplained": [b for b in held if b["needs_explanation"]][:8],
        "recent_deposits": recent["items"], "recent_batches": period[:8],
        "activity": await _activity(db, user, recent["items"]),
    }
    result["kpis"]["banked"] = sum((b["banked"] for b in period), ZERO)
    await db.commit()
    return result


async def _activity(db: AsyncSession, user: User, recent_deposits: list[dict]) -> list[dict]:
    """The latest collections, deposits, review decisions and cash counts this person may see, newest first."""
    tenant_id = _tenant(user)
    feed: list[dict] = []
    for c in (await collections(db, user, {}, 0, 6))["items"]:
        feed.append({"kind": "collection", "at": c["paid_at"], "title": f"Cash sale {c['sale']}", "who": c["cashier"], "branch": c["branch"],
                     "amount": c["collected"], "ref": None})
    for d in recent_deposits[:6]:
        feed.append({"kind": "deposit", "at": d["created_at"], "title": f"Deposit {d['reference']} to {d['bank_account'] or 'bank'}",
                     "who": d["created_by"], "branch": d["branch"], "amount": d["amount"], "status": d["status"], "ref": d["id"]})
    visible = (await cases(db, user, {}, 0, 5000))["items"]
    ids = [c["id"] for c in visible]
    if ids:
        refs = {c["id"]: c for c in visible}
        events = (await db.execute(select(CashCaseEvent).where(CashCaseEvent.tenant_id == tenant_id, CashCaseEvent.case_id.in_(ids),
                                                                CashCaseEvent.kind.in_(("approved", "rejected", "clarification")))
                                   .order_by(CashCaseEvent.created_at.desc()).limit(6))).scalars().all()
        for e in events:
            c = refs[e.case_id]
            feed.append({"kind": "decision", "at": e.created_at, "title": f"{c['reference']} {'clarification requested' if e.kind == 'clarification' else e.kind}",
                         "who": e.actor_name or "Automatic", "branch": c["branch"], "amount": c["retained"], "status": e.kind, "ref": c["id"]})
    for d in (await deposits(db, user, {"status": "reversed"}, 0, 4))["items"]:
        row = await db.get(CashDeposit, d["id"])
        ref = f" (bank ref {row.bank_reference})" if row.bank_reference else ""
        feed.append({"kind": "reversal", "at": row.reversed_at or d["created_at"], "title": f"Reversal of {d['reference']}{ref}",
                     "who": (await _names(db, tenant_id, {row.reversed_by}, set()))[0].get(row.reversed_by), "branch": d["branch"],
                     "amount": d["amount"], "status": "reversed", "detail": row.decided_reason, "ref": d["id"]})
    for r_ in ((await reconciliations(db, user, {}, 0, 4))["items"] if settings.FEATURE_TILL_MANAGEMENT else []):
        feed.append({"kind": "reconciliation", "at": r_["created_at"], "title": f"Cash count {r_['reference']}", "who": r_["prepared_by"],
                     "branch": r_["branch"], "amount": r_["variance"], "status": r_["status"], "ref": None})
    feed.sort(key=lambda x: x["at"], reverse=True)
    return feed[:12]


async def collection_detail(db: AsyncSession, user: User, payment_id: uuid.UUID) -> dict:
    """One cash collection: its sale, what has banked it and the retention case of its batch."""
    stmt, zone, pol = await _base(db, user)
    row = (await db.execute(stmt.where(OrderPayment.id == payment_id))).first()
    if row is None:
        raise NotFoundError("Cash collection not found")
    people, places = await _names(db, user.tenant_id, {row.received_by}, {row.branch_id})
    item = _row(row, people, places)
    allocations = (await db.execute(select(CashDepositAllocation.amount, CashDeposit).join(CashDeposit, CashDeposit.id == CashDepositAllocation.deposit_id)
                                    .where(CashDepositAllocation.payment_id == payment_id).order_by(CashDeposit.created_at))).all()
    own = (await _cases_for(db, user.tenant_id, [(row.business_date, row.branch_id, row.received_by)])).get(item["batch"], [])
    case_row = next((c for c in own if (c.covers_from is None or row.recorded_at > c.covers_from) and row.recorded_at <= c.covers_until), None)
    today = _today(zone)
    totals = await _case_totals(db, case_row, zone) if case_row else None
    await db.commit()
    return {**item, "deposits": [{"id": d.id, "reference": d.reference, "deposit_date": d.deposit_date, "status": d.status, "amount": amount,
                                  "bank_reference": d.bank_reference} for amount, d in allocations],
            "case": _case_brief(case_row, totals, today, pol) if case_row else None}


async def inbox(db: AsyncSession, user: User) -> dict:
    case_rows = (await cases(db, user, {}, 0, 1000))["items"]
    pol = await policy(db, _tenant(user))
    me = user.id
    open_ = [c for c in case_rows if c["status"] == "open"]
    to_review = [c for c in open_ if c["review_status"] == "pending_review" and may_review(user)
                 and not (pol.independent_approval and me in (c["cashier_id"], c["prepared_by_id"]))]
    mine = [c for c in open_ if c["review_status"] in ("rejected", "clarification", "draft") and me in (c["cashier_id"], c["prepared_by_id"])]
    deps = (await deposits(db, user, {"status": "pending"}, 0, 100))["items"] if may_confirm(user) else []
    recs = (await reconciliations(db, user, {"status": "submitted"}, 0, 100))["items"] if may_confirm(user) and settings.FEATURE_TILL_MANAGEMENT else []
    await db.commit()
    await db.commit()
    return {"review": to_review, "mine": mine, "deposits": deps, "reconciliations": recs, "can": capabilities(user),
            "tills": [], "my_tills": [], "acknowledgements": [], "pending": pending_summary(case_rows),
            "waiting": len(to_review) + len(mine) + len(deps) + len(recs)}


async def report(db: AsyncSession, user: User, kind: str, filters: dict) -> dict:
    tenant_id = _tenant(user)
    zone = await _zone(db, tenant_id)
    pol = await policy(db, tenant_id)
    bands = list(pol.aging_bands or [1, 3, 7, 14])
    today = _today(zone)
    if kind == "aging":
        rows = []
        scope = {k: filters.get(k) for k in ("start", "end", "branch_id", "cashier_id")}
        for c in (await cases(db, user, scope, 0, 100000))["items"]:
            if c["status"] != "open" and filters.get("status") not in ("all", "closed", "progress:deposited"):
                continue
            row = {"batch": f"{c['id']}", "case": c["reference"], "case_id": c["id"], "business_date": c["business_date"], "branch": c["branch"],
                   "cashier": c["cashier"], "collected": c["retained"], "banked": c["deposited"], "outstanding": c["outstanding"],
                   "reason": c["reason_label"], "reason_code": c["reason"], "explanation": c["explanation"], "expected_date": c["expected_date"],
                   "age_days": c["age_days"], "band": band_label(c["age_days"], bands), "status": c["status"], "review_status": c["review_status"],
                   "deposit_progress": c["deposit_progress"], "overdue": c["overdue"], "escalated": c["escalated"]}
            if filters.get("status") and not _match(c, filters["status"]):
                continue
            rows.append(row)
        if not filters.get("status") or filters["status"] == "unexplained":
            for b in await _batches(db, user, scope):
                if b["unexplained"] <= 0:
                    continue
                rows.append({"batch": b["key"], "case": None, "case_id": None, "business_date": b["business_date"], "branch": b["branch"],
                             "cashier": b["cashier"], "collected": b["unexplained"], "banked": ZERO, "outstanding": b["unexplained"],
                             "reason": "Not explained", "reason_code": "none", "explanation": None, "expected_date": None, "age_days": b["age_days"],
                             "band": band_label(b["age_days"], bands), "status": "unexplained" if b["needs_explanation"] else "held",
                             "review_status": None, "deposit_progress": "held", "overdue": False, "escalated": False})
        rows = [r for r in rows if (not filters.get("reason") or r["reason_code"] == filters["reason"]) and (not filters.get("band") or r["band"] == filters["band"])]
        rows.sort(key=lambda r: (-r["age_days"], r["branch"] or ""))
        last = await _last_actions(db, tenant_id, [r["case_id"] for r in rows if r["case_id"]])
        for r in rows:
            r["last_action"] = last.get(r["case_id"])
        summary_band: dict = defaultdict(lambda: ZERO)
        summary_reason: dict = defaultdict(lambda: ZERO)
        for r in rows:
            summary_band[r["band"]] += r["outstanding"]
            summary_reason[r["reason"]] += r["outstanding"]
        labels = [band_label(0, bands)] + [band_label(b + 1, bands) for b in bands]
        result = {"rows": rows, "bands": [{"band": b, "outstanding": summary_band.get(b, ZERO)} for b in dict.fromkeys(labels)],
                  "reasons": [{"reason": k, "outstanding": v} for k, v in sorted(summary_reason.items(), key=lambda kv: -kv[1])],
                  "total": sum((r["outstanding"] for r in rows), ZERO), "overdue": sum((r["outstanding"] for r in rows if r["overdue"]), ZERO)}
    elif kind == "deposits":
        result = await deposits(db, user, filters, 0, 1000)
    elif kind == "approvals":
        case_ids = [c["id"] for c in (await cases(db, user, filters, 0, 5000))["items"]]
        events = (await db.execute(select(CashCaseEvent, CashRetentionCase.reference).join(CashRetentionCase, CashRetentionCase.id == CashCaseEvent.case_id)
                                   .where(CashCaseEvent.case_id.in_(case_ids), CashCaseEvent.kind.in_(("approved", "rejected", "clarification", "submitted")))
                                   .order_by(CashCaseEvent.created_at.desc()).limit(1000))).all() if case_ids else []
        result = {"rows": [{"case": ref, "case_id": e.case_id, "decision": e.kind, "by": e.actor_name or "Automatic", "comment": e.comment, "at": e.created_at}
                           for e, ref in events]}
    elif kind in ("branches", "cashiers"):
        group = "branch" if kind == "branches" else "cashier"
        acc: dict = defaultdict(lambda: {"collected": ZERO, "banked": ZERO, "outstanding": ZERO, "overdue": ZERO, "batches": 0, "unexplained": 0})
        for b in await _batches(db, user, {k: filters.get(k) for k in ("start", "end", "branch_id", "cashier_id")}):
            r = acc[b[f"{group}_id"]]
            r["name"] = b[group] or "Unassigned"
            r["collected"] += b["collected"]
            r["banked"] += b["banked"]
            r["outstanding"] += b["outstanding"]
            r["batches"] += 1
            r["unexplained"] += int(b["needs_explanation"])
            if b["case"] and b["case"]["overdue"]:
                r["overdue"] += b["outstanding"]
        if kind == "branches":
            recs = (await reconciliations(db, user, {}, 0, 500))["items"]
            for r in recs:
                if r["branch_id"] in acc and "last_count" not in acc[r["branch_id"]]:
                    acc[r["branch_id"]]["last_count"] = r["as_of"]
                    acc[r["branch_id"]]["last_variance"] = r["variance"]
        result = {"rows": sorted(({"id": k, **v} for k, v in acc.items()), key=lambda r: -r["outstanding"])}
    elif kind == "reconciliations":
        result = await reconciliations(db, user, {**filters, "variance": filters.get("variance")}, 0, 1000)
    else:
        raise ValidationError("Unknown report")
    await db.commit()
    return {"kind": kind, "today": today, "aging_bands": bands, **result}


async def _last_actions(db: AsyncSession, tenant_id: uuid.UUID, case_ids: list) -> dict:
    if not case_ids:
        return {}
    latest = (select(CashCaseEvent.case_id, func.max(CashCaseEvent.created_at).label("at")).where(CashCaseEvent.case_id.in_(case_ids))
              .group_by(CashCaseEvent.case_id).subquery())
    rows = (await db.execute(select(CashCaseEvent).join(latest, and_(latest.c.case_id == CashCaseEvent.case_id, latest.c.at == CashCaseEvent.created_at)))).scalars().all()
    return {e.case_id: {"kind": e.kind, "by": e.actor_name, "at": e.created_at} for e in rows}


async def options(db: AsyncSession, user: User) -> dict:
    """Pickers for the screens: accounts to deposit into, branches, cashiers seen in the register."""
    tenant_id = _tenant(user)
    accounts = (await db.execute(select(Account).where(Account.tenant_id == tenant_id, Account.is_active.is_(True), Account.type == "Assets",
                                                       Account.code.like("10%")).order_by(Account.code))).scalars().all()
    scope = branch_scope(user)
    branch_rows = (await db.execute(select(Branch.id, Branch.name).where(Branch.tenant_id == tenant_id, Branch.status == "active",
                                                                       Branch.id.in_(scope) if scope is not None else true()).order_by(Branch.name))).all()
    stmt, _, _ = await _base(db, user)
    sub = stmt.subquery()
    cashier_ids = {r[0] for r in (await db.execute(select(sub.c.received_by).distinct())).all() if r[0]}
    people, _ = await _names(db, tenant_id, cashier_ids, set())
    pol = await policy(db, tenant_id)
    await db.commit()
    return {"deposit_accounts": [{"id": a.id, "name": f"{a.code} {a.name}", "kind": cash_kinds.of(a)} for a in accounts
                                 if cash_kinds.of(a) in (cash_kinds.BANK, cash_kinds.MOBILE_MONEY)],
            "cash_accounts": [{"id": a.id, "name": f"{a.code} {a.name}"} for a in accounts if cash_kinds.of(a) == cash_kinds.CASH_IN_HAND],
            "branches": [{"id": b, "name": n} for b, n in branch_rows],
            "cashiers": sorted(({"id": k, "name": v} for k, v in people.items()), key=lambda p: p["name"]),
            "reasons": [{"value": k, "label": v} for k, v in REASON_LABELS.items()], "policy": _policy_view(pol), "can": capabilities(user),
            "me": user.id}


def default_period(zone_today: date) -> tuple[date, date]:
    return zone_today - timedelta(days=29), zone_today
