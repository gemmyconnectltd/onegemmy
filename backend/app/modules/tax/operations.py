"""Tax periods (obligations), payments, adjustments and returns.

- A period's figures always come from the ledger (tax charged less tax claimable over its dates, including approved
  adjustments, which post their own journals), plus any opening balance, less the payments allocated to it.
- Payments and adjustments post through the ordinary journal engine (post_journal): the accounting period lock applies, the
  same client reference never posts twice, and a reversal posts a reversing journal.
- Nothing is ever marked paid without a payment record, and a period does not close while it owes money, has no filed return,
  or has unresolved reconciliation differences.
"""
from __future__ import annotations

import calendar
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.tax.accounts import PURPOSES, SETTLEMENT, account_code
from app.modules.tax.models import (
    TAX_TYPE_LABELS,
    TaxAdjustment,
    TaxLedgerEntry,
    TaxPaymentAllocation,
    TaxPaymentRecord,
    TaxPeriod,
    TaxReconciliation,
    TaxRegistration,
    TaxReturn,
    TaxReturnLine,
)

ZERO = Decimal(0)
CENT = Decimal("0.01")
METHOD_ACCOUNTS = {"cash": ("1000", "Cash"), "bank_transfer": ("1010", "Bank"), "mobile_money": ("1020", "Mobile Money")}


def _d(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(CENT)


async def _next_ref(db: AsyncSession, model, tenant_id: uuid.UUID, prefix: str) -> str:
    n = (await db.execute(select(func.count()).select_from(model).where(model.tenant_id == tenant_id))).scalar_one()
    return f"{prefix}-{n + 1:05d}"


async def _settings(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    from app.modules.tax.models import TaxProfile
    p = (await db.execute(select(TaxProfile.settings).where(TaxProfile.tenant_id == tenant_id))).scalar_one_or_none()
    return p or {}


# ── Periods ────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _bounds(day: date, frequency: str) -> tuple[date, date]:
    if frequency == "monthly":
        start = day.replace(day=1)
        return start, start.replace(day=calendar.monthrange(start.year, start.month)[1])
    if frequency == "quarterly":
        q = (day.month - 1) // 3
        start = date(day.year, q * 3 + 1, 1)
        end_month = q * 3 + 3
        return start, date(day.year, end_month, calendar.monthrange(day.year, end_month)[1])
    if frequency == "annual":
        return date(day.year, 1, 1), date(day.year, 12, 31)
    raise ValidationError("Filing frequency must be monthly, quarterly or annual")


async def generate_periods(db: AsyncSession, tenant_id: uuid.UUID, through: date | None = None) -> int:
    """Create the obligations every registration's filing calendar implies, up to the period containing `through` (today).
    Idempotent; at most the last 36 periods of a registration."""
    through = through or datetime.now(UTC).date()
    created = 0
    regs = (await db.execute(select(TaxRegistration).where(TaxRegistration.tenant_id == tenant_id, TaxRegistration.status == "active",
                                                           TaxRegistration.filing_frequency.isnot(None)))).scalars().all()
    for reg in regs:
        end_limit = min(through, reg.effective_to) if reg.effective_to else through
        starts: list[date] = []
        day = _bounds(end_limit, reg.filing_frequency)[0]
        while day >= _bounds(reg.effective_from, reg.filing_frequency)[0] and len(starts) < 36:
            starts.append(day)
            day = _bounds(day - timedelta(days=1), reg.filing_frequency)[0]
        existing = set((await db.execute(select(TaxPeriod.start_date).where(TaxPeriod.tenant_id == tenant_id, TaxPeriod.tax_type == reg.tax_type))).scalars())
        for start in starts:
            if start in existing:
                continue
            _, end = _bounds(start, reg.filing_frequency)
            db.add(TaxPeriod(tenant_id=tenant_id, tax_type=reg.tax_type, frequency=reg.filing_frequency, start_date=start, end_date=end,
                             filing_due=end + timedelta(days=reg.filing_due_days) if reg.filing_due_days is not None else None,
                             payment_due=end + timedelta(days=reg.payment_due_days) if reg.payment_due_days is not None else None,
                             status="open"))
            created += 1
    await db.flush()
    return created


def _types(tax_type: str) -> tuple[str, ...]:
    return ("rssb_employee", "rssb_employer") if tax_type in ("rssb_employee", "rssb_employer", "rssb") else (tax_type,)


async def accrued(db: AsyncSession, tenant_id: uuid.UUID, tax_type: str, start: date, end: date, branch_id: uuid.UUID | None = None) -> dict:
    """Tax charged (output) and claimable (recoverable input) in the ledger over the dates."""
    cond = [TaxLedgerEntry.tenant_id == tenant_id, TaxLedgerEntry.tax_type.in_(_types(tax_type)), TaxLedgerEntry.transaction_date >= start,
            TaxLedgerEntry.transaction_date <= end]
    if branch_id:
        cond.append(TaxLedgerEntry.branch_id == branch_id)
    rows = (await db.execute(select(TaxLedgerEntry.direction, TaxLedgerEntry.recoverable, func.sum(TaxLedgerEntry.tax_amount),
                                    func.sum(TaxLedgerEntry.taxable_amount)).where(*cond)
                             .group_by(TaxLedgerEntry.direction, TaxLedgerEntry.recoverable))).all()
    output = input_ = non_recoverable = taxable = ZERO
    for direction, recoverable, tax, base in rows:
        if direction == "output":
            output += _d(tax)
            taxable += _d(base)
        elif recoverable is False:
            non_recoverable += _d(tax)
        else:
            input_ += _d(tax)
    return {"output": output, "input": input_, "non_recoverable": non_recoverable, "taxable": taxable, "net": output - input_}


async def period_figures(db: AsyncSession, period: TaxPeriod) -> dict:
    acc = await accrued(db, period.tenant_id, period.tax_type, period.start_date, period.end_date)
    paid = _d((await db.execute(select(func.sum(TaxPaymentAllocation.amount)).join(TaxPaymentRecord, TaxPaymentRecord.id == TaxPaymentAllocation.payment_id)
                                 .where(TaxPaymentAllocation.period_id == period.id, TaxPaymentRecord.status == "posted"))).scalar())
    due = _d(period.opening_balance) + acc["net"]
    ret = (await db.execute(select(TaxReturn).where(TaxReturn.period_id == period.id))).scalar_one_or_none()
    return {"output": acc["output"], "input": acc["input"], "non_recoverable": acc["non_recoverable"], "taxable": acc["taxable"],
            "opening_balance": _d(period.opening_balance), "amount_due": due, "paid": paid, "outstanding": due - paid,
            "return": {"id": ret.id, "reference": ret.reference, "status": ret.status, "net_tax": ret.net_tax} if ret else None}


def derive_status(period: TaxPeriod, figures: dict) -> str:
    if period.status == "closed":
        return "closed"
    ret = figures["return"]
    due, paid = figures["amount_due"], figures["paid"]
    if due > 0 and paid >= due:
        return "paid"
    if paid > 0:
        return "partially_paid"
    if ret and ret["status"] in ("filed", "paid", "closed"):
        return "filed"
    if ret and ret["status"] in ("under_review", "approved"):
        return "under_review"
    return "open"


async def period_dict(db: AsyncSession, period: TaxPeriod, today: date | None = None) -> dict:
    today = today or datetime.now(UTC).date()
    f = await period_figures(db, period)
    status = derive_status(period, f)
    if period.status != status:
        period.status = status
    overdue = status not in ("paid", "closed") and f["outstanding"] > 0 and period.payment_due is not None and period.payment_due < today
    filing_overdue = (f["return"] is None or f["return"]["status"] in ("draft", "under_review", "approved")) and period.filing_due is not None \
        and period.filing_due < today and status != "closed"
    return {"id": period.id, "tax_type": period.tax_type, "tax_type_label": TAX_TYPE_LABELS.get(period.tax_type, period.tax_type),
            "frequency": period.frequency, "start_date": period.start_date, "end_date": period.end_date, "label": _label(period),
            "filing_due": period.filing_due, "payment_due": period.payment_due, "status": status, "notes": period.notes,
            "overdue": overdue, "filing_overdue": filing_overdue, **{k: v for k, v in f.items()}}


def _label(p: TaxPeriod) -> str:
    if p.frequency == "monthly":
        return p.start_date.strftime("%b %Y")
    if p.frequency == "quarterly":
        return f"Q{(p.start_date.month - 1) // 3 + 1} {p.start_date.year}"
    return str(p.start_date.year)


async def get_period(db: AsyncSession, tenant_id: uuid.UUID, period_id: uuid.UUID, lock: bool = False) -> TaxPeriod:
    q = select(TaxPeriod).where(TaxPeriod.id == period_id, TaxPeriod.tenant_id == tenant_id)
    p = (await db.execute(q.with_for_update() if lock else q)).scalar_one_or_none()
    if p is None:
        raise NotFoundError("Tax period not found")
    return p


async def create_period(db: AsyncSession, tenant_id: uuid.UUID, user, data) -> TaxPeriod:
    start, end = _bounds(data.start_date, data.frequency)
    if (await db.execute(select(TaxPeriod.id).where(TaxPeriod.tenant_id == tenant_id, TaxPeriod.tax_type == data.tax_type, TaxPeriod.start_date == start))).first():
        raise ConflictError("That period already exists")
    p = TaxPeriod(tenant_id=tenant_id, tax_type=data.tax_type, frequency=data.frequency, start_date=start, end_date=end, filing_due=data.filing_due,
                  payment_due=data.payment_due, opening_balance=data.opening_balance or 0, notes=data.notes, status="open")
    db.add(p)
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.period.create", entity_type="tax_period",
                       entity_id=str(p.id), summary=f"Added {TAX_TYPE_LABELS.get(p.tax_type, p.tax_type)} period {_label(p)}")
    return p


async def create_common_periods(db: AsyncSession, tenant_id: uuid.UUID, user, data) -> dict:
    """Every period of one calendar year for each tax chosen. A period that already exists, or overlaps one of the same tax
    (e.g. a quarter where months are already open), is skipped, so running it twice changes nothing. No deadline is invented:
    due days not given are taken from that tax's registration, otherwise left empty."""
    starts, day = [], date(data.year, 1, 1)
    while day.year == data.year:
        start, end = _bounds(day, data.frequency)
        starts.append((start, end))
        day = end + timedelta(days=1)
    created = skipped = 0
    for tax_type in dict.fromkeys(data.tax_types):
        reg = (await db.execute(select(TaxRegistration).where(TaxRegistration.tenant_id == tenant_id, TaxRegistration.tax_type == tax_type)
                                .order_by(TaxRegistration.effective_from.desc()).limit(1))).scalar_one_or_none()
        filing_days = data.filing_due_days if data.filing_due_days is not None else (reg.filing_due_days if reg else None)
        payment_days = data.payment_due_days if data.payment_due_days is not None else (reg.payment_due_days if reg else None)
        existing = (await db.execute(select(TaxPeriod.start_date, TaxPeriod.end_date).where(
            TaxPeriod.tenant_id == tenant_id, TaxPeriod.tax_type == tax_type, TaxPeriod.end_date >= date(data.year, 1, 1),
            TaxPeriod.start_date <= date(data.year, 12, 31)))).all()
        for start, end in starts:
            if any(s <= end and e >= start for s, e in existing):
                skipped += 1
                continue
            db.add(TaxPeriod(tenant_id=tenant_id, tax_type=tax_type, frequency=data.frequency, start_date=start, end_date=end,
                             filing_due=end + timedelta(days=filing_days) if filing_days is not None else None,
                             payment_due=end + timedelta(days=payment_days) if payment_days is not None else None,
                             opening_balance=0, status="open"))
            created += 1
    await db.flush()
    names = ", ".join(TAX_TYPE_LABELS.get(t, t) for t in dict.fromkeys(data.tax_types))
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.period.create", entity_type="tax_period",
                       entity_id=None, summary=f"Added {created} {data.frequency} periods for {data.year} ({names}); {skipped} already there",
                       changes={"tax_types": list(dict.fromkeys(data.tax_types)), "frequency": data.frequency, "year": data.year, "created": created, "skipped": skipped})
    return {"created": created, "skipped": skipped}


async def update_period(db: AsyncSession, tenant_id: uuid.UUID, user, period_id: uuid.UUID, data) -> TaxPeriod:
    p = await get_period(db, tenant_id, period_id, lock=True)
    if p.status == "closed":
        raise ConflictError("A closed period can't be changed")
    changes = data.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(p, k, v)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.period.update", entity_type="tax_period",
                       entity_id=str(p.id), summary=f"Updated period {_label(p)}", changes={k: str(v) for k, v in changes.items()})
    return p


async def close_period(db: AsyncSession, tenant_id: uuid.UUID, user, period_id: uuid.UUID) -> TaxPeriod:
    p = await get_period(db, tenant_id, period_id, lock=True)
    f = await period_figures(db, p)
    if p.status == "closed":
        raise ConflictError("Already closed")
    if f["return"] is None or f["return"]["status"] not in ("filed", "paid", "closed"):
        raise ValidationError("File the return for this period first")
    if f["outstanding"] > 0:
        raise ValidationError(f"{f['outstanding']:,.2f} is still outstanding: record the payment first")
    open_findings = await unresolved_findings(db, tenant_id, p.start_date, p.end_date)
    if open_findings:
        raise ValidationError(f"{open_findings} reconciliation difference(s) over these dates are not resolved")
    p.status, p.closed_at, p.closed_by = "closed", datetime.now(UTC), user.id
    ret = (await db.execute(select(TaxReturn).where(TaxReturn.period_id == p.id).with_for_update())).scalar_one_or_none()
    if ret is not None and ret.status != "closed":
        _move(ret, "closed", user, "Period closed")
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.period.close", entity_type="tax_period",
                       entity_id=str(p.id), summary=f"Closed {TAX_TYPE_LABELS.get(p.tax_type, p.tax_type)} period {_label(p)}")
    return p


# ── Payments ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

async def create_payment(db: AsyncSession, tenant_id: uuid.UUID, user, data) -> TaxPaymentRecord:
    """Record money paid to the authority, allocated to one or more obligations. Posts at once, or waits for approval when the
    business requires it (Settings). The same client reference returns the payment already recorded."""
    from app.modules.accounting.models.account import Account
    prior = (await db.execute(select(TaxPaymentRecord).where(TaxPaymentRecord.tenant_id == tenant_id,
                                                             TaxPaymentRecord.client_reference == data.client_reference))).scalar_one_or_none()
    if prior is not None:
        if _d(prior.amount) != _d(data.amount) or prior.tax_type != data.tax_type:
            raise ConflictError("This payment reference was already used with different details")
        return prior
    if data.tax_type not in SETTLEMENT:
        raise ValidationError("Payments are recorded against VAT, withholding, PAYE, RSSB, excise or corporate income tax")
    acc = await db.get(Account, data.account_id) if data.account_id else None
    if acc is None or acc.tenant_id != tenant_id or not acc.is_active or acc.type != "Assets":
        raise ValidationError("Choose the active bank, cash or mobile-money account the payment left from")
    allocated = sum((_d(a.amount) for a in data.allocations), ZERO)
    if allocated > _d(data.amount):
        raise ValidationError("More is allocated than was paid")
    for a in data.allocations:
        period = await get_period(db, tenant_id, a.period_id)
        if period.tax_type not in _types(data.tax_type) and period.tax_type != data.tax_type:
            raise ValidationError(f"Period {_label(period)} is for {TAX_TYPE_LABELS.get(period.tax_type)}, not {TAX_TYPE_LABELS.get(data.tax_type)}")
        if period.status == "closed":
            raise ValidationError(f"Period {_label(period)} is closed")
    payment = TaxPaymentRecord(tenant_id=tenant_id, reference=await _next_ref(db, TaxPaymentRecord, tenant_id, "TXP"),
                               client_reference=data.client_reference, tax_type=data.tax_type, authority=data.authority, amount=_d(data.amount),
                               payment_date=data.payment_date, payment_method=data.payment_method, account_id=acc.id,
                               payment_reference=data.payment_reference, document_url=data.document_url, notes=data.notes,
                               status="pending", created_by=user.id)
    db.add(payment)
    await db.flush()
    for a in data.allocations:
        if _d(a.amount) > 0:
            db.add(TaxPaymentAllocation(tenant_id=tenant_id, payment_id=payment.id, period_id=a.period_id, amount=_d(a.amount)))
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.payment.create", entity_type="tax_payment",
                       entity_id=str(payment.id), summary=f"Recorded {TAX_TYPE_LABELS.get(payment.tax_type)} payment {payment.reference} of {payment.amount:,.2f}")
    if not (await _settings(db, tenant_id)).get("approvals", {}).get("payments"):
        await _post_payment(db, tenant_id, user, payment)
    else:
        await _notify(db, tenant_id, "tax.approval", f"Tax payment {payment.reference} waiting for approval", f"{payment.amount:,.2f} · {payment.tax_type}",
                      f"tax-payment:{payment.id}", "/tax/payments", actor=user.id)
    await db.flush()
    return payment


async def _post_payment(db: AsyncSession, tenant_id: uuid.UUID, user, payment: TaxPaymentRecord) -> None:
    from app.modules.accounting.models.account import Account
    from app.modules.accounting.service.transaction import post_journal
    acc = await db.get(Account, payment.account_id)
    liability = await account_code(db, tenant_id, SETTLEMENT[payment.tax_type])
    txn = await post_journal(db, tenant_id, user.id, type="tax_payment", description=f"Tax payment {payment.reference} ({TAX_TYPE_LABELS.get(payment.tax_type)})",
                             posting_date=payment.payment_date, client_reference=f"taxpay:{payment.id}",
                             lines=[(liability, PURPOSES[SETTLEMENT[payment.tax_type]][1], "debit", payment.amount, f"{TAX_TYPE_LABELS.get(payment.tax_type)} paid"),
                                    (acc.code, acc.name, "credit", payment.amount, f"Tax payment {payment.payment_reference or payment.reference}")])
    payment.status, payment.journal_id = "posted", txn.id
    payment.approved_by, payment.approved_at = user.id, datetime.now(UTC)


async def decide_payment(db: AsyncSession, tenant_id: uuid.UUID, user, payment_id: uuid.UUID, approve: bool, note: str | None) -> TaxPaymentRecord:
    payment = await _payment(db, tenant_id, payment_id)
    if payment.status != "pending":
        raise ConflictError(f"This payment is already {payment.status}")
    if payment.created_by == user.id and not user.is_superuser:
        raise ValidationError("Someone other than the person who recorded this payment must approve it")
    if approve:
        await _post_payment(db, tenant_id, user, payment)
    else:
        payment.status = "rejected"
        payment.notes = "\n".join(x for x in (payment.notes, f"Rejected: {note}" if note else "Rejected") if x)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name,
                       action=f"tax.payment.{'approve' if approve else 'reject'}", entity_type="tax_payment", entity_id=str(payment.id),
                       summary=f"{'Approved' if approve else 'Rejected'} tax payment {payment.reference}", changes={"note": note})
    return payment


async def reverse_payment(db: AsyncSession, tenant_id: uuid.UUID, user, payment_id: uuid.UUID, reason: str) -> TaxPaymentRecord:
    from app.modules.accounting.models.transaction import Transaction
    from app.modules.accounting.service.transaction import reverse_journal
    payment = await _payment(db, tenant_id, payment_id)
    if payment.status != "posted":
        raise ConflictError("Only a posted payment can be reversed")
    if len((reason or "").strip()) < 3:
        raise ValidationError("Say why the payment is reversed")
    original = await db.get(Transaction, payment.journal_id)
    rev = await reverse_journal(db, tenant_id, user.id, original, reason.strip())
    rev.type = "tax_payment"
    payment.status, payment.reversal_journal_id, payment.reversal_reason = "reversed", rev.id, reason.strip()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.payment.reverse", entity_type="tax_payment",
                       entity_id=str(payment.id), summary=f"Reversed tax payment {payment.reference}: {reason.strip()}")
    return payment


async def _payment(db: AsyncSession, tenant_id: uuid.UUID, payment_id: uuid.UUID) -> TaxPaymentRecord:
    p = (await db.execute(select(TaxPaymentRecord).where(TaxPaymentRecord.id == payment_id, TaxPaymentRecord.tenant_id == tenant_id).with_for_update())).scalar_one_or_none()
    if p is None:
        raise NotFoundError("Tax payment not found")
    return p


async def payment_dict(db: AsyncSession, p: TaxPaymentRecord) -> dict:
    from app.modules.accounting.models.account import Account
    from app.modules.accounting.models.transaction import Transaction
    allocs = (await db.execute(select(TaxPaymentAllocation, TaxPeriod).join(TaxPeriod, TaxPeriod.id == TaxPaymentAllocation.period_id)
                               .where(TaxPaymentAllocation.payment_id == p.id))).all()
    acc = await db.get(Account, p.account_id) if p.account_id else None
    journal = await db.get(Transaction, p.journal_id) if p.journal_id else None
    allocated = sum((_d(a.amount) for a, _ in allocs), ZERO)
    return {"id": p.id, "reference": p.reference, "tax_type": p.tax_type, "tax_type_label": TAX_TYPE_LABELS.get(p.tax_type, p.tax_type),
            "authority": p.authority, "amount": p.amount, "payment_date": p.payment_date, "payment_method": p.payment_method,
            "account": {"id": acc.id, "code": acc.code, "name": acc.name} if acc else None, "payment_reference": p.payment_reference,
            "document_url": p.document_url, "status": p.status, "journal_reference": journal.reference if journal else None,
            "reversal_reason": p.reversal_reason, "notes": p.notes, "allocated": allocated, "unallocated": _d(p.amount) - allocated,
            "allocations": [{"period_id": per.id, "label": _label(per), "amount": a.amount} for a, per in allocs], "created_at": p.created_at}


# ── Adjustments ────────────────────────────────────────────────────────────────────────────────────────────────────────────

ADJUSTMENT_TYPES = ("correction", "declaration", "opening_balance", "bad_debt_relief", "other")


async def create_adjustment(db: AsyncSession, tenant_id: uuid.UUID, user, data) -> TaxAdjustment:
    if data.adjustment_type not in ADJUSTMENT_TYPES:
        raise ValidationError("Unknown adjustment type")
    if _d(data.amount) == 0:
        raise ValidationError("Enter the tax amount of the adjustment")
    if len((data.reason or "").strip()) < 5:
        raise ValidationError("Explain the adjustment (at least a few words)")
    purpose = _purpose(data.tax_type, data.direction)
    if data.contra_account_id is None:
        raise ValidationError("Choose the account the adjustment is booked against")
    adj = TaxAdjustment(tenant_id=tenant_id, reference=await _next_ref(db, TaxAdjustment, tenant_id, "TXA"), adjustment_type=data.adjustment_type,
                        tax_type=data.tax_type, direction=data.direction, period_id=data.period_id, adjustment_date=data.adjustment_date,
                        taxable_amount=_d(data.taxable_amount), amount=_d(data.amount), contra_account_id=data.contra_account_id,
                        original_reference=data.original_reference, branch_id=data.branch_id, reason=data.reason.strip(),
                        evidence_url=data.evidence_url, status="pending", created_by=user.id)
    db.add(adj)
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.adjustment.create", entity_type="tax_adjustment",
                       entity_id=str(adj.id), summary=f"Requested {adj.adjustment_type.replace('_', ' ')} {adj.reference} of {adj.amount:,.2f} ({purpose})")
    if (await _settings(db, tenant_id)).get("approvals", {}).get("adjustments", True):
        await _notify(db, tenant_id, "tax.approval", f"Tax adjustment {adj.reference} waiting for approval", adj.reason[:200],
                      f"tax-adjustment:{adj.id}", "/tax/ledger?tab=adjustments", actor=user.id)
    else:
        await _post_adjustment(db, tenant_id, user, adj)
    return adj


def _purpose(tax_type: str, direction: str) -> str:
    if tax_type == "vat":
        return "output_vat" if direction == "output" else "input_vat"
    if tax_type == "withholding":
        return "withholding_payable" if direction == "output" else "withholding_receivable"
    if tax_type in SETTLEMENT and direction == "output":
        return SETTLEMENT[tax_type]
    raise ValidationError("This tax type has no account for that direction")


async def _post_adjustment(db: AsyncSession, tenant_id: uuid.UUID, user, adj: TaxAdjustment) -> None:
    from app.modules.accounting.models.account import Account
    from app.modules.accounting.service.transaction import post_journal
    purpose = _purpose(adj.tax_type, adj.direction)
    code = await account_code(db, tenant_id, purpose)
    contra = await db.get(Account, adj.contra_account_id)
    if contra is None or contra.tenant_id != tenant_id or not contra.is_active:
        raise ValidationError("The contra account is missing or inactive")
    side = PURPOSES[purpose][3]
    other = "debit" if side == "credit" else "credit"
    amount = abs(_d(adj.amount))
    raise_balance = _d(adj.amount) > 0
    lines = [(code, PURPOSES[purpose][1], side if raise_balance else other, amount, f"Tax adjustment {adj.reference}"),
             (contra.code, contra.name, other if raise_balance else side, amount, adj.reason[:200])]
    txn = await post_journal(db, tenant_id, user.id, type="tax_adjustment", description=f"Tax adjustment {adj.reference}: {adj.reason}"[:500],
                             posting_date=adj.adjustment_date, branch_id=adj.branch_id, client_reference=f"taxadj:{adj.id}", lines=lines)
    adj.journal_id, adj.status = txn.id, "approved"


async def decide_adjustment(db: AsyncSession, tenant_id: uuid.UUID, user, adjustment_id: uuid.UUID, approve: bool, note: str | None) -> TaxAdjustment:
    adj = (await db.execute(select(TaxAdjustment).where(TaxAdjustment.id == adjustment_id, TaxAdjustment.tenant_id == tenant_id).with_for_update())).scalar_one_or_none()
    if adj is None:
        raise NotFoundError("Adjustment not found")
    if adj.status != "pending":
        raise ConflictError(f"This adjustment is already {adj.status}")
    if adj.created_by == user.id and not user.is_superuser:
        raise ValidationError("Someone other than the person who requested this adjustment must decide it")
    if approve:
        await _post_adjustment(db, tenant_id, user, adj)
    else:
        if not note or len(note.strip()) < 3:
            raise ValidationError("Say why the adjustment is rejected")
        adj.status = "rejected"
    adj.decided_by, adj.decided_at, adj.decision_note = user.id, datetime.now(UTC), note
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name,
                       action=f"tax.adjustment.{'approve' if approve else 'reject'}", entity_type="tax_adjustment", entity_id=str(adj.id),
                       summary=f"{'Approved' if approve else 'Rejected'} tax adjustment {adj.reference}", changes={"note": note})
    return adj


# ── Returns ────────────────────────────────────────────────────────────────────────────────────────────────────────────────

RETURN_FLOW = {"draft": ("under_review",), "under_review": ("approved", "draft"), "approved": ("filed", "draft"), "filed": ("paid", "closed"),
               "paid": ("closed",), "closed": ()}


def _move(ret: TaxReturn, status: str, user, note: str | None = None) -> None:
    ret.history = [*(ret.history or []), {"from": ret.status, "to": status, "by": str(user.id), "by_name": user.full_name,
                                          "at": datetime.now(UTC).isoformat(), "note": note}]
    ret.status = status


async def _return_lines(db: AsyncSession, period: TaxPeriod) -> list[tuple[str, str, Decimal]]:
    t, s, e = period.tenant_id, period.start_date, period.end_date
    if period.tax_type != "vat":
        acc = await accrued(db, t, period.tax_type, s, e)
        return [("taxable", "Taxable amount (base)", acc["taxable"]), ("tax_due", f"{TAX_TYPE_LABELS.get(period.tax_type)} due", acc["output"]),
                ("credits", "Credits", acc["input"]), ("opening", "Balance brought forward", _d(period.opening_balance)),
                ("net", "Net payable (refundable if negative)", acc["net"] + _d(period.opening_balance))]
    rows = (await db.execute(select(TaxLedgerEntry.direction, TaxLedgerEntry.treatment, TaxLedgerEntry.recoverable, TaxLedgerEntry.event_type,
                                    func.sum(TaxLedgerEntry.taxable_amount), func.sum(TaxLedgerEntry.tax_amount))
                             .where(TaxLedgerEntry.tenant_id == t, TaxLedgerEntry.tax_type == "vat", TaxLedgerEntry.transaction_date >= s,
                                    TaxLedgerEntry.transaction_date <= e)
                             .group_by(TaxLedgerEntry.direction, TaxLedgerEntry.treatment, TaxLedgerEntry.recoverable, TaxLedgerEntry.event_type))).all()
    box: dict[str, Decimal] = {}

    def add(k, v):
        box[k] = box.get(k, ZERO) + _d(v)
    for direction, treatment, recoverable, event, base, tax in rows:
        if direction == "output":
            if event == "adjustment":
                add("adj_output", tax)
                continue
            add({"standard": "sales_standard", "zero_rated": "sales_zero", "exempt": "sales_exempt", "out_of_scope": "sales_outside"}.get(treatment or "", "sales_other"), base)
            add("output_vat", tax)
        elif event == "adjustment":
            add("adj_input", tax)
        elif recoverable is False:
            add("input_non_recoverable", tax)
        else:
            add("purchases_base", base)
            add("input_vat", tax)
    net = box.get("output_vat", ZERO) + box.get("adj_output", ZERO) - box.get("input_vat", ZERO) - box.get("adj_input", ZERO) + _d(period.opening_balance)
    return [("sales_standard", "Standard-rated sales (excl. VAT)", box.get("sales_standard", ZERO)),
            ("sales_zero", "Zero-rated sales", box.get("sales_zero", ZERO)), ("sales_exempt", "Exempt sales", box.get("sales_exempt", ZERO)),
            ("sales_outside", "Sales outside the scope of VAT", box.get("sales_outside", ZERO)),
            ("sales_other", "Sales recorded without a VAT treatment", box.get("sales_other", ZERO)),
            ("output_vat", "Output VAT (after returns and credit notes)", box.get("output_vat", ZERO)),
            ("purchases_base", "Purchases and expenses with claimable VAT (excl. VAT)", box.get("purchases_base", ZERO)),
            ("input_vat", "Input VAT claimed", box.get("input_vat", ZERO)),
            ("input_non_recoverable", "Input VAT not claimable (for information)", box.get("input_non_recoverable", ZERO)),
            ("adjustments", "Approved adjustments (output less input)", box.get("adj_output", ZERO) - box.get("adj_input", ZERO)),
            ("opening", "Balance brought forward", _d(period.opening_balance)), ("net", "Net VAT payable (refundable if negative)", net)]


async def _fill_return(db: AsyncSession, ret: TaxReturn, period: TaxPeriod) -> None:
    from sqlalchemy import delete
    lines = await _return_lines(db, period)
    await db.execute(delete(TaxReturnLine).where(TaxReturnLine.return_id == ret.id))
    for i, (box, label, amount) in enumerate(lines):
        db.add(TaxReturnLine(return_id=ret.id, box=box, label=label, amount=amount, position=i))
    v = {b: a for b, _, a in lines}
    if period.tax_type == "vat":
        ret.taxable_sales = v["sales_standard"] + v["sales_zero"]
        ret.output_tax, ret.input_tax, ret.adjustments = v["output_vat"], v["input_vat"], v["adjustments"]
    else:
        ret.taxable_sales, ret.output_tax, ret.input_tax, ret.adjustments = v["taxable"], v["tax_due"], v["credits"], ZERO
    ret.net_tax = v["net"]


async def prepare_return(db: AsyncSession, tenant_id: uuid.UUID, user, period_id: uuid.UUID) -> TaxReturn:
    period = await get_period(db, tenant_id, period_id, lock=True)
    if period.status == "closed":
        raise ConflictError("The period is closed")
    ret = (await db.execute(select(TaxReturn).where(TaxReturn.period_id == period.id))).scalar_one_or_none()
    if ret is None:
        ret = TaxReturn(tenant_id=tenant_id, reference=await _next_ref(db, TaxReturn, tenant_id, "TXR"), period_id=period.id,
                        return_type=f"{period.tax_type}_{period.frequency}", status="draft", prepared_by=user.id, history=[])
        db.add(ret)
        await db.flush()
        await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.return.prepare", entity_type="tax_return",
                           entity_id=str(ret.id), summary=f"Prepared return {ret.reference} for {_label(period)}")
    elif ret.status != "draft":
        raise ConflictError("Only a draft return is refreshed from the ledger")
    await _fill_return(db, ret, period)
    return ret


async def move_return(db: AsyncSession, tenant_id: uuid.UUID, user, return_id: uuid.UUID, to: str, data) -> TaxReturn:
    ret = (await db.execute(select(TaxReturn).where(TaxReturn.id == return_id, TaxReturn.tenant_id == tenant_id).with_for_update())).scalar_one_or_none()
    if ret is None:
        raise NotFoundError("Return not found")
    if to not in RETURN_FLOW.get(ret.status, ()):
        raise ConflictError(f"A return that is {ret.status.replace('_', ' ')} can't be moved to {to.replace('_', ' ')}")
    period = await get_period(db, tenant_id, ret.period_id)
    note = getattr(data, "note", None)
    if to == "under_review":
        await _fill_return(db, ret, period)  # figures freeze here
        ret.reviewed_by = None
    elif to == "approved":
        if ret.prepared_by == user.id and not user.is_superuser:
            raise ValidationError("Someone other than the person who prepared the return must approve it")
        ret.approved_by = user.id
    elif to == "filed":
        reference = (getattr(data, "submission_reference", None) or "").strip()
        if len(reference) < 3:
            raise ValidationError("Enter the reference the authority gave when you filed the return")
        ret.submission_reference, ret.filed_at = reference, getattr(data, "filed_at", None) or datetime.now(UTC).date()
        if getattr(data, "document_url", None):
            ret.document_url = data.document_url
    elif to == "paid":
        f = await period_figures(db, period)
        if f["outstanding"] > 0:
            raise ValidationError("Record the payment first: nothing is marked paid without a payment")
    elif to == "closed":
        f = await period_figures(db, period)
        if f["outstanding"] > 0:
            raise ValidationError("The period still owes money")
    _move(ret, to, user, note)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action=f"tax.return.{to}", entity_type="tax_return",
                       entity_id=str(ret.id), summary=f"Return {ret.reference} {to.replace('_', ' ')}", changes={"note": note})
    if to == "under_review":
        await _notify(db, tenant_id, "tax.approval", f"Tax return {ret.reference} waiting for approval", f"{_label(period)} · net {ret.net_tax:,.2f}",
                      f"tax-return:{ret.id}:review", "/tax/returns", actor=user.id)
    return ret


async def return_dict(db: AsyncSession, ret: TaxReturn, with_lines: bool = True) -> dict:
    period = await db.get(TaxPeriod, ret.period_id)
    lines = (await db.execute(select(TaxReturnLine).where(TaxReturnLine.return_id == ret.id).order_by(TaxReturnLine.position))).scalars().all() if with_lines else []
    current = None
    if with_lines and period is not None:  # what the ledger says today, to spot changes since the figures froze
        current = {b: a for b, _, a in await _return_lines(db, period)}.get("net")
    return {"id": ret.id, "reference": ret.reference, "period_id": ret.period_id, "period_label": _label(period) if period else None,
            "tax_type": period.tax_type if period else None, "return_type": ret.return_type, "status": ret.status,
            "taxable_sales": ret.taxable_sales, "output_tax": ret.output_tax, "input_tax": ret.input_tax, "adjustments": ret.adjustments,
            "net_tax": ret.net_tax, "ledger_net_now": current, "variance": (current - _d(ret.net_tax)) if current is not None else None,
            "submission_reference": ret.submission_reference, "filed_at": ret.filed_at, "document_url": ret.document_url, "notes": ret.notes,
            "filing_due": period.filing_due if period else None, "history": ret.history or [],
            "lines": [{"box": l.box, "label": l.label, "amount": l.amount} for l in lines], "updated_at": ret.updated_at}


# ── Reconciliation helpers ────────────────────────────────────────────────────────────────────────────────────────────────

async def unresolved_findings(db: AsyncSession, tenant_id: uuid.UUID, start: date, end: date) -> int:
    """Open differences in the latest reconciliation run that covers any of these dates."""
    run = (await db.execute(select(TaxReconciliation).where(TaxReconciliation.tenant_id == tenant_id, TaxReconciliation.start_date <= end,
                                                            TaxReconciliation.end_date >= start).order_by(TaxReconciliation.created_at.desc()).limit(1))).scalar_one_or_none()
    if run is None:
        return 0
    return sum(1 for f in run.findings if f.get("severity") != "info" and not f.get("resolution"))


async def _notify(db: AsyncSession, tenant_id: uuid.UUID, event: str, title: str, body: str, dedupe: str, link: str, actor=None) -> None:
    from app.modules.notifications.engine import publish
    await publish(db, tenant_id, event, title=title, body=body, dedupe=dedupe, link=link, actor=actor)


# ── Deadlines ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

async def notify_deadlines(db: AsyncSession, today: date | None = None) -> int:
    """Remind the business of filings and payments due within its notice window, and of overdue ones (at most once a day each)."""
    from app.modules.tax.models import TaxProfile
    today = today or datetime.now(UTC).date()
    sent = 0
    for profile in (await db.execute(select(TaxProfile))).scalars().all():
        days = int((profile.settings or {}).get("notify_days_before", 5))
        await generate_periods(db, profile.tenant_id, today)
        periods = (await db.execute(select(TaxPeriod).where(TaxPeriod.tenant_id == profile.tenant_id, TaxPeriod.status != "closed"))).scalars().all()
        for p in periods:
            info = await period_dict(db, p, today)
            what = f"{info['tax_type_label']} {info['label']}"
            for kind, due, pending in (("filing", p.filing_due, info["return"] is None or info["return"]["status"] in ("draft", "under_review", "approved")),
                                       ("payment", p.payment_due, info["outstanding"] > 0)):
                if due is None or not pending or (due - today).days > days:
                    continue
                late = due < today
                body = f"{'Overdue since' if late else 'Due on'} {due.isoformat()}" + (f" · {info['outstanding']:,.2f} outstanding" if kind == "payment" else "")
                await _notify(db, profile.tenant_id, "tax.deadline", f"{what}: {kind} {'overdue' if late else 'due soon'}", body,
                              f"tax-deadline:{p.id}:{kind}:{today.isoformat()}", "/tax/periods")
                sent += 1
    return sent


async def run_deadlines_forever() -> None:
    import asyncio

    from app.core.database import AsyncSessionLocal
    from app.core.logging import get_logger
    log = get_logger("tax.deadlines")
    while True:
        try:
            async with AsyncSessionLocal() as session:
                await notify_deadlines(session)
                await session.commit()
        except Exception:
            log.exception("tax.deadline_check_failed")
        await asyncio.sleep(6 * 3600)
