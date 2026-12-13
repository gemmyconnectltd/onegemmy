"""The tax ledger, written from posted journals.

Every posted journal is read once (tax_ledger_sources). Its tax lines (the accounts in accounts.tax_accounts) are turned into
ledger entries, enriched with the line detail of the document behind it: each sale line's treatment, code, rate, taxable base and
rule version; each purchase line's recoverability; the expense, payroll entry or adjustment it books. Tax on a journal is shared
over the document's lines to the cent, so the ledger always adds up to exactly what the general ledger holds.

- Entries are never updated or deleted. A reversing journal (a corrected or voided sale, a reversed expense or payment) produces
  linked entries with the opposite sign; a manual journal voided after posting gets the same.
- Lines with no tax (zero-rated, exempt, out of scope) are recorded with their taxable base: returns need that turnover.
- Recoverable input VAT comes from the journal; VAT that cannot be reclaimed (not on any tax account) is recorded with
  recoverable = False so returns and reports can show it.
- Idempotent: entries are unique per journal and line, and a journal is read under a per-business lock.
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.tax import engine
from app.modules.tax.accounts import PURPOSES, tax_accounts
from app.modules.tax.models import TaxLedgerEntry, TaxLedgerSource

ZERO = Decimal(0)
CENT = Decimal("0.01")
BATCH = 500


def _d(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT)


def _share(weights: list[Decimal], total: Decimal) -> list[Decimal]:
    """Spread a signed total over lines in proportion to their weights, to the cent, adding up exactly."""
    total = _d(total)
    if total == 0 or not weights:
        return [ZERO] * len(weights)
    sign = 1 if total > 0 else -1
    clean = [abs(w) for w in weights]
    if sum(clean, ZERO) <= 0:
        clean = [Decimal(1)] + [ZERO] * (len(weights) - 1)
    whole = sum(clean, ZERO)
    raw = [w * abs(total) / whole for w in clean]
    shares = [r.quantize(CENT, rounding="ROUND_DOWN") for r in raw]
    left = int((abs(total) - sum(shares, ZERO)) / CENT)
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - shares[i], reverse=True)[:left]:
        shares[i] += CENT
    return [s * sign for s in shares]


async def _lock(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"tax-ledger:{tenant_id}"})


async def sync(db: AsyncSession, tenant_id: uuid.UUID, limit: int | None = BATCH) -> int:
    """Read the posted journals the ledger has not read yet (oldest first) and mirror voids. Returns the entries written."""
    from app.modules.accounting.models.transaction import Transaction
    await _lock(db, tenant_id)
    accts = await tax_accounts(db, tenant_id)
    written = 0
    # Manual journals voided after they were read: linked reversing entries.
    voided = (await db.execute(select(TaxLedgerSource).join(Transaction, Transaction.id == TaxLedgerSource.journal_id).where(
        TaxLedgerSource.tenant_id == tenant_id, TaxLedgerSource.voided.is_(False), TaxLedgerSource.entries > 0, Transaction.status == "Void"))).scalars().all()
    for src in voided:
        txn = await db.get(Transaction, src.journal_id)
        written += await _write(db, tenant_id, await _mirror(db, tenant_id, txn, txn, "void"))
        src.voided = True
    q = (select(Transaction).where(Transaction.tenant_id == tenant_id, Transaction.status == "Posted",
                                   ~select(TaxLedgerSource.journal_id).where(TaxLedgerSource.journal_id == Transaction.id).exists())
         .order_by(Transaction.created_at, Transaction.reference))
    if limit:
        q = q.limit(limit)
    for txn in (await db.execute(q)).scalars().all():
        rows = await build(db, tenant_id, txn, accts)
        count = await _write(db, tenant_id, rows)
        db.add(TaxLedgerSource(journal_id=txn.id, tenant_id=tenant_id, entries=count))
        written += count
    await db.flush()
    return written


async def sync_all(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    total = 0
    while True:
        n_before = (await db.execute(select(func.count()).select_from(TaxLedgerSource).where(TaxLedgerSource.tenant_id == tenant_id))).scalar_one()
        total += await sync(db, tenant_id, BATCH)
        n_after = (await db.execute(select(func.count()).select_from(TaxLedgerSource).where(TaxLedgerSource.tenant_id == tenant_id))).scalar_one()
        if n_after == n_before:
            return total


async def _write(db: AsyncSession, tenant_id: uuid.UUID, rows: list[dict]) -> int:
    if not rows:
        return 0
    start = int((await db.execute(select(func.coalesce(func.max(TaxLedgerEntry.entry_no), 0)).where(TaxLedgerEntry.tenant_id == tenant_id))).scalar_one())
    written = 0
    for row in rows:
        stmt = insert(TaxLedgerEntry).values(id=uuid.uuid4(), tenant_id=tenant_id, entry_no=start + written + 1, **row)
        result = await db.execute(stmt.on_conflict_do_nothing(constraint="uq_tax_ledger_journal_line"))
        written += result.rowcount or 0
    return written


def _base(txn, **extra) -> dict:
    return {"branch_id": txn.branch_id, "journal_id": txn.id, "journal_reference": txn.reference, "transaction_date": txn.transaction_date,
            "period": txn.transaction_date.strftime("%Y-%m"), "status": "posted", **extra}


async def _gl(db: AsyncSession, txn, accts: dict[uuid.UUID, str]) -> dict[str, Decimal]:
    """The journal's tax per purpose, signed so that a positive figure raises the balance (credit on a liability, debit on an asset)."""
    from app.modules.accounting.models.transaction_line import TransactionLine
    out: dict[str, Decimal] = {}
    for account_id, kind, amount in (await db.execute(select(TransactionLine.account_id, TransactionLine.type, TransactionLine.amount)
                                                       .where(TransactionLine.transaction_id == txn.id))).all():
        purpose = accts.get(account_id)
        if purpose is None:
            continue
        side = PURPOSES[purpose][3]
        out[purpose] = out.get(purpose, ZERO) + (_d(amount) if kind == side else -_d(amount))
    return out


async def build(db: AsyncSession, tenant_id: uuid.UUID, txn, accts: dict[uuid.UUID, str]) -> list[dict]:
    """The ledger entries one posted journal produces."""
    if txn.reversal_of_id:
        from app.modules.accounting.models.transaction import Transaction
        original = await db.get(Transaction, txn.reversal_of_id)
        mirrored = await _mirror(db, tenant_id, original, txn, "reversal") if original is not None else []
        if mirrored:
            return mirrored
    gl = await _gl(db, txn, accts)
    if txn.type == "tax_payment":
        return []  # settlement of an obligation, not a tax event (tax_payments holds it)
    if txn.type == "sale" and txn.order_id:
        return await _sale(db, txn, gl)
    if txn.type == "return" and txn.return_id:
        return await _sale_return(db, txn, gl)
    if txn.type == "purchase" and txn.purchase_id:
        return await _purchase(db, txn, gl)
    if txn.type == "supplier_return":
        return await _supplier_return(db, txn, gl)
    if txn.type == "expense":
        return await _expense(db, tenant_id, txn, gl)
    if txn.type == "payroll":
        return await _payroll(db, txn, gl)
    if txn.type == "tax_adjustment":
        return await _adjustment(db, txn, gl)
    return _generic(txn, gl)


def _generic(txn, gl: dict[str, Decimal], event: str = "journal", module: str = "accounting", **extra) -> list[dict]:
    rows = []
    for purpose, amount in gl.items():
        if amount == 0:
            continue
        _, label, _, _, tax_type, direction = PURPOSES[purpose]
        rows.append(_base(txn, event_type=event, source_module=module, source_type=extra.get("source_type", "journal"),
                          source_id=extra.get("source_id", txn.id), source_reference=extra.get("source_reference", txn.reference),
                          line_key=f"gl:{purpose}", tax_type=tax_type, direction=direction, taxable_amount=ZERO, tax_amount=amount,
                          recoverable=True if direction == "input" else None, description=(txn.description or label)[:255]))
    return rows


async def _mirror(db: AsyncSession, tenant_id: uuid.UUID, original, txn, event: str) -> list[dict]:
    entries = (await db.execute(select(TaxLedgerEntry).where(TaxLedgerEntry.tenant_id == tenant_id, TaxLedgerEntry.journal_id == original.id,
                                                             TaxLedgerEntry.event_type != "void"))).scalars().all()
    prefix = "void:" if event == "void" else "rev:"
    return [_base(txn, event_type=event, source_module=e.source_module, source_type=e.source_type, source_id=e.source_id,
                  source_line_id=e.source_line_id, source_reference=e.source_reference, line_key=(prefix + e.line_key)[:80], tax_type=e.tax_type,
                  direction=e.direction, treatment=e.treatment, tax_code=e.tax_code, tax_rate=e.tax_rate, rule_version_id=e.rule_version_id,
                  taxable_amount=-e.taxable_amount, tax_amount=-e.tax_amount, recoverable=e.recoverable, reversal_of_id=e.id,
                  description=f"{'Void' if event == 'void' else 'Reversal'} of {e.description or e.source_reference or ''}"[:255])
            for e in entries]


async def _sale(db: AsyncSession, txn, gl: dict[str, Decimal]) -> list[dict]:
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    order = await db.get(Order, txn.order_id)
    if order is None:
        return _generic(txn, gl)
    rate = Decimal(str(order.exchange_rate or 1))
    vat = gl.get("output_vat", ZERO)
    items = (await db.execute(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id))).scalars().all()
    snap = [i for i in items if i.tax_treatment is not None and i.taxable_base is not None]
    common = {"event_type": "sale", "source_module": "sales", "source_type": "order", "source_id": order.id, "source_reference": order.order_number,
              "tax_type": "vat", "direction": "output"}
    rows = []
    if snap:
        shares = _share([_d(i.tax_amount) for i in snap], vat)
        for item, share in zip(snap, shares, strict=True):
            rows.append(_base(txn, **common, source_line_id=item.id, line_key=f"line:{item.id}", treatment=item.tax_treatment, tax_code=item.tax_code,
                              tax_rate=item.tax_rate, rule_version_id=item.tax_rule_version_id, taxable_amount=_d(Decimal(str(item.taxable_base)) * rate),
                              tax_amount=share, description=(item.product_name or "Sale line")[:255]))
    else:
        net = _d(order.base_total - order.base_tax) if order.base_total is not None and order.base_tax is not None else _d((Decimal(str(order.total)) - Decimal(str(order.tax or 0))) * rate)
        rows.append(_base(txn, **common, line_key="doc", treatment="standard" if vat > 0 else "unclassified", taxable_amount=net, tax_amount=vat,
                          description=f"Sale {order.order_number} (recorded before line-level VAT)"))
    rows += _generic(txn, {k: v for k, v in gl.items() if k != "output_vat"}, "sale", "sales", source_type="order", source_id=order.id,
                     source_reference=order.order_number)
    return rows


async def _sale_return(db: AsyncSession, txn, gl: dict[str, Decimal]) -> list[dict]:
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    from app.modules.sales.models.return_ import Return
    from app.modules.sales.models.return_item import ReturnItem
    ret = await db.get(Return, txn.return_id)
    if ret is None:
        return _generic(txn, gl)
    rate = Decimal(str(getattr(ret, "exchange_rate", None) or 1))
    vat = gl.get("output_vat", ZERO)  # negative: the return lowers output VAT
    common = {"event_type": "sale_return", "source_module": "sales", "source_type": "return", "source_id": ret.id, "source_reference": ret.return_number,
              "tax_type": "vat", "direction": "output"}
    rows = (await db.execute(select(ReturnItem, OrderItem).outerjoin(OrderItem, OrderItem.id == ReturnItem.order_item_id)
                             .where(ReturnItem.return_id == ret.id).order_by(ReturnItem.id))).all()
    snap = [(r, o) for r, o in rows if r.tax_amount is not None]
    out = []
    if snap:
        shares = _share([_d(r.tax_amount) for r, _ in snap], vat)
        for (r, o), share in zip(snap, shares, strict=True):
            gross = _d(Decimal(str(r.line_refund or 0)) * rate)
            out.append(_base(txn, **common, source_line_id=r.id, line_key=f"line:{r.id}", treatment=r.tax_treatment or (o.tax_treatment if o else None),
                             tax_code=o.tax_code if o else None, tax_rate=r.tax_rate, rule_version_id=o.tax_rule_version_id if o else None,
                             taxable_amount=-(gross + share), tax_amount=share, description=f"Returned: {(o.product_name if o else 'item')}"[:255]))
    else:
        refund = _d(ret.base_refund_amount if ret.base_refund_amount is not None else Decimal(str(ret.refund_amount or 0)) * rate)
        order = await db.get(Order, ret.order_id) if ret.order_id else None
        out.append(_base(txn, **common, line_key="doc", treatment="standard" if vat else "unclassified", taxable_amount=-(refund + vat),
                         tax_amount=vat, description=f"Return {ret.return_number}{' of ' + order.order_number if order else ''}"))
    out += _generic(txn, {k: v for k, v in gl.items() if k != "output_vat"}, "sale_return", "sales", source_type="return", source_id=ret.id,
                    source_reference=ret.return_number)
    return out


async def _purchase(db: AsyncSession, txn, gl: dict[str, Decimal]) -> list[dict]:
    from app.modules.accounting.models.transaction_line import TransactionLine
    from app.modules.procurement.models.purchase_item import PurchaseItem
    from app.modules.procurement.models.purchase_order import PurchaseOrder
    po = await db.get(PurchaseOrder, txn.purchase_id)
    if po is None:
        return _generic(txn, gl)
    rate = Decimal(str(po.exchange_rate or 1))
    items = (await db.execute(select(PurchaseItem).where(PurchaseItem.purchase_order_id == po.id).order_by(PurchaseItem.id))).scalars().all()
    taxed = [i for i in items if i.tax_amount is not None or i.tax_treatment is not None]
    vat = gl.get("input_vat", ZERO)
    common = {"event_type": "purchase", "source_module": "purchases", "source_type": "purchase", "source_id": po.id, "source_reference": po.reference,
              "tax_type": "vat", "direction": "input"}
    # This journal's share of the order (a bill can cover part of a receipt): what it owes the supplier against the order total.
    payable = (await db.execute(select(func.coalesce(func.sum(TransactionLine.amount), 0)).where(
        TransactionLine.transaction_id == txn.id, TransactionLine.type == "credit"))).scalar_one()
    order_total = Decimal(str(po.base_total if po.base_total is not None else Decimal(str(po.total or 0)) * rate))
    factor = min(Decimal(str(payable)) / order_total, Decimal(1)) if order_total > 0 else Decimal(1)
    subtotal = Decimal(str(po.subtotal or 0))
    discount = (subtotal - Decimal(str(po.discount or 0))) / subtotal if subtotal > 0 else Decimal(1)
    recoverable = [i for i in taxed if i.vat_recoverable is not False and _d(i.tax_amount) > 0]
    shares = dict(zip([i.id for i in recoverable], _share([_d(i.tax_amount) for i in recoverable], vat), strict=True)) if recoverable else {}
    rows = []
    for i in taxed:
        value = Decimal(str(i.line_total or 0)) * discount * rate * factor
        own_vat = Decimal(str(i.tax_amount or 0)) * discount * rate * factor
        if i.id in shares:
            tax, rec = shares[i.id], True
        elif i.vat_recoverable is False and own_vat > 0:
            tax, rec = _d(own_vat), False
        else:
            tax, rec = ZERO, None
        rows.append(_base(txn, **common, source_line_id=i.id, line_key=f"line:{i.id}", treatment=i.tax_treatment or ("standard" if _d(i.tax_amount) > 0 else None),
                          tax_rate=i.tax_rate, taxable_amount=_d(value - own_vat), tax_amount=tax, recoverable=rec,
                          description=(i.product_name or "Purchase line")[:255]))
    if vat and not recoverable:  # input VAT on the journal with no line detail
        rows.append(_base(txn, **common, line_key="doc", treatment="standard", taxable_amount=ZERO, tax_amount=vat, recoverable=True,
                          description=txn.description))
    rows += _generic(txn, {k: v for k, v in gl.items() if k != "input_vat"}, "purchase", "purchases", source_type="purchase", source_id=po.id,
                     source_reference=po.reference)
    return rows


async def _supplier_return(db: AsyncSession, txn, gl: dict[str, Decimal]) -> list[dict]:
    from app.modules.procurement.models.purchase_return import PurchaseReturn
    vat = gl.get("input_vat", ZERO)
    if not gl:
        return []
    ret = None
    if txn.client_reference and txn.client_reference.startswith("ret-"):
        try:
            ret = await db.get(PurchaseReturn, uuid.UUID(txn.client_reference.split("-")[1]))
        except (ValueError, IndexError):
            ret = None
    base = _d(ret.base_amount) - abs(vat) if ret is not None and ret.base_amount is not None else ZERO
    rows = [_base(txn, event_type="purchase_return", source_module="purchases", source_type="purchase_return",
                  source_id=ret.id if ret else txn.id, source_reference=ret.reference if ret else txn.reference, line_key="doc", tax_type="vat",
                  direction="input", treatment="standard", taxable_amount=base if vat > 0 else -base, tax_amount=vat, recoverable=True,
                  description=txn.description)] if vat else []
    return rows + _generic(txn, {k: v for k, v in gl.items() if k != "input_vat"}, "purchase_return", "purchases")


async def _expense(db: AsyncSession, tenant_id: uuid.UUID, txn, gl: dict[str, Decimal]) -> list[dict]:
    from app.modules.accounting.models.expense import Expense
    exp = await db.get(Expense, txn.expense_id) if getattr(txn, "expense_id", None) else None
    if exp is None and txn.description and txn.description.startswith("Expense "):
        exp = (await db.execute(select(Expense).where(Expense.tenant_id == tenant_id, Expense.reference == txn.description[8:]))).scalar_one_or_none()
    if exp is None:
        return _generic(txn, gl, "expense", "expenses")
    rate = Decimal(str(exp.exchange_rate or 1))
    common = {"event_type": "expense", "source_module": "expenses", "source_type": "expense", "source_id": exp.id, "source_reference": exp.reference}
    rows = []
    tax = Decimal(str(exp.tax_amount or 0)) * rate
    base = Decimal(str(exp.taxable_amount or 0)) * rate
    if exp.tax_amount is not None or exp.tax_code:
        vat = gl.get("input_vat", ZERO)
        recoverable = vat != 0
        rows.append(_base(txn, **common, line_key="vat", tax_type="vat", direction="input", treatment=exp.tax_treatment, tax_code=exp.tax_code,
                          tax_rate=exp.tax_rate, rule_version_id=exp.tax_rule_version_id, taxable_amount=_d(base),
                          tax_amount=vat if recoverable else _d(tax), recoverable=recoverable if (vat or tax) else None,
                          description=(exp.title or "Expense")[:255]))
    wht = gl.get("withholding_payable", ZERO)
    if wht:
        rows.append(_base(txn, **common, line_key="withholding", tax_type="withholding", direction="output", tax_code=exp.withholding_code,
                          tax_rate=exp.withholding_rate, rule_version_id=exp.withholding_rule_version_id, taxable_amount=_d(base or Decimal(str(exp.base_amount or 0))),
                          tax_amount=wht, description=f"Withholding tax on {exp.title}"[:255]))
    rows += _generic(txn, {k: v for k, v in gl.items() if k not in ("input_vat", "withholding_payable")}, "expense", "expenses",
                     source_type="expense", source_id=exp.id, source_reference=exp.reference)
    return rows


async def _payroll(db: AsyncSession, txn, gl: dict[str, Decimal]) -> list[dict]:
    from app.modules.hr.models.payroll import PayrollEntry
    entry = None
    marker = next((r for r in (txn.reference, txn.client_reference) if r and r.startswith("PAYROLL-")), None)
    if marker:
        try:
            entry = await db.get(PayrollEntry, uuid.UUID(hex=marker[8:]))
        except ValueError:
            entry = None
    if entry is None:
        return _generic(txn, gl, "payroll", "payroll")
    gross = _d(Decimal(str(entry.base_salary)) + Decimal(str(entry.bonus)))
    common = {"event_type": "payroll", "source_module": "payroll", "source_type": "payroll", "source_id": entry.id, "source_reference": f"Payroll {entry.period}",
              "direction": "output", "taxable_amount": gross}
    rows = []
    if gl.get("paye"):
        rows.append(_base(txn, **common, line_key="paye", tax_type="paye", tax_code=entry.paye_code, rule_version_id=entry.paye_rule_version_id,
                          tax_amount=gl["paye"], description=f"PAYE {entry.period}"))
    rssb = gl.get("rssb", ZERO)
    if rssb:
        employee = _d(entry.rssb_employee or 0)
        employer = rssb - employee
        if employee:
            rows.append(_base(txn, **common, line_key="rssb_employee", tax_type="rssb_employee", tax_amount=employee, description=f"RSSB employee {entry.period}"))
        if employer:
            rows.append(_base(txn, **common, line_key="rssb_employer", tax_type="rssb_employer", tax_amount=employer, description=f"RSSB employer {entry.period}"))
    rows += _generic(txn, {k: v for k, v in gl.items() if k not in ("paye", "rssb")}, "payroll", "payroll")
    return rows


async def _adjustment(db: AsyncSession, txn, gl: dict[str, Decimal]) -> list[dict]:
    from app.modules.tax.models import TaxAdjustment
    adj = None
    if txn.client_reference and txn.client_reference.startswith("taxadj:"):
        adj = await db.get(TaxAdjustment, uuid.UUID(txn.client_reference[7:]))
    if adj is None:
        return _generic(txn, gl, "adjustment", "tax")
    rows = []
    for purpose, amount in gl.items():
        if amount == 0:
            continue
        _, _label, _, _, tax_type, direction = PURPOSES[purpose]
        rows.append(_base(txn, event_type="adjustment", source_module="tax", source_type="adjustment", source_id=adj.id, source_reference=adj.reference,
                          line_key=f"adj:{purpose}", tax_type=adj.tax_type if purpose != "rssb" else tax_type, direction=direction,
                          taxable_amount=_d(adj.taxable_amount), tax_amount=amount, recoverable=True if direction == "input" else None,
                          description=f"{adj.adjustment_type.replace('_', ' ').capitalize()}: {adj.reason}"[:255]))
    return rows


# ── Checks ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────

async def verify(db: AsyncSession, tenant_id: uuid.UUID, start: date | None = None, end: date | None = None) -> list[dict]:
    """The ledger against the general ledger, per tax account purpose, over the same days (tax payments excluded: they settle
    balances and are not tax events). Every row should have a difference of 0."""
    from app.modules.accounting.models.transaction import Transaction
    from app.modules.accounting.models.transaction_line import TransactionLine
    accts = await tax_accounts(db, tenant_id)
    gl: dict[str, Decimal] = {}
    if accts:
        cond = [Transaction.tenant_id == tenant_id, Transaction.status == "Posted", Transaction.type != "tax_payment", TransactionLine.account_id.in_(accts)]
        if start:
            cond.append(Transaction.transaction_date >= start)
        if end:
            cond.append(Transaction.transaction_date <= end)
        # Reversals of tax payments are settlements too.
        payment_ids = select(Transaction.id).where(Transaction.tenant_id == tenant_id, Transaction.type == "tax_payment")
        cond.append(~and_(Transaction.reversal_of_id.isnot(None), Transaction.reversal_of_id.in_(payment_ids)))
        for account_id, kind, amount in (await db.execute(select(TransactionLine.account_id, TransactionLine.type, func.sum(TransactionLine.amount))
                                                           .join(Transaction, Transaction.id == TransactionLine.transaction_id).where(*cond)
                                                           .group_by(TransactionLine.account_id, TransactionLine.type))).all():
            purpose = accts[account_id]
            gl[purpose] = gl.get(purpose, ZERO) + (_d(amount) if kind == PURPOSES[purpose][3] else -_d(amount))
    cond = [TaxLedgerEntry.tenant_id == tenant_id, TaxLedgerEntry.recoverable.isnot(False)]
    if start:
        cond.append(TaxLedgerEntry.transaction_date >= start)
    if end:
        cond.append(TaxLedgerEntry.transaction_date <= end)
    ledger_rows = (await db.execute(select(TaxLedgerEntry.tax_type, TaxLedgerEntry.direction, func.sum(TaxLedgerEntry.tax_amount))
                                    .where(*cond).group_by(TaxLedgerEntry.tax_type, TaxLedgerEntry.direction))).all()
    by_purpose: dict[str, Decimal] = {}
    for tax_type, direction, amount in ledger_rows:
        purpose = next((p for p, v in PURPOSES.items() if v[4] == tax_type and v[5] == direction), None)
        if tax_type in ("rssb_employee", "rssb_employer"):
            purpose = "rssb"
        if purpose:
            by_purpose[purpose] = by_purpose.get(purpose, ZERO) + _d(amount)
    out = []
    for purpose in sorted(set(gl) | set(by_purpose)):
        g, led = gl.get(purpose, ZERO), by_purpose.get(purpose, ZERO)
        out.append({"purpose": purpose, "label": PURPOSES[purpose][1], "general_ledger": str(g), "tax_ledger": str(led), "difference": str(g - led)})
    return out


async def unread(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """Posted journals the ledger has not read yet."""
    from app.modules.accounting.models.transaction import Transaction
    return int((await db.execute(select(func.count()).select_from(Transaction).where(
        Transaction.tenant_id == tenant_id, Transaction.status == "Posted",
        ~select(TaxLedgerSource.journal_id).where(TaxLedgerSource.journal_id == Transaction.id).exists()))).scalar_one())


__all__ = ["build", "engine", "sync", "sync_all", "unread", "verify"]
