"""Where the other modules ask the tax engine: expenses (VAT and withholding on a supplier invoice) and payroll (PAYE and RSSB).

Rates always come from the approved rule version in force on the document's date; a statutory tax with no approved version is
never calculated (the expense or payslip says so instead of guessing a rate).
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.modules.tax import engine
from app.modules.tax.models import TaxCode
from app.modules.tax.rules import as_rule, type_version, version_for

ZERO = Decimal(0)


async def _code(db: AsyncSession, tenant_id: uuid.UUID, code: str, tax_type: str) -> TaxCode:
    found = (await db.execute(select(TaxCode).where(TaxCode.tenant_id == tenant_id, TaxCode.code == code))).scalar_one_or_none()
    if found is None or not found.is_active:
        raise ValidationError(f"Tax code {code} does not exist or is switched off")
    if found.tax_type != tax_type:
        raise ValidationError(f"Tax code {code} is not a {tax_type.replace('_', ' ')} code")
    return found


async def price_expense(db: AsyncSession, tenant_id: uuid.UUID, exp) -> None:
    """Fill an expense's VAT and withholding from its codes, at the rates in force on its date. The expense amount includes
    VAT (it is what the supplier's invoice totals); withholding is worked out on the amount before VAT."""
    from app.modules.tax.service import context
    on: date = exp.expense_date
    amount = engine.money(exp.amount)
    if exp.tax_code:
        code = await _code(db, tenant_id, exp.tax_code, "vat")
        version = await version_for(db, tenant_id, code.code, on)
        if version is None:
            raise ValidationError(f"Tax code {code.code} has no approved rate on {on.isoformat()}")
        rate = Decimal(str(version.rate or 0)) if code.treatment == engine.STANDARD else ZERO
        tax = engine.money(amount * rate / (100 + rate)) if rate else ZERO
        exp.tax_treatment, exp.tax_rate, exp.tax_amount, exp.taxable_amount = code.treatment, rate, tax, amount - tax
        exp.tax_rule_version_id = version.id
        registered = (await context(db, tenant_id, on)).registered
        if not registered or tax == 0:
            exp.vat_recoverable = False if tax else None
        elif exp.vat_recoverable is None:
            exp.vat_recoverable = code.recoverable is not False
    else:
        exp.tax_treatment = exp.tax_rate = exp.tax_amount = exp.taxable_amount = exp.tax_rule_version_id = None
        exp.vat_recoverable = None
    if exp.withholding_code:
        code = await _code(db, tenant_id, exp.withholding_code, "withholding")
        version = await version_for(db, tenant_id, code.code, on)
        if version is None:
            raise ValidationError(f"Withholding code {code.code} has no approved rule on {on.isoformat()}: it is pending review, "
                                  "so nothing can be withheld with it yet")
        result = engine.apply_rule(Decimal(str(exp.taxable_amount if exp.taxable_amount is not None else amount)), as_rule(code, version))
        if result.tax >= amount:
            raise ValidationError("The withholding is more than the expense")
        exp.withholding_rate, exp.withholding_amount, exp.withholding_rule_version_id = result.rate, result.tax, version.id
    else:
        exp.withholding_rate = exp.withholding_amount = exp.withholding_rule_version_id = None


def expense_base_taxes(exp) -> tuple[Decimal, Decimal]:
    """(recoverable input VAT, withholding) of an expense in the business's base currency, for its journal."""
    rate = Decimal(str(exp.exchange_rate or 1))
    vat = engine.money(Decimal(str(exp.tax_amount)) * rate) if exp.tax_amount and exp.vat_recoverable else ZERO
    wht = engine.money(Decimal(str(exp.withholding_amount)) * rate) if exp.withholding_amount else ZERO
    return vat, wht


def _period_end(period: str) -> date:
    year, month = (int(x) for x in period.split("-"))
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    from datetime import timedelta
    return nxt - timedelta(days=1)


async def price_payroll(db: AsyncSession, tenant_id: uuid.UUID, entry) -> None:
    """PAYE and RSSB on a payroll entry from the approved rules in force at the end of its period. Without approved rules the
    statutory figures stay 0 and the entry says not_configured: HR's own deductions are all that is deducted."""
    on = _period_end(entry.period)
    gross = engine.money(Decimal(str(entry.base_salary or 0)) + Decimal(str(entry.bonus or 0)))
    paye = await type_version(db, tenant_id, "paye", on)
    employee = await type_version(db, tenant_id, "rssb_employee", on)
    employer = await type_version(db, tenant_id, "rssb_employer", on)
    entry.paye = engine.apply_rule(gross, as_rule(*paye)).tax if paye else ZERO
    entry.paye_code = paye[0].code if paye else None
    entry.paye_rule_version_id = paye[1].id if paye else None
    entry.rssb_employee = engine.apply_rule(gross, as_rule(*employee)).tax if employee else ZERO
    entry.rssb_employer = engine.apply_rule(gross, as_rule(*employer)).tax if employer else ZERO
    entry.rssb_rule_version_ids = {k: str(v[1].id) for k, v in (("employee", employee), ("employer", employer)) if v} or None
    entry.statutory_status = "calculated" if (paye or employee or employer) else "not_configured"
    other = engine.money(Decimal(str(entry.other_deductions or 0)))
    entry.deductions = other + Decimal(str(entry.paye)) + Decimal(str(entry.rssb_employee))
    entry.net_pay = gross - Decimal(str(entry.deductions))
    if entry.net_pay < 0:
        raise ValidationError("Deductions are more than the gross pay")
