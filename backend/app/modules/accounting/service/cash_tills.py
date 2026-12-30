"""Till Management: cashier sessions and cash changing hands, on top of the books that already exist.

Nothing here posts to the ledger or keeps a second cash balance. Physical cash is Cash on Hand; a till session explains who
held which part of it, and when:

  expected cash = opening float
                + the cashier's cash sales in the branch during the session        (sales_order_payments, method cash)
                - their cash refunds                                                (approved returns refunded in cash)
                - expenses they paid in cash                                        (approved cash expenses; Expenses posts them)
                - cash they took to the bank                                        (Undeposited Funds deposits they recorded)
                + cash given to the till and acknowledged                           (CashMovement float_in)
                - cash taken out of the till during the shift                       (CashMovement drop)

Closing records the count and the variance (counted - expected). A variance is explained and, from the policy's threshold,
reviewed by a manager; it is never adjusted to match the count. Correcting the books for a real shortage is an authorised
journal in Accounting.

A handover at close moves the counted cash to a person or a place (the safe); the receiver acknowledges what they got. A
deposit can name the handover it banks, which keeps the chain: sales -> session -> close -> handover -> deposit / retained cash.
"""
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.accounting.models.cash_control import CashDeposit, CashMovement, CashTillSession
from app.modules.accounting.models.expense import Expense
from app.modules.accounting.repository.reporting import ReportingRepository
from app.modules.accounting.service.cash_control import (
    ZERO,
    _admin,
    _collected,
    _in_scope,
    _json,
    _names,
    _next_ref,
    _tenant,
    _zone,
    branch_scope,
    may_deposit,
    may_review,
    policy,
    sees_all,
)
from app.modules.audit.service import record_audit
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_payment import OrderPayment
from app.modules.sales.models.return_ import Return
from app.modules.tenants.models import Branch, User

CENT = Decimal("0.01")
KINDS = {"float_in": "Cash given to the till", "drop": "Cash taken out of the till", "handover": "Handover at close"}


def _now() -> datetime:
    return datetime.now(UTC)


def _d(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT)


# ── What a session holds ─────────────────────────────────────────────────────

async def figures(db: AsyncSession, s: CashTillSession) -> dict:
    """The parts of a session's expected cash, from the records that already exist (live while open, up to the close after)."""
    start, end = s.opened_at, s.closed_at or _now()
    t = s.tenant_id
    branch = (lambda col: col == s.branch_id) if s.branch_id else (lambda col: col.is_(None))
    sales = (await db.execute(select(func.coalesce(func.sum(_collected()), 0), func.count()).where(
        OrderPayment.tenant_id == t, func.lower(OrderPayment.payment_method) == "cash", OrderPayment.received_by == s.cashier_id,
        branch(OrderPayment.branch_id), OrderPayment.created_at >= start, OrderPayment.created_at <= end))).one()
    refunds = (await db.execute(select(func.coalesce(func.sum(func.coalesce(Return.base_refund_amount, Return.refund_amount) - Return.insurance_refund_amount), 0), func.count())
                                .select_from(Return).join(Order, Order.id == Return.order_id).where(
        Return.tenant_id == t, Return.refund_method == "cash", Return.status == "Approved", Return.processed_by == s.cashier_id,
        branch(Order.branch_id), Return.created_at >= start, Return.created_at <= end))).one()
    paid_when = func.coalesce(Expense.paid_at, Expense.created_at)
    expenses = (await db.execute(select(func.coalesce(func.sum(func.coalesce(Expense.base_amount, Expense.amount)), 0), func.count()).where(
        Expense.tenant_id == t, func.lower(Expense.payment_method) == "cash", Expense.status == "Approved", Expense.on_credit.is_(False),
        Expense.reversed_at.is_(None), Expense.created_by == s.cashier_id, branch(Expense.branch_id), paid_when >= start, paid_when <= end))).one()
    deposits = (await db.execute(select(func.coalesce(func.sum(CashDeposit.amount), 0), func.count()).where(
        CashDeposit.tenant_id == t, CashDeposit.created_by == s.cashier_id, CashDeposit.status.in_(("pending", "confirmed")),
        CashDeposit.created_at >= start, CashDeposit.created_at <= end))).one()
    moves = (await db.execute(select(CashMovement).where(CashMovement.session_id == s.id).order_by(CashMovement.created_at))).scalars().all()
    float_in = sum((_d(m.acknowledged_amount) for m in moves if m.kind == "float_in" and m.ack_status != "pending"), ZERO)
    float_pending = sum((_d(m.amount) for m in moves if m.kind == "float_in" and m.ack_status == "pending"), ZERO)
    drops = sum((_d(m.amount) for m in moves if m.kind == "drop"), ZERO)
    opening = _d(s.opening_float)
    expected = opening + _d(sales[0]) - _d(refunds[0]) - _d(expenses[0]) - _d(deposits[0]) + float_in - drops
    return {"opening_float": opening, "cash_sales": _d(sales[0]), "cash_sales_count": sales[1], "cash_refunds": _d(refunds[0]),
            "cash_refunds_count": refunds[1], "cash_expenses": _d(expenses[0]), "cash_expenses_count": expenses[1],
            "deposits": _d(deposits[0]), "deposits_count": deposits[1], "cash_in": float_in, "cash_in_pending": float_pending,
            "drops": drops, "expected": expected}


# ── Who ──────────────────────────────────────────────────────────────────────

def _may_run(user: User, s: CashTillSession) -> bool:
    """The cashier runs their own till; a manager may act on any till in their branches."""
    return s.cashier_id == user.id or (may_review(user) and _in_scope(user, s.branch_id))


async def _session(db: AsyncSession, user: User, session_id: uuid.UUID, lock: bool = False) -> CashTillSession:
    stmt = select(CashTillSession).where(CashTillSession.id == session_id, CashTillSession.tenant_id == _tenant(user))
    s = (await db.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if s is None or not _in_scope(user, s.branch_id) or not (sees_all(user) or s.cashier_id == user.id):
        raise NotFoundError("Till session not found")
    return s


async def _branch_of(db: AsyncSession, user: User, requested: uuid.UUID | None, cashier: User) -> uuid.UUID | None:
    branch_id = requested or cashier.branch_id or user.branch_id
    if branch_id is None:
        scope = branch_scope(cashier) or branch_scope(user)
        if scope and len(scope) == 1:
            branch_id = next(iter(scope))
    if branch_id is None:
        raise ValidationError("Choose the branch of this till")
    if (await db.get(Branch, branch_id)) is None or not _in_scope(user, branch_id) or not _in_scope(cashier, branch_id):
        raise ForbiddenError("The till must be in a branch both you and the cashier work in")
    return branch_id


# ── Open, move, close ────────────────────────────────────────────────────────

async def open_session(db: AsyncSession, user: User, data) -> dict:
    tenant_id = _tenant(user)
    await ReportingRepository(db).lock_tenant(tenant_id)
    prior = (await db.execute(select(CashTillSession).where(CashTillSession.tenant_id == tenant_id, CashTillSession.client_key == data.client_key))).scalar_one_or_none()
    if prior is not None:
        return await session_detail(db, user, prior.id)
    cashier_id = data.cashier_id or user.id
    if cashier_id == user.id:
        if not may_deposit(user):
            raise ForbiddenError("You don't have permission to run a till. Ask the owner for \"Bank own till cash\".")
    elif not may_review(user):
        raise ForbiddenError("Only a manager can open a till for someone else")
    cashier = await db.get(User, cashier_id)
    if cashier is None or cashier.tenant_id != tenant_id or not cashier.is_active:
        raise NotFoundError("Cashier not found")
    branch_id = await _branch_of(db, user, data.branch_id, cashier)
    label = data.till_label.strip()
    if (await db.execute(select(CashTillSession.id).where(CashTillSession.tenant_id == tenant_id, CashTillSession.cashier_id == cashier_id,
                                                         CashTillSession.status == "open"))).first():
        raise ConflictError(f"{cashier.full_name} already has an open till: close it before opening another")
    if (await db.execute(select(CashTillSession.id).where(CashTillSession.tenant_id == tenant_id, CashTillSession.branch_id == branch_id,
                                                         CashTillSession.status == "open", func.lower(CashTillSession.till_label) == label.lower()))).first():
        raise ConflictError(f"{label} is already open in this branch")
    s = CashTillSession(tenant_id=tenant_id, reference=await _next_ref(db, CashTillSession, tenant_id, "TILL"), client_key=data.client_key,
                        branch_id=branch_id, till_label=label, cashier_id=cashier_id, opened_by=user.id, opened_at=_now(),
                        opening_float=_d(data.opening_float), status="open", review_status="none")
    db.add(s)
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="cash.till_open", entity_type="cash_till",
                       entity_id=str(s.id), summary=f"Till {s.reference} ({label}) opened for {cashier.full_name} with {s.opening_float:,.2f}")
    await db.commit()
    return await session_detail(db, user, s.id)


def _counterparty(m: CashMovement, s: CashTillSession | None) -> uuid.UUID | None:
    """Who confirms a movement: the side that did not record it."""
    if m.kind == "float_in":
        return s.cashier_id if s and m.created_by != s.cashier_id else m.from_user_id
    return m.to_user_id


async def record_movement(db: AsyncSession, user: User, session_id: uuid.UUID, data) -> dict:
    """Cash given to the till (float_in) or taken out during the shift (drop)."""
    tenant_id = _tenant(user)
    await ReportingRepository(db).lock_tenant(tenant_id)
    prior = (await db.execute(select(CashMovement).where(CashMovement.tenant_id == tenant_id, CashMovement.client_key == data.client_key))).scalar_one_or_none()
    if prior is not None:
        return await session_detail(db, user, prior.session_id)
    s = await _session(db, user, session_id, lock=True)
    if s.status != "open":
        raise ValidationError("This till is closed")
    if not _may_run(user, s):
        raise ForbiddenError("Only the cashier or a manager of this branch can move cash in this till")
    amount = _d(data.amount)
    if data.kind == "drop":
        held = (await figures(db, s))["expected"]
        if amount > held:
            raise ValidationError(f"The till should hold {held:,.2f}: you can't take out {amount:,.2f}")
        if not data.to_user_id and not (data.to_location or "").strip():
            raise ValidationError("Say who receives the cash or where it goes (for example the safe)")
    other = data.from_user_id if data.kind == "float_in" else data.to_user_id
    if other is not None:
        person = await db.get(User, other)
        if person is None or person.tenant_id != tenant_id or not person.is_active:
            raise NotFoundError("That person is not in this business")
    if data.kind == "float_in" and other is None and user.id == s.cashier_id:
        raise ValidationError("Say who gave the cash to the till")
    m = CashMovement(tenant_id=tenant_id, reference=await _next_ref(db, CashMovement, tenant_id, "MOV"), client_key=data.client_key, session_id=s.id,
                     branch_id=s.branch_id, kind=data.kind, amount=amount,
                     from_user_id=(other or user.id) if data.kind == "float_in" else s.cashier_id,
                     to_user_id=s.cashier_id if data.kind == "float_in" else data.to_user_id,
                     to_location=None if data.kind == "float_in" else ((data.to_location or "").strip() or None),
                     reason=data.reason.strip(), created_by=user.id, ack_status="pending", created_at=_now())
    db.add(m)
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action=f"cash.{data.kind}", entity_type="cash_movement",
                       entity_id=str(m.id), summary=f"{KINDS[data.kind]} {m.reference}: {amount:,.2f} ({s.reference})", changes=_json({"reason": m.reason}))
    await db.commit()
    return await session_detail(db, user, s.id)


async def acknowledge(db: AsyncSession, user: User, movement_id: uuid.UUID, data) -> dict:
    """The receiving side confirms what it got. A different amount is recorded as disputed (with a note); never changed."""
    tenant_id = _tenant(user)
    m = (await db.execute(select(CashMovement).where(CashMovement.id == movement_id, CashMovement.tenant_id == tenant_id).with_for_update())).scalar_one_or_none()
    if m is None or not _in_scope(user, m.branch_id):
        raise NotFoundError("Cash movement not found")
    if m.ack_status != "pending":
        raise ValidationError("This cash has already been acknowledged")
    s = await db.get(CashTillSession, m.session_id) if m.session_id else None
    party = _counterparty(m, s)
    allowed = user.id == party or (party is None and may_review(user) and user.id != m.created_by)
    if not allowed:
        raise ForbiddenError("Only the person receiving this cash can acknowledge it" if party else "A manager other than the sender must confirm cash put in the safe")
    received = _d(data.amount)
    note = (data.note or "").strip() or None
    if received != _d(m.amount) and (note is None or len(note) < 5):
        raise ValidationError(f"You received {received:,.2f}, not {_d(m.amount):,.2f}: explain the difference")
    m.ack_status = "acknowledged" if received == _d(m.amount) else "disputed"
    m.acknowledged_by, m.acknowledged_at, m.acknowledged_amount, m.ack_note = user.id, _now(), received, note
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="cash.acknowledge", entity_type="cash_movement",
                       entity_id=str(m.id), summary=f"{m.reference} {m.ack_status}: {received:,.2f} of {_d(m.amount):,.2f}", changes=_json({"note": note}))
    await db.commit()
    return await movement_view(db, user, m.id)


async def close_session(db: AsyncSession, user: User, session_id: uuid.UUID, data) -> dict:
    tenant_id = _tenant(user)
    await ReportingRepository(db).lock_tenant(tenant_id)
    s = await _session(db, user, session_id, lock=True)
    if s.status != "open":
        return await session_detail(db, user, s.id)  # a repeated close (double click, retry) changes nothing
    if not _may_run(user, s):
        raise ForbiddenError("Only the cashier or a manager of this branch can close this till")
    pol = await policy(db, tenant_id)
    parts = await figures(db, s)
    counted = _d(data.counted)
    variance = counted - parts["expected"]
    reason = (data.variance_reason or "").strip() or None
    if variance != 0 and (reason is None or len(reason) < 10):
        raise ValidationError(f"The count is {'over' if variance > 0 else 'short'} by {abs(variance):,.2f}: explain the difference (at least 10 characters)")
    handover = data.handover
    if handover is not None:
        if _d(handover.amount) > counted:
            raise ValidationError("You can't hand over more than you counted")
        if not handover.to_user_id and not (handover.to_location or "").strip():
            raise ValidationError("Say who receives the cash or where it goes")
        if handover.to_user_id == s.cashier_id:
            raise ValidationError("Hand the cash to someone else, or to a place such as the safe")
    s.status, s.closed_at, s.closed_by = "closed", _now(), user.id
    s.expected_cash, s.counted_cash, s.variance, s.variance_reason = parts["expected"], counted, variance, reason
    s.summary = _json(parts)
    threshold = pol.till_variance_threshold or ZERO
    s.review_status = "pending_review" if variance != 0 and abs(variance) >= threshold else "none"
    if handover is not None and _d(handover.amount) > 0:
        db.add(CashMovement(tenant_id=tenant_id, reference=await _next_ref(db, CashMovement, tenant_id, "MOV"), session_id=s.id, branch_id=s.branch_id,
                            kind="handover", amount=_d(handover.amount), from_user_id=s.cashier_id, to_user_id=handover.to_user_id,
                            to_location=(handover.to_location or "").strip() or None, reason=(handover.note or "").strip() or "Cash handed over at close",
                            created_by=user.id, ack_status="pending", created_at=_now()))
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="cash.till_close", entity_type="cash_till",
                       entity_id=str(s.id), summary=f"Till {s.reference} closed: expected {parts['expected']:,.2f}, counted {counted:,.2f}, variance {variance:,.2f}",
                       changes=_json({"figures": parts, "reason": reason}))
    await db.commit()
    return await session_detail(db, user, s.id)


async def review_session(db: AsyncSession, user: User, session_id: uuid.UUID, data) -> dict:
    """A manager decides on a closing difference (approve, reject, ask for clarification); the cashier answers with respond."""
    s = await _session(db, user, session_id, lock=True)
    if s.review_status != "pending_review":
        raise ValidationError("This till's closing is not waiting for review")
    if not may_review(user) or not _in_scope(user, s.branch_id):
        raise ForbiddenError("You don't have permission to review till closings")
    pol = await policy(db, s.tenant_id)
    if pol.independent_approval and user.id in (s.cashier_id, s.closed_by):
        raise ForbiddenError("You can't approve a till you ran or closed. Another manager must review it.")
    comment = (data.comment or "").strip() or None
    if data.action != "approve" and not comment:
        raise ValidationError("Add a comment explaining the decision")
    s.review_status = {"approve": "approved", "reject": "rejected", "clarify": "clarification"}[data.action]
    s.reviewed_by, s.reviewed_at, s.review_comment = user.id, _now(), comment
    await record_audit(db, tenant_id=s.tenant_id, actor_user_id=user.id, actor_name=user.full_name, action=f"cash.till_{data.action}", entity_type="cash_till",
                       entity_id=str(s.id), summary=f"Till {s.reference} closing {s.review_status}", changes=_json({"comment": comment, "variance": s.variance}))
    await db.commit()
    return await session_detail(db, user, s.id)


async def respond_session(db: AsyncSession, user: User, session_id: uuid.UUID, data) -> dict:
    s = await _session(db, user, session_id, lock=True)
    if s.review_status not in ("rejected", "clarification"):
        raise ValidationError("Nothing is waiting for your answer on this till")
    if user.id not in (s.cashier_id, s.closed_by):
        raise ForbiddenError("Only the cashier who closed this till can answer")
    s.variance_reason = f"{s.variance_reason or ''}\n\nAnswer ({_now():%d %b %H:%M}): {data.comment.strip()}".strip()
    s.review_status = "pending_review"
    await record_audit(db, tenant_id=s.tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="cash.till_respond", entity_type="cash_till",
                       entity_id=str(s.id), summary=f"Till {s.reference}: cashier answered the review", changes=_json({"comment": data.comment}))
    await db.commit()
    return await session_detail(db, user, s.id)


# ── Reading ──────────────────────────────────────────────────────────────────

def _move_view(m: CashMovement, people: dict, s: CashTillSession | None, user: User | None = None) -> dict:
    party = _counterparty(m, s)
    can_ack = bool(user) and m.ack_status == "pending" and (user.id == party or (party is None and may_review(user) and user.id != m.created_by))
    return {"id": m.id, "reference": m.reference, "kind": m.kind, "kind_label": KINDS.get(m.kind, m.kind), "amount": m.amount, "session_id": m.session_id,
            "from": people.get(m.from_user_id), "from_user_id": m.from_user_id, "to": people.get(m.to_user_id) or m.to_location,
            "to_user_id": m.to_user_id, "to_location": m.to_location, "reason": m.reason, "created_by": people.get(m.created_by), "created_at": m.created_at,
            "ack_status": m.ack_status, "acknowledged_by": people.get(m.acknowledged_by), "acknowledged_at": m.acknowledged_at,
            "acknowledged_amount": m.acknowledged_amount, "ack_note": m.ack_note,
            "difference": (_d(m.acknowledged_amount) - _d(m.amount)) if m.acknowledged_amount is not None else None,
            "waiting_for": people.get(party) if party else ("A manager" if m.ack_status == "pending" else None), "can_acknowledge": can_ack}


async def movement_view(db: AsyncSession, user: User, movement_id: uuid.UUID) -> dict:
    m = (await db.execute(select(CashMovement).where(CashMovement.id == movement_id, CashMovement.tenant_id == _tenant(user)))).scalar_one()
    s = await db.get(CashTillSession, m.session_id) if m.session_id else None
    people, _ = await _names(db, m.tenant_id, {m.from_user_id, m.to_user_id, m.created_by, m.acknowledged_by, s.cashier_id if s else None}, set())
    return _move_view(m, people, s, user)


def _session_row(s: CashTillSession, parts: dict, people: dict, places: dict) -> dict:
    expected = parts["expected"] if s.status == "open" else _d(s.expected_cash)
    return {"id": s.id, "reference": s.reference, "till": s.till_label, "branch_id": s.branch_id, "branch": places.get(s.branch_id),
            "cashier_id": s.cashier_id, "cashier": people.get(s.cashier_id), "opened_at": s.opened_at, "opened_by": people.get(s.opened_by),
            "opening_float": s.opening_float, "status": s.status, "closed_at": s.closed_at, "closed_by": people.get(s.closed_by),
            "expected": expected, "counted": s.counted_cash, "variance": s.variance, "variance_reason": s.variance_reason,
            "review_status": s.review_status, "reviewed_by": people.get(s.reviewed_by), "reviewed_at": s.reviewed_at, "review_comment": s.review_comment,
            "figures": parts}


async def sessions(db: AsyncSession, user: User, filters: dict, offset: int, limit: int) -> dict:
    tenant_id = _tenant(user)
    stmt = select(CashTillSession).where(CashTillSession.tenant_id == tenant_id)
    scope = branch_scope(user)
    if scope is not None:
        stmt = stmt.where(CashTillSession.branch_id.in_(scope))
    if not sees_all(user):
        stmt = stmt.where(CashTillSession.cashier_id == user.id)
    for key, col in (("branch_id", CashTillSession.branch_id), ("cashier_id", CashTillSession.cashier_id), ("status", CashTillSession.status)):
        if filters.get(key):
            stmt = stmt.where(col == filters[key])
    if filters.get("review"):
        stmt = stmt.where(CashTillSession.review_status == filters["review"])
    if filters.get("variance"):
        stmt = stmt.where(CashTillSession.variance != 0)
    zone = await _zone(db, tenant_id)
    opened_day = func.date(func.timezone(zone, CashTillSession.opened_at))  # the business day in the business's time zone, not UTC
    if filters.get("start"):
        stmt = stmt.where(opened_day >= filters["start"])
    if filters.get("end"):
        stmt = stmt.where(opened_day <= filters["end"])
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(CashTillSession.status.desc(), CashTillSession.opened_at.desc()).offset(offset).limit(limit))).scalars().all()
    people, places = await _names(db, tenant_id, {u for s in rows for u in (s.cashier_id, s.opened_by, s.closed_by, s.reviewed_by)}, {s.branch_id for s in rows})
    out = [_session_row(s, await figures(db, s) if s.status == "open" else (s.summary or {}), people, places) for s in rows]
    await db.commit()
    return {"items": out, "total": total}


async def session_detail(db: AsyncSession, user: User, session_id: uuid.UUID) -> dict:
    s = await _session(db, user, session_id)
    parts = await figures(db, s)
    moves = (await db.execute(select(CashMovement).where(CashMovement.session_id == s.id).order_by(CashMovement.created_at))).scalars().all()
    people, places = await _names(db, s.tenant_id, {s.cashier_id, s.opened_by, s.closed_by, s.reviewed_by}
                                  | {u for m in moves for u in (m.from_user_id, m.to_user_id, m.created_by, m.acknowledged_by)}, {s.branch_id})
    start, end = s.opened_at, s.closed_at or _now()
    payments = (await db.execute(select(OrderPayment.id, OrderPayment.reference, Order.order_number, OrderPayment.created_at, _collected().label("amount"))
                                 .join(Order, Order.id == OrderPayment.order_id).where(
        OrderPayment.tenant_id == s.tenant_id, func.lower(OrderPayment.payment_method) == "cash", OrderPayment.received_by == s.cashier_id,
        OrderPayment.branch_id == s.branch_id if s.branch_id else OrderPayment.branch_id.is_(None),
        OrderPayment.created_at >= start, OrderPayment.created_at <= end).order_by(OrderPayment.created_at))).all()
    handover_ids = [m.id for m in moves if m.kind == "handover"]
    banked = (await db.execute(select(CashDeposit.id, CashDeposit.reference, CashDeposit.amount, CashDeposit.status, CashDeposit.handover_id)
                               .where(CashDeposit.handover_id.in_(handover_ids)))).all() if handover_ids else []
    pol = await policy(db, s.tenant_id)
    blocked = None
    if s.review_status == "pending_review":
        if not may_review(user):
            blocked = "Waiting for a manager's review"
        elif pol.independent_approval and user.id in (s.cashier_id, s.closed_by):
            blocked = "You can't approve a till you ran or closed. Another manager must review it."
    row = _session_row(s, parts if s.status == "open" else (s.summary or parts), people, places)
    await db.commit()
    return {**row, "live": parts, "movements": [_move_view(m, people, s, user) for m in moves],
            "sales": [{"id": p.id, "receipt": p.reference, "sale": p.order_number, "at": p.created_at, "amount": p.amount} for p in payments],
            "payment_ids": [p.id for p in payments], "deposits_from_handover": [{"id": d.id, "reference": d.reference, "amount": d.amount, "status": d.status,
                                                                                "handover_id": d.handover_id} for d in banked],
            "review_blocked": blocked,
            "can": {"move": s.status == "open" and _may_run(user, s), "close": s.status == "open" and _may_run(user, s),
                    "review": s.review_status == "pending_review" and may_review(user) and _in_scope(user, s.branch_id)
                    and not (pol.independent_approval and user.id in (s.cashier_id, s.closed_by)),
                    "respond": s.review_status in ("rejected", "clarification") and user.id in (s.cashier_id, s.closed_by)}}


async def movements(db: AsyncSession, user: User, filters: dict, offset: int, limit: int) -> dict:
    tenant_id = _tenant(user)
    stmt = select(CashMovement).where(CashMovement.tenant_id == tenant_id)
    scope = branch_scope(user)
    if scope is not None:
        stmt = stmt.where(CashMovement.branch_id.in_(scope))
    if not sees_all(user):
        stmt = stmt.where(or_(CashMovement.from_user_id == user.id, CashMovement.to_user_id == user.id, CashMovement.created_by == user.id))
    for key, col in (("kind", CashMovement.kind), ("ack_status", CashMovement.ack_status), ("branch_id", CashMovement.branch_id)):
        if filters.get(key):
            stmt = stmt.where(col == filters[key])
    zone = await _zone(db, tenant_id)
    moved_day = func.date(func.timezone(zone, CashMovement.created_at))
    if filters.get("start"):
        stmt = stmt.where(moved_day >= filters["start"])
    if filters.get("end"):
        stmt = stmt.where(moved_day <= filters["end"])
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(CashMovement.created_at.desc()).offset(offset).limit(limit))).scalars().all()
    sess = {s.id: s for s in (await db.execute(select(CashTillSession).where(CashTillSession.id.in_({m.session_id for m in rows if m.session_id})))).scalars()} if rows else {}
    people, places = await _names(db, tenant_id, {u for m in rows for u in (m.from_user_id, m.to_user_id, m.created_by, m.acknowledged_by)}
                                  | {s.cashier_id for s in sess.values()}, {m.branch_id for m in rows})
    items = [{**_move_view(m, people, sess.get(m.session_id), user), "branch": places.get(m.branch_id),
              "till": sess[m.session_id].till_label if m.session_id in sess else None,
              "session_reference": sess[m.session_id].reference if m.session_id in sess else None} for m in rows]
    if filters.get("waiting_for_me"):
        items = [i for i in items if i["can_acknowledge"]]
    await db.commit()
    return {"items": items, "total": total}


async def till_overview(db: AsyncSession, user: User) -> dict:
    """Open tills and the cash in them, closings waiting for review, recent differences and cash waiting to be acknowledged."""
    from app.modules.accounting.service.cash_control import _today, capabilities
    open_ = (await sessions(db, user, {"status": "open"}, 0, 200))["items"]
    review = (await sessions(db, user, {"review": "pending_review"}, 0, 50))["items"]
    zone = await _zone(db, _tenant(user))
    today = _today(zone)
    variances = (await sessions(db, user, {"status": "closed", "variance": True, "start": date(today.year, today.month, 1)}, 0, 50))["items"]
    waiting = (await movements(db, user, {"ack_status": "pending"}, 0, 200))["items"]
    return {"can": capabilities(user), "open": open_, "review": review, "variances": variances, "handovers_pending": waiting,
            "kpis": {"open_tills": len(open_), "cash_in_tills": sum((_d(s["expected"]) for s in open_), ZERO),
                     "cash_sales_open": sum((_d(s["figures"].get("cash_sales")) for s in open_), ZERO),
                     "pending_closures": len(review), "variance_total": sum((_d(s["variance"]) for s in variances), ZERO),
                     "variances": len(variances), "pending_handovers": len(waiting),
                     "pending_handover_amount": sum((_d(m["amount"]) for m in waiting), ZERO)}}


async def till_options(db: AsyncSession, user: User) -> dict:
    """Who can run a till or receive cash in the branches this person works in, and the till names already used."""
    tenant_id = _tenant(user)
    scope = branch_scope(user)
    people = (await db.execute(select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True)).order_by(User.full_name))).scalars().all()
    def works_in(p: User) -> bool:  # unrestricted people, or people sharing at least one branch with this person
        ids = p.branch_ids if p.branch_ids is not None else ([p.branch_id] if p.branch_id else None)
        return scope is None or ids is None or any(uuid.UUID(str(i)) in scope for i in ids)
    visible = [p for p in people if works_in(p)]
    labels = (await db.execute(select(CashTillSession.till_label, CashTillSession.branch_id).where(CashTillSession.tenant_id == tenant_id)
                               .distinct().limit(200))).all()
    await db.commit()
    return {"people": [{"id": p.id, "name": p.full_name, "email": p.email, "branch_ids": p.branch_ids or ([str(p.branch_id)] if p.branch_id else None)} for p in visible],
            "till_labels": sorted({lbl for lbl, _ in labels}), "me": user.id, "can_open_for_others": may_review(user) or _admin(user)}


async def handover_payments(db: AsyncSession, user: User, movement_id: uuid.UUID) -> dict:
    """The cash sales a handover carried, for a deposit that banks it."""
    m = (await db.execute(select(CashMovement).where(CashMovement.id == movement_id, CashMovement.tenant_id == _tenant(user)))).scalar_one_or_none()
    if m is None or m.kind != "handover" or not _in_scope(user, m.branch_id):
        raise NotFoundError("Handover not found")
    detail = await session_detail(db, user, m.session_id)
    from app.modules.accounting.service.cash_control import _base
    available = ZERO
    open_ids = []
    if detail["payment_ids"]:
        stmt, _, _ = await _base(db, user)
        for r in (await db.execute(stmt.where(OrderPayment.id.in_(detail["payment_ids"])))).all():
            free = Decimal(r.collected) - Decimal(r.banked) - Decimal(r.pending)
            if free > 0:
                available += free
                open_ids.append(r.id)
    await db.commit()
    return {"handover_id": m.id, "reference": m.reference, "amount": m.amount, "payment_ids": open_ids, "available": available,
            "session": detail["reference"], "till": detail["till"], "cashier": detail["cashier"], "branch_id": detail["branch_id"]}


async def check_handover(db: AsyncSession, user: User, handover_id: uuid.UUID | None) -> uuid.UUID | None:
    """A deposit naming a handover: it must be a handover of this business in a branch the depositor works in."""
    if handover_id is None:
        return None
    m = (await db.execute(select(CashMovement).where(CashMovement.id == handover_id, CashMovement.tenant_id == _tenant(user)))).scalar_one_or_none()
    if m is None or m.kind != "handover" or not _in_scope(user, m.branch_id):
        raise NotFoundError("Handover not found")
    return m.id


async def inbox_extras(db: AsyncSession, user: User) -> dict:
    """Till work waiting for this person, added to the Undeposited Funds inbox only when Till Management is on."""
    pol = await policy(db, _tenant(user))
    tills = [t for t in (await sessions(db, user, {"review": "pending_review"}, 0, 100))["items"]
             if may_review(user) and not (pol.independent_approval and user.id == t["cashier_id"])]
    my_tills = [t for t in (await sessions(db, user, {"status": "closed"}, 0, 200))["items"]
                if t["review_status"] in ("rejected", "clarification") and t["cashier_id"] == user.id]
    acks = (await movements(db, user, {"ack_status": "pending", "waiting_for_me": True}, 0, 200))["items"]
    return {"tills": tills, "my_tills": my_tills, "acknowledgements": acks}


async def report(db: AsyncSession, user: User, kind: str, filters: dict) -> dict:
    """Till reports (Till sessions, Till closing variances, Cash handover history)."""
    scope = {k: filters.get(k) for k in ("start", "end", "branch_id", "cashier_id")}
    if kind == "handovers":
        return {"kind": kind, **await movements(db, user, {k: filters.get(k) for k in ("start", "end", "branch_id")}, 0, 5000)}
    if kind == "till_variances":
        scope.update(status="closed", variance=True)
    return {"kind": kind, **await sessions(db, user, scope, 0, 5000)}
