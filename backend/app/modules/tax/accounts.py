"""Which chart-of-accounts account each tax posting uses. A business can point a purpose at another account of the right type
(Settings › Accounting mappings); otherwise the default code is used, created from the default chart when missing.
Sales, returns, purchases, supplier returns, expenses, payroll, tax payments and adjustments all resolve their tax accounts here,
so a remapped account is used everywhere at once."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# purpose: (default code, label, account type, side the tax sits on, tax type, direction)
PURPOSES: dict[str, tuple[str, str, str, str, str | None, str | None]] = {
    "output_vat": ("2100", "Output VAT payable", "Liabilities", "credit", "vat", "output"),
    "input_vat": ("1150", "Input VAT recoverable", "Assets", "debit", "vat", "input"),
    "withholding_payable": ("2180", "Withholding tax payable", "Liabilities", "credit", "withholding", "output"),
    "withholding_receivable": ("1160", "Withholding tax receivable (credits)", "Assets", "debit", "withholding", "input"),
    "paye": ("2160", "PAYE payable", "Liabilities", "credit", "paye", "output"),
    "rssb": ("2170", "RSSB contributions payable", "Liabilities", "credit", "rssb_employee", "output"),
    "excise": ("2190", "Excise duty payable", "Liabilities", "credit", "excise", "output"),
    "corporate_income": ("2195", "Corporate income tax payable", "Liabilities", "credit", "corporate_income", "output"),
    "employer_contributions": ("5310", "Employer social contributions (expense)", "Expense", "debit", None, None),
    "non_recoverable": ("5650", "Non-recoverable tax (expense)", "Expense", "debit", None, None),
}
# The liability or asset an obligation of each tax type is settled against (tax payments).
SETTLEMENT = {"vat": "output_vat", "withholding": "withholding_payable", "paye": "paye", "rssb_employee": "rssb", "rssb_employer": "rssb",
              "excise": "excise", "corporate_income": "corporate_income"}
# Purposes whose account balances are tax balances (read by the ledger and reconciliation).
TAX_BALANCE_PURPOSES = tuple(p for p, v in PURPOSES.items() if v[4] is not None)


async def mapping(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, uuid.UUID]:
    from app.modules.tax.models import TaxAccountMapping
    rows = (await db.execute(select(TaxAccountMapping.purpose, TaxAccountMapping.account_id).where(TaxAccountMapping.tenant_id == tenant_id))).all()
    return dict(rows)


async def account_id(db: AsyncSession, tenant_id: uuid.UUID, purpose: str) -> uuid.UUID:
    """The account for a purpose: the mapped one, else the default code (created from the default chart if missing)."""
    from app.core.exceptions import ValidationError
    from app.modules.accounting.models.account import Account
    from app.modules.accounting.service.transaction import _get_account_by_code
    mapped = (await mapping(db, tenant_id)).get(purpose)
    if mapped is not None:
        acc = await db.get(Account, mapped)
        if acc is not None and acc.tenant_id == tenant_id and acc.is_active:
            return acc.id
        raise ValidationError(f"The account mapped to {PURPOSES[purpose][1]} is missing or inactive. Fix it in Tax Management › Settings.")
    found = await _get_account_by_code(db, tenant_id, PURPOSES[purpose][0])
    if found is None:
        raise ValidationError(f"Account {PURPOSES[purpose][0]} ({PURPOSES[purpose][1]}) is missing from the chart of accounts")
    return found


async def account_code(db: AsyncSession, tenant_id: uuid.UUID, purpose: str) -> str:
    """The code of the account for a purpose (system journals post by code)."""
    from app.modules.accounting.models.account import Account
    mapped = (await mapping(db, tenant_id)).get(purpose)
    if mapped is None:
        return PURPOSES[purpose][0]
    acc = await db.get(Account, mapped)
    return acc.code if acc is not None and acc.tenant_id == tenant_id else PURPOSES[purpose][0]


async def tax_accounts(db: AsyncSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, str]:
    """Every account that holds a tax balance → its purpose: the mapped accounts and the default ones (journals posted before a
    remapping stay on the default account)."""
    from app.modules.accounting.models.account import Account
    out: dict[uuid.UUID, str] = {}
    codes = {PURPOSES[p][0]: p for p in TAX_BALANCE_PURPOSES}
    for acc_id, code in (await db.execute(select(Account.id, Account.code).where(Account.tenant_id == tenant_id, Account.code.in_(codes)))).all():
        out[acc_id] = codes[code]
    for purpose, acc_id in (await mapping(db, tenant_id)).items():
        if purpose in TAX_BALANCE_PURPOSES:
            out[acc_id] = purpose
    return out


async def describe(db: AsyncSession, tenant_id: uuid.UUID) -> list[dict]:
    """Each purpose with the account it uses now and whether that account is usable (for Settings and the health check)."""
    from app.modules.accounting.models.account import Account
    mapped = await mapping(db, tenant_id)
    out = []
    for purpose, (code, label, kind, side, tax_type, _direction) in PURPOSES.items():
        acc = None
        if purpose in mapped:
            acc = await db.get(Account, mapped[purpose])
        else:
            acc = (await db.execute(select(Account).where(Account.tenant_id == tenant_id, Account.code == code))).scalar_one_or_none()
        problem = None
        if acc is None:
            problem = None if purpose not in mapped else "The mapped account no longer exists"
        elif not acc.is_active:
            problem = "The account is inactive"
        elif acc.type != kind:
            problem = f"Expected a {kind} account, this one is {acc.type}"
        out.append({"purpose": purpose, "label": label, "default_code": code, "account_type": kind, "side": side, "tax_type": tax_type,
                    "mapped": purpose in mapped, "account_id": acc.id if acc else None, "account_code": acc.code if acc else code,
                    "account_name": acc.name if acc else f"{label} (created on first use)", "problem": problem})
    return out


async def set_mapping(db: AsyncSession, tenant_id: uuid.UUID, purpose: str, account: uuid.UUID | None) -> None:
    from app.core.exceptions import ValidationError
    from app.modules.accounting.models.account import Account
    from app.modules.tax.models import TaxAccountMapping
    if purpose not in PURPOSES:
        raise ValidationError("Unknown account purpose")
    row = (await db.execute(select(TaxAccountMapping).where(TaxAccountMapping.tenant_id == tenant_id, TaxAccountMapping.purpose == purpose))).scalar_one_or_none()
    if account is None:
        if row is not None:
            await db.delete(row)
        return
    acc = await db.get(Account, account)
    if acc is None or acc.tenant_id != tenant_id:
        raise ValidationError("Account not found")
    if not acc.is_active:
        raise ValidationError("Choose an active account")
    if acc.type != PURPOSES[purpose][2]:
        raise ValidationError(f"{PURPOSES[purpose][1]} must be a {PURPOSES[purpose][2]} account")
    if row is None:
        db.add(TaxAccountMapping(tenant_id=tenant_id, purpose=purpose, account_id=acc.id))
    else:
        row.account_id = acc.id
