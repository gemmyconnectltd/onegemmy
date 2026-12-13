"""Reconciliation, the Tax Overview dashboard, configuration health and the tax reports. Everything reads the tax ledger
(which mirrors the general ledger), obligations, payments, returns and adjustments; nothing here writes to the books."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.tax import ledger, operations
from app.modules.tax.models import (
    STATUTORY_TYPES,
    TAX_TYPE_LABELS,
    TaxAdjustment,
    TaxCode,
    TaxLedgerEntry,
    TaxPaymentAllocation,
    TaxPaymentRecord,
    TaxPeriod,
    TaxProfile,
    TaxReconciliation,
    TaxRegistration,
    TaxReturn,
    TaxRuleVersion,
)

ZERO = Decimal(0)
CENT = Decimal("0.01")


def _d(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(CENT)


def _today() -> date:
    return datetime.now(UTC).date()


def _ledger_cond(tenant_id: uuid.UUID, start: date, end: date, branch_ids: list[uuid.UUID] | None = None, tax_type: str | None = None):
    cond = [TaxLedgerEntry.tenant_id == tenant_id, TaxLedgerEntry.transaction_date >= start, TaxLedgerEntry.transaction_date <= end]
    if branch_ids is not None:
        cond.append(TaxLedgerEntry.branch_id.in_(branch_ids))
    if tax_type:
        cond.append(TaxLedgerEntry.tax_type.in_(operations._types(tax_type)))
    return cond


# ── Reconciliation ─────────────────────────────────────────────────────────────────────────────────────────────────────────

async def run_reconciliation(db: AsyncSession, tenant_id: uuid.UUID, user, start: date, end: date) -> TaxReconciliation:
    """Compare the tax ledger with the general ledger, filed returns with the ledger, and payments with their journals, over the
    dates. Every difference becomes a finding that must be resolved (with a note) before the periods it touches can close."""
    if end < start or (end - start).days > 400:
        raise ValidationError("Choose a range of up to about a year, ending on or after it starts")
    await ledger.sync_all(db, tenant_id)
    findings: list[dict] = []

    # 1 · tax ledger ↔ general ledger, per tax account
    rows = await ledger.verify(db, tenant_id, start, end)
    for r in rows:
        diff = Decimal(r["difference"])
        if diff != 0:
            findings.append({"key": f"gl:{r['purpose']}", "kind": "ledger_vs_gl", "severity": "critical", "title": f"{r['label']}: tax ledger and general ledger differ",
                             "detail": f"General ledger {Decimal(r['general_ledger']):,.2f}, tax ledger {Decimal(r['tax_ledger']):,.2f}. A journal on this account was posted without a tax source, or the account mapping changed.",
                             "amount": str(diff), "link": "/tax/ledger"})
    unread = await ledger.unread(db, tenant_id)
    if unread:
        findings.append({"key": "unread", "kind": "sync", "severity": "warning", "title": f"{unread} posted journal(s) not yet read into the tax ledger",
                         "detail": "Run the reconciliation again in a moment.", "amount": None, "link": None})

    # 2 · returns ↔ ledger
    returns = (await db.execute(select(TaxReturn, TaxPeriod).join(TaxPeriod, TaxPeriod.id == TaxReturn.period_id)
                                .where(TaxReturn.tenant_id == tenant_id, TaxPeriod.start_date <= end, TaxPeriod.end_date >= start,
                                       TaxReturn.status.in_(("under_review", "approved", "filed", "paid", "closed"))))).all()
    for ret, period in returns:
        now = {b: a for b, _, a in await operations._return_lines(db, period)}.get("net", ZERO)
        if _d(now) != _d(ret.net_tax):
            findings.append({"key": f"return:{ret.id}", "kind": "return_vs_ledger", "severity": "critical",
                             "title": f"Return {ret.reference} ({operations._label(period)}) no longer matches the ledger",
                             "detail": f"Return net {_d(ret.net_tax):,.2f}, ledger now {_d(now):,.2f}: something was posted or reversed in the period after the figures froze. Record an adjustment or explain it.",
                             "amount": str(_d(now) - _d(ret.net_tax)), "link": "/tax/returns"})

    # 3 · payments ↔ journals and obligations
    from app.modules.accounting.models.transaction import Transaction
    pays = (await db.execute(select(TaxPaymentRecord).where(TaxPaymentRecord.tenant_id == tenant_id, TaxPaymentRecord.payment_date >= start,
                                                            TaxPaymentRecord.payment_date <= end, TaxPaymentRecord.status.in_(("posted", "reversed"))))).scalars().all()
    for p in pays:
        journal = await db.get(Transaction, p.journal_id) if p.journal_id else None
        if journal is None or journal.status != "Posted":
            findings.append({"key": f"payment:{p.id}:journal", "kind": "payment_vs_gl", "severity": "critical", "title": f"Payment {p.reference} has no posted journal",
                             "detail": "The payment record exists but its journal is missing or void.", "amount": str(_d(p.amount)), "link": "/tax/payments"})
        if p.status == "posted":
            allocated = _d((await db.execute(select(func.sum(TaxPaymentAllocation.amount)).where(TaxPaymentAllocation.payment_id == p.id))).scalar())
            if allocated < _d(p.amount):
                findings.append({"key": f"payment:{p.id}:unallocated", "kind": "payment_allocation", "severity": "warning",
                                 "title": f"Payment {p.reference}: {_d(p.amount) - allocated:,.2f} not allocated to an obligation",
                                 "detail": "Allocate it to the period it settles so the obligation shows as paid.", "amount": str(_d(p.amount) - allocated), "link": "/tax/payments"})
    # 4 · overdue obligations (information, they do not block closing other periods)
    periods = (await db.execute(select(TaxPeriod).where(TaxPeriod.tenant_id == tenant_id, TaxPeriod.start_date <= end, TaxPeriod.end_date >= start,
                                                        TaxPeriod.status != "closed"))).scalars().all()
    for per in periods:
        info = await operations.period_dict(db, per)
        if info["overdue"]:
            findings.append({"key": f"period:{per.id}:overdue", "kind": "overdue", "severity": "info",
                             "title": f"{info['tax_type_label']} {info['label']}: {info['outstanding']:,.2f} overdue since {per.payment_due}",
                             "detail": "Record the payment once made.", "amount": str(info["outstanding"]), "link": "/tax/periods"})
    # 5 · output tax recorded without a VAT treatment
    unclassified = (await db.execute(select(func.count(), func.sum(TaxLedgerEntry.taxable_amount)).where(
        *_ledger_cond(tenant_id, start, end, tax_type="vat"), TaxLedgerEntry.direction == "output", TaxLedgerEntry.treatment.is_(None)))).one()
    if unclassified[0]:
        findings.append({"key": "unclassified", "kind": "classification", "severity": "warning",
                         "title": f"{unclassified[0]} output VAT line(s) recorded without a VAT treatment",
                         "detail": "Usually sales from before products were classified. Classify the products so new sales carry a treatment.",
                         "amount": str(_d(unclassified[1])), "link": "/tax/classification"})

    summary = {"ledger_vs_gl": rows, "returns_checked": len(returns), "payments_checked": len(pays), "periods_checked": len(periods),
               "critical": sum(1 for f in findings if f["severity"] == "critical"), "warnings": sum(1 for f in findings if f["severity"] == "warning")}
    run = TaxReconciliation(tenant_id=tenant_id, start_date=start, end_date=end, summary=summary, findings=[{**f, "resolution": None} for f in findings],
                            status="open" if any(f["severity"] != "info" for f in findings) else "resolved", run_by=user.id)
    db.add(run)
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.reconciliation.run", entity_type="tax_reconciliation",
                       entity_id=str(run.id), summary=f"Reconciled tax {start} to {end}: {summary['critical']} critical, {summary['warnings']} warnings")
    return run


async def resolve_finding(db: AsyncSession, tenant_id: uuid.UUID, user, run_id: uuid.UUID, key: str, note: str) -> TaxReconciliation:
    run = (await db.execute(select(TaxReconciliation).where(TaxReconciliation.id == run_id, TaxReconciliation.tenant_id == tenant_id).with_for_update())).scalar_one_or_none()
    if run is None:
        raise NotFoundError("Reconciliation not found")
    if len((note or "").strip()) < 5:
        raise ValidationError("Explain how the difference was resolved")
    found = False
    findings = []
    for f in run.findings:
        if f.get("key") == key:
            if f.get("resolution"):
                raise ValidationError("This difference is already resolved")
            f = {**f, "resolution": {"note": note.strip(), "by": str(user.id), "by_name": user.full_name, "at": datetime.now(UTC).isoformat()}}
            found = True
        findings.append(f)
    if not found:
        raise NotFoundError("Difference not found in this run")
    run.findings = findings
    if all(f.get("resolution") or f.get("severity") == "info" for f in findings):
        run.status = "resolved"
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="tax.reconciliation.resolve", entity_type="tax_reconciliation",
                       entity_id=str(run.id), summary=f"Resolved difference {key}", changes={"note": note.strip()})
    return run


def reconciliation_dict(run: TaxReconciliation) -> dict:
    return {"id": run.id, "start_date": run.start_date, "end_date": run.end_date, "status": run.status, "summary": run.summary,
            "findings": run.findings, "run_by": run.run_by, "created_at": run.created_at,
            "open": sum(1 for f in run.findings if f.get("severity") != "info" and not f.get("resolution"))}


# ── Configuration health ──────────────────────────────────────────────────────────────────────────────────────────────────

async def health(db: AsyncSession, tenant_id: uuid.UUID) -> list[dict]:
    """What is set up and what still needs attention, each with where to fix it."""
    from app.modules.inventory.models.product import Product
    from app.modules.tax.accounts import describe
    from app.modules.tenants.models.tenant import Tenant
    tenant = await db.get(Tenant, tenant_id)
    profile = (await db.execute(select(TaxProfile).where(TaxProfile.tenant_id == tenant_id))).scalar_one_or_none()
    regs = (await db.execute(select(TaxRegistration).where(TaxRegistration.tenant_id == tenant_id, TaxRegistration.status == "active"))).scalars().all()
    today = _today()
    checks: list[dict] = []

    def add(key, ok, title, detail, link, level="warning"):
        checks.append({"key": key, "ok": bool(ok), "level": "ok" if ok else level, "title": title, "detail": detail, "link": link})

    add("tin", profile and profile.tin, "Tax identification number", "Recorded" if profile and profile.tin else "Add the business's TIN to the tax profile", "/tax/profile")
    vat_on = bool(getattr(tenant, "vat_enabled", False))
    not_needed = "Not needed: the business is not VAT-registered"
    add("vat_registration", not vat_on or any(r.tax_type == "vat" for r in regs), "VAT registration and filing calendar",
        "Set up" if any(r.tax_type == "vat" for r in regs) else not_needed if not vat_on
        else "Add the VAT registration with its filing frequency so obligations are created", "/tax/profile")
    add("calendar", all(r.filing_frequency for r in regs), "Filing calendars", "No registrations yet" if not regs else "Every registration has a filing frequency" if all(r.filing_frequency for r in regs)
        else "Some registrations have no filing frequency: no obligations are created for them", "/tax/profile")
    vat = await _current_version(db, tenant_id, "vat")
    add("vat_rule", not vat_on or vat, "Approved VAT rule in force", "In force" if vat else not_needed if not vat_on else "No approved standard VAT rate in force today",
        "/tax/rules", "critical")
    pending = (await db.execute(select(func.count()).select_from(TaxRuleVersion).where(TaxRuleVersion.tenant_id == tenant_id,
                                                                                       TaxRuleVersion.status.in_(("draft", "pending_review"))))).scalar_one()
    add("pending_rules", pending == 0, "Rules waiting for review", "None" if not pending else f"{pending} rule version(s) wait for professional review and approval: they do not calculate until approved", "/tax/rules", "info")
    for reg in regs:
        if reg.tax_type in STATUTORY_TYPES and not await _current_version(db, tenant_id, reg.tax_type):
            add(f"rule:{reg.tax_type}", False, f"{TAX_TYPE_LABELS.get(reg.tax_type)} rule", "Registered, but no approved rule is in force: nothing is calculated for it", "/tax/rules")
    bad = [a for a in await describe(db, tenant_id) if a["problem"]]
    add("accounts", not bad, "Tax accounts", "All usable" if not bad else "; ".join(f"{a['label']}: {a['problem']}" for a in bad), "/tax/settings", "critical")
    unreviewed = (await db.execute(select(func.count()).select_from(Product).where(Product.tenant_id == tenant_id, Product.is_active.is_(True),
                                                                                   Product.vat_treatment.is_(None)))).scalar_one()
    add("classification", not vat_on or unreviewed == 0, "Product VAT classification",
        "All products classified" if not unreviewed else not_needed if not vat_on else f"{unreviewed} active product(s) not reviewed (priced as standard-rated)",
        "/tax/classification", "info")
    unread = await ledger.unread(db, tenant_id)
    add("ledger", unread == 0, "Tax ledger up to date", "Up to date" if not unread else f"{unread} journal(s) waiting to be read", "/tax/ledger", "info")
    start = today.replace(month=1, day=1)
    diff = [r for r in await ledger.verify(db, tenant_id, start, today) if Decimal(r["difference"]) != 0]
    add("gl", not diff, "Tax ledger matches the general ledger (this year)", "Matches" if not diff else f"{len(diff)} account(s) differ: run a reconciliation", "/tax/reconciliation", "critical")
    return checks


async def _current_version(db: AsyncSession, tenant_id: uuid.UUID, tax_type: str):
    from app.modules.tax.rules import type_version, vat_standard
    if tax_type == "vat":
        return await vat_standard(db, tenant_id, _today())
    return await type_version(db, tenant_id, tax_type, _today())


# ── Dashboard ─────────────────────────────────────────────────────────────────────────────────────────────────────────────

async def dashboard(db: AsyncSession, tenant_id: uuid.UUID, start: date, end: date, branch_ids: list[uuid.UUID] | None, full: bool) -> dict:
    """KPIs for the dates, a 12-month trend, position by tax type and branch, upcoming obligations, recent tax events and the
    configuration health. Branch-restricted users (full=False) see only their branches' activity, not company obligations."""
    cond = _ledger_cond(tenant_id, start, end, branch_ids)
    by_type: dict[str, dict] = {}
    for tax_type, direction, recoverable, tax, base in (await db.execute(
            select(TaxLedgerEntry.tax_type, TaxLedgerEntry.direction, TaxLedgerEntry.recoverable, func.sum(TaxLedgerEntry.tax_amount),
                   func.sum(TaxLedgerEntry.taxable_amount)).where(*cond)
            .group_by(TaxLedgerEntry.tax_type, TaxLedgerEntry.direction, TaxLedgerEntry.recoverable))).all():
        row = by_type.setdefault(tax_type, {"tax_type": tax_type, "label": TAX_TYPE_LABELS.get(tax_type, tax_type), "output": ZERO, "input": ZERO,
                                            "non_recoverable": ZERO, "taxable": ZERO})
        if direction == "output":
            row["output"] += _d(tax)
            row["taxable"] += _d(base)
        elif recoverable is False:
            row["non_recoverable"] += _d(tax)
        else:
            row["input"] += _d(tax)
    for row in by_type.values():
        row["net"] = row["output"] - row["input"]
    vat = by_type.get("vat", {})
    total_output = sum((r["output"] for r in by_type.values()), ZERO)
    total_input = sum((r["input"] for r in by_type.values()), ZERO)

    # trend: last 12 months to `end`
    first = (end.replace(day=1) - timedelta(days=330)).replace(day=1)
    trend_rows = (await db.execute(select(TaxLedgerEntry.period, TaxLedgerEntry.direction, func.sum(TaxLedgerEntry.tax_amount))
                                   .where(*_ledger_cond(tenant_id, first, end, branch_ids), TaxLedgerEntry.recoverable.isnot(False))
                                   .group_by(TaxLedgerEntry.period, TaxLedgerEntry.direction))).all()
    months: dict[str, dict] = {}
    m = first
    while m <= end:
        months[m.strftime("%Y-%m")] = {"period": m.strftime("%Y-%m"), "label": m.strftime("%b %y"), "output": ZERO, "input": ZERO}
        m = (m + timedelta(days=32)).replace(day=1)
    for period, direction, amount in trend_rows:
        if period in months:
            months[period]["output" if direction == "output" else "input"] += _d(amount)
    for row in months.values():
        row["net"] = row["output"] - row["input"]

    # branch position
    from app.modules.tenants.models.branch import Branch
    branch_rows = (await db.execute(select(TaxLedgerEntry.branch_id, Branch.name, TaxLedgerEntry.direction, func.sum(TaxLedgerEntry.tax_amount))
                                    .outerjoin(Branch, Branch.id == TaxLedgerEntry.branch_id).where(*cond, TaxLedgerEntry.tax_type == "vat",
                                                                                                    TaxLedgerEntry.recoverable.isnot(False))
                                    .group_by(TaxLedgerEntry.branch_id, Branch.name, TaxLedgerEntry.direction))).all()
    branches: dict = {}
    for bid, name, direction, amount in branch_rows:
        b = branches.setdefault(str(bid) if bid else "", {"branch_id": bid, "name": name or "Head office / unassigned", "output": ZERO, "input": ZERO})
        b["output" if direction == "output" else "input"] += _d(amount)
    for b in branches.values():
        b["net"] = b["output"] - b["input"]

    # Lines that carry tax: a zero-tax line (an exempt sale, or a sale before VAT registration) is in the ledger, not in this short list.
    recent = (await db.execute(select(TaxLedgerEntry).where(TaxLedgerEntry.tenant_id == tenant_id, TaxLedgerEntry.tax_amount != 0,
                                                            *([TaxLedgerEntry.branch_id.in_(branch_ids)] if branch_ids is not None else []))
                               .order_by(TaxLedgerEntry.entry_no.desc()).limit(10))).scalars().all()

    out = {"start": start, "end": end, "kpis": {"output_tax": total_output, "input_tax": total_input, "net_tax": total_output - total_input,
                                                 "vat_output": vat.get("output", ZERO), "vat_input": vat.get("input", ZERO), "vat_net": vat.get("net", ZERO),
                                                 "non_recoverable": sum((r["non_recoverable"] for r in by_type.values()), ZERO),
                                                 "taxable_sales": vat.get("taxable", ZERO)},
           "by_type": sorted(by_type.values(), key=lambda r: r["tax_type"]), "trend": list(months.values()),
           "branches": sorted(branches.values(), key=lambda b: -b["net"]), "recent": [entry_dict(e) for e in recent],
           "obligations": [], "health": [], "pending": {}}
    if full:
        await operations.generate_periods(db, tenant_id)
        periods = (await db.execute(select(TaxPeriod).where(TaxPeriod.tenant_id == tenant_id, TaxPeriod.status != "closed")
                                    .order_by(TaxPeriod.payment_due.asc().nullslast(), TaxPeriod.start_date))).scalars().all()
        obligations = [await operations.period_dict(db, p) for p in periods]
        today = _today()
        out["obligations"] = [o for o in obligations if o["outstanding"] != 0 or o["end_date"] < today][:12]
        out["kpis"]["outstanding"] = sum((o["outstanding"] for o in obligations if o["outstanding"] > 0), ZERO)
        out["kpis"]["overdue"] = sum(1 for o in obligations if o["overdue"] or o["filing_overdue"])
        ytd = today.replace(month=1, day=1)
        out["kpis"]["paid_ytd"] = _d((await db.execute(select(func.sum(TaxPaymentRecord.amount)).where(
            TaxPaymentRecord.tenant_id == tenant_id, TaxPaymentRecord.status == "posted", TaxPaymentRecord.payment_date >= ytd))).scalar())
        nxt = next((o for o in obligations if o["outstanding"] > 0 and o["payment_due"] and o["payment_due"] >= today), None)
        out["kpis"]["next_due"] = {"label": f"{nxt['tax_type_label']} {nxt['label']}", "date": nxt["payment_due"], "amount": nxt["outstanding"]} if nxt else None
        out["health"] = await health(db, tenant_id)
        out["pending"] = {
            "rules": (await db.execute(select(func.count()).select_from(TaxRuleVersion).where(TaxRuleVersion.tenant_id == tenant_id, TaxRuleVersion.status == "pending_review"))).scalar_one(),
            "adjustments": (await db.execute(select(func.count()).select_from(TaxAdjustment).where(TaxAdjustment.tenant_id == tenant_id, TaxAdjustment.status == "pending"))).scalar_one(),
            "payments": (await db.execute(select(func.count()).select_from(TaxPaymentRecord).where(TaxPaymentRecord.tenant_id == tenant_id, TaxPaymentRecord.status == "pending"))).scalar_one(),
            "returns": (await db.execute(select(func.count()).select_from(TaxReturn).where(TaxReturn.tenant_id == tenant_id, TaxReturn.status == "under_review"))).scalar_one(),
        }
    return out


def entry_dict(e: TaxLedgerEntry) -> dict:
    return {"id": e.id, "entry_no": e.entry_no, "branch_id": e.branch_id, "event_type": e.event_type, "source_module": e.source_module,
            "source_type": e.source_type, "source_id": e.source_id, "source_reference": e.source_reference, "tax_type": e.tax_type,
            "tax_type_label": TAX_TYPE_LABELS.get(e.tax_type, e.tax_type), "direction": e.direction, "treatment": e.treatment, "tax_code": e.tax_code,
            "tax_rate": e.tax_rate, "rule_version_id": e.rule_version_id, "taxable_amount": e.taxable_amount, "tax_amount": e.tax_amount,
            "recoverable": e.recoverable, "journal_id": e.journal_id, "journal_reference": e.journal_reference, "transaction_date": e.transaction_date,
            "period": e.period, "reversal_of_id": e.reversal_of_id, "description": e.description, "status": e.status}


# ── Reports ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

REPORTS = {
    "vat-summary": "VAT summary (return view)",
    "output-tax": "Output tax by treatment and code",
    "input-tax": "Input tax: claimable and not claimable",
    "by-source": "Tax by source (sales, purchases, expenses, payroll…)",
    "by-branch": "Tax by branch",
    "by-rate": "Tax by rate and rule version",
    "withholding": "Withholding tax",
    "payroll": "Payroll taxes (PAYE and RSSB)",
    "liabilities": "Tax liabilities and obligations",
    "payments": "Tax payments",
    "filings": "Returns and filing history",
    "adjustments": "Tax adjustments",
    "reconciliation": "Reconciliation history",
}


async def report(db: AsyncSession, tenant_id: uuid.UUID, kind: str, start: date, end: date, branch_ids: list[uuid.UUID] | None) -> dict:
    """Every report returns {title, columns: [{key, label, numeric}], rows, totals}; the screen and the exports use the same."""
    if kind not in REPORTS:
        raise NotFoundError("Unknown report")
    if end < start or (end - start).days > 1100:
        raise ValidationError("Choose a range of up to three years, ending on or after it starts")

    def col(key, label, numeric=False):
        return {"key": key, "label": label, "numeric": numeric}

    def money(*keys):
        return [col(k, lbl, True) for k, lbl in keys]

    async def grouped(group_cols: list, *, extra=()):
        q = select(*group_cols, func.count(), func.sum(TaxLedgerEntry.taxable_amount), func.sum(TaxLedgerEntry.tax_amount)) \
            .where(*_ledger_cond(tenant_id, start, end, branch_ids), *extra).group_by(*group_cols).order_by(*group_cols)
        return (await db.execute(q)).all()

    if kind == "vat-summary":
        lines = await operations._return_lines(db, TaxPeriod(tenant_id=tenant_id, tax_type="vat", frequency="monthly", start_date=start, end_date=end,
                                                             opening_balance=0)) if branch_ids is None else None
        if lines is None:
            raise ValidationError("The VAT summary is business-wide: a business-wide finance account is needed")
        rows = [{"box": b, "label": lbl, "amount": a} for b, lbl, a in lines if b != "opening"]
        return {"title": REPORTS[kind], "columns": [col("label", "Line"), col("amount", "Amount", True)], "rows": rows, "totals": None}

    if kind in ("output-tax", "input-tax"):
        direction = "output" if kind == "output-tax" else "input"
        rows = []
        for tax_type, treatment, code, recoverable, n, base, tax in await grouped(
                [TaxLedgerEntry.tax_type, TaxLedgerEntry.treatment, TaxLedgerEntry.tax_code, TaxLedgerEntry.recoverable], extra=[TaxLedgerEntry.direction == direction]):
            rows.append({"tax_type": TAX_TYPE_LABELS.get(tax_type, tax_type), "treatment": (treatment or "not recorded").replace("_", " "), "tax_code": code or "—",
                         "claimable": "" if direction == "output" else ("No" if recoverable is False else "Yes"), "lines": n, "taxable": _d(base), "tax": _d(tax)})
        cols = [col("tax_type", "Tax"), col("treatment", "Treatment"), col("tax_code", "Code")] + ([col("claimable", "Claimable")] if direction == "input" else []) \
            + [col("lines", "Lines", True)] + money(("taxable", "Taxable amount"), ("tax", "Tax"))
        return _with_totals(REPORTS[kind], cols, rows, ("taxable", "tax"))

    if kind == "by-source":
        rows = [{"source": f"{mod} · {ev.replace('_', ' ')}", "tax_type": TAX_TYPE_LABELS.get(tt, tt), "direction": d, "lines": n, "taxable": _d(base), "tax": _d(tax)}
                for mod, ev, tt, d, n, base, tax in await grouped([TaxLedgerEntry.source_module, TaxLedgerEntry.event_type, TaxLedgerEntry.tax_type, TaxLedgerEntry.direction])]
        return _with_totals(REPORTS[kind], [col("source", "Source"), col("tax_type", "Tax"), col("direction", "Direction"), col("lines", "Lines", True)]
                            + money(("taxable", "Taxable amount"), ("tax", "Tax")), rows, ("taxable", "tax"))

    if kind == "by-branch":
        from app.modules.tenants.models.branch import Branch
        q = select(Branch.name, TaxLedgerEntry.tax_type, TaxLedgerEntry.direction, func.sum(TaxLedgerEntry.taxable_amount), func.sum(TaxLedgerEntry.tax_amount)) \
            .outerjoin(Branch, Branch.id == TaxLedgerEntry.branch_id).where(*_ledger_cond(tenant_id, start, end, branch_ids), TaxLedgerEntry.recoverable.isnot(False)) \
            .group_by(Branch.name, TaxLedgerEntry.tax_type, TaxLedgerEntry.direction).order_by(Branch.name)
        rows = [{"branch": name or "Head office / unassigned", "tax_type": TAX_TYPE_LABELS.get(tt, tt), "direction": d, "taxable": _d(base), "tax": _d(tax)}
                for name, tt, d, base, tax in (await db.execute(q)).all()]
        return _with_totals(REPORTS[kind], [col("branch", "Branch"), col("tax_type", "Tax"), col("direction", "Direction")]
                            + money(("taxable", "Taxable amount"), ("tax", "Tax")), rows, ("taxable", "tax"))

    if kind == "by-rate":
        rows = []
        versions = {v.id: v for v in (await db.execute(select(TaxRuleVersion).where(TaxRuleVersion.tenant_id == tenant_id))).scalars()}
        for tt, rate, vid, d, n, base, tax in await grouped([TaxLedgerEntry.tax_type, TaxLedgerEntry.tax_rate, TaxLedgerEntry.rule_version_id, TaxLedgerEntry.direction]):
            v = versions.get(vid)
            rows.append({"tax_type": TAX_TYPE_LABELS.get(tt, tt), "rate": f"{_d(rate)}%" if rate is not None else "—",
                         "rule": f"v{v.version} from {v.effective_from}" if v else "Before rule versions", "direction": d, "lines": n, "taxable": _d(base), "tax": _d(tax)})
        return _with_totals(REPORTS[kind], [col("tax_type", "Tax"), col("rate", "Rate"), col("rule", "Rule version"), col("direction", "Direction"), col("lines", "Lines", True)]
                            + money(("taxable", "Taxable amount"), ("tax", "Tax")), rows, ("taxable", "tax"))

    if kind in ("withholding", "payroll"):
        types = ("withholding",) if kind == "withholding" else ("paye", "rssb_employee", "rssb_employer")
        q = select(TaxLedgerEntry).where(*_ledger_cond(tenant_id, start, end, branch_ids), TaxLedgerEntry.tax_type.in_(types)).order_by(TaxLedgerEntry.transaction_date, TaxLedgerEntry.entry_no)
        rows = [{"date": e.transaction_date, "reference": e.source_reference or e.journal_reference, "tax_type": TAX_TYPE_LABELS.get(e.tax_type, e.tax_type),
                 "description": e.description, "rate": f"{_d(e.tax_rate)}%" if e.tax_rate is not None else "—", "taxable": _d(e.taxable_amount), "tax": _d(e.tax_amount)}
                for e in (await db.execute(q.limit(5000))).scalars()]
        return _with_totals(REPORTS[kind], [col("date", "Date"), col("reference", "Reference"), col("tax_type", "Tax"), col("description", "Description"), col("rate", "Rate")]
                            + money(("taxable", "Taxable amount"), ("tax", "Tax")), rows, ("taxable", "tax"))

    if branch_ids is not None:
        raise ValidationError("This report is business-wide: a business-wide finance account is needed")

    if kind == "liabilities":
        periods = (await db.execute(select(TaxPeriod).where(TaxPeriod.tenant_id == tenant_id, TaxPeriod.start_date <= end, TaxPeriod.end_date >= start)
                                    .order_by(TaxPeriod.start_date, TaxPeriod.tax_type))).scalars().all()
        rows = []
        for p in periods:
            d = await operations.period_dict(db, p)
            rows.append({"tax_type": d["tax_type_label"], "period": d["label"], "payment_due": d["payment_due"], "status": d["status"].replace("_", " "),
                         "amount_due": d["amount_due"], "paid": d["paid"], "outstanding": d["outstanding"]})
        return _with_totals(REPORTS[kind], [col("tax_type", "Tax"), col("period", "Period"), col("payment_due", "Payment due"), col("status", "Status")]
                            + money(("amount_due", "Amount due"), ("paid", "Paid"), ("outstanding", "Outstanding")), rows, ("amount_due", "paid", "outstanding"))

    if kind == "payments":
        pays = (await db.execute(select(TaxPaymentRecord).where(TaxPaymentRecord.tenant_id == tenant_id, TaxPaymentRecord.payment_date >= start,
                                                                TaxPaymentRecord.payment_date <= end).order_by(TaxPaymentRecord.payment_date))).scalars().all()
        rows = [{"date": p.payment_date, "reference": p.reference, "tax_type": TAX_TYPE_LABELS.get(p.tax_type, p.tax_type), "method": p.payment_method.replace("_", " "),
                 "bank_reference": p.payment_reference or "", "status": p.status, "amount": _d(p.amount) if p.status == "posted" else ZERO} for p in pays]
        return _with_totals(REPORTS[kind], [col("date", "Date"), col("reference", "Reference"), col("tax_type", "Tax"), col("method", "Method"),
                                            col("bank_reference", "Bank / authority ref."), col("status", "Status"), col("amount", "Amount (posted)", True)], rows, ("amount",))

    if kind == "filings":
        rets = (await db.execute(select(TaxReturn, TaxPeriod).join(TaxPeriod, TaxPeriod.id == TaxReturn.period_id).where(
            TaxReturn.tenant_id == tenant_id, TaxPeriod.start_date <= end, TaxPeriod.end_date >= start).order_by(TaxPeriod.start_date))).all()
        rows = [{"reference": r.reference, "tax_type": TAX_TYPE_LABELS.get(p.tax_type, p.tax_type), "period": operations._label(p), "filing_due": p.filing_due,
                 "filed_at": r.filed_at, "submission_reference": r.submission_reference or "", "status": r.status.replace("_", " "),
                 "on_time": "" if not r.filed_at or not p.filing_due else ("Yes" if r.filed_at <= p.filing_due else "Late"), "net_tax": _d(r.net_tax)} for r, p in rets]
        return _with_totals(REPORTS[kind], [col("reference", "Return"), col("tax_type", "Tax"), col("period", "Period"), col("filing_due", "Due"), col("filed_at", "Filed"),
                                            col("submission_reference", "Submission ref."), col("status", "Status"), col("on_time", "On time"), col("net_tax", "Net tax", True)], rows, ("net_tax",))

    if kind == "adjustments":
        adjs = (await db.execute(select(TaxAdjustment).where(TaxAdjustment.tenant_id == tenant_id, TaxAdjustment.adjustment_date >= start,
                                                             TaxAdjustment.adjustment_date <= end).order_by(TaxAdjustment.adjustment_date))).scalars().all()
        rows = [{"date": a.adjustment_date, "reference": a.reference, "type": a.adjustment_type.replace("_", " "), "tax_type": TAX_TYPE_LABELS.get(a.tax_type, a.tax_type),
                 "direction": a.direction, "reason": a.reason, "status": a.status, "amount": _d(a.amount)} for a in adjs]
        return _with_totals(REPORTS[kind], [col("date", "Date"), col("reference", "Reference"), col("type", "Type"), col("tax_type", "Tax"), col("direction", "Direction"),
                                            col("reason", "Reason"), col("status", "Status"), col("amount", "Amount", True)], rows, None)

    runs = (await db.execute(select(TaxReconciliation).where(TaxReconciliation.tenant_id == tenant_id, TaxReconciliation.start_date <= end,
                                                             TaxReconciliation.end_date >= start).order_by(TaxReconciliation.created_at.desc()))).scalars().all()
    rows = [{"run_at": r.created_at.date() if r.created_at else None, "range": f"{r.start_date} → {r.end_date}", "status": r.status,
             "critical": r.summary.get("critical", 0), "warnings": r.summary.get("warnings", 0), "open": reconciliation_dict(r)["open"]} for r in runs]
    return {"title": REPORTS[kind], "columns": [col("run_at", "Run on"), col("range", "Dates"), col("status", "Status"), col("critical", "Critical", True),
                                                col("warnings", "Warnings", True), col("open", "Unresolved", True)], "rows": rows, "totals": None}


def _with_totals(title: str, columns: list[dict], rows: list[dict], keys) -> dict:
    totals = {k: sum((r[k] for r in rows), ZERO) for k in keys} if keys else None
    return {"title": title, "columns": columns, "rows": rows, "totals": totals}


async def tax_code_names(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, str]:
    return dict((await db.execute(select(TaxCode.code, TaxCode.name).where(TaxCode.tenant_id == tenant_id))).all())


__all__ = ["REPORTS", "dashboard", "entry_dict", "health", "reconciliation_dict", "report", "resolve_finding", "run_reconciliation"]
