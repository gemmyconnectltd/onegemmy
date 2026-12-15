"""Conversion costing: labour, machine and overhead rates, and what each output run absorbs (businesses with "Labour, machine and
overhead costs" switched on).

A run's conversion cost moves into work in progress and then into the output, like its materials:
    Dr 1220 Work in Progress / Cr 5860 Production Labour Applied, 5861 Machine Cost Applied, 5862 Manufacturing Overhead Applied.
The "applied" accounts are expense accounts that carry a credit: the wages, power and rent themselves are still booked as expenses when
paid (5300 Salaries, 5200 Utilities...), and the applied credit moves the share that went into products onto the balance sheet, so it
reaches cost of goods sold when the products are sold. Rent and utilities accounts are never credited directly.

Rates: per hour (labour, machine time), per unit produced, per order, or a percentage of the run's material cost. Rates marked
auto-apply are added to every run without being entered (typical for overheads); others are entered with the run (hours worked).
"""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.modules.manufacturing.models.execution import COST_BASES, COST_KINDS, CostRate

ZERO = Decimal(0)
APPLIED_ACCOUNTS = {
    "labour": ("5860", "Production Labour Applied"),
    "machine": ("5861", "Machine Cost Applied"),
    "overhead": ("5862", "Manufacturing Overhead Applied"),
}
REWORK_ACCOUNT = ("5870", "Rework Cost")


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


async def ensure_accounts(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """The applied-cost and rework accounts a manufacturer needs once it costs labour, machines and overheads or reworks batches."""
    from app.modules.accounting.models.account import Account
    from app.modules.accounting.repository import AccountRepository
    from app.modules.accounting.service import pnl_sections
    repo = AccountRepository(db)
    for code, name in (*APPLIED_ACCOUNTS.values(), REWORK_ACCOUNT):
        if await repo.get_by_code(tenant_id, code) is None:
            await repo.save(Account(tenant_id=tenant_id, code=code, name=name, type="Expense", normal_balance="debit",
                                    pnl_section=pnl_sections.section("Expense", code, None)))


# ── Rates ────────────────────────────────────────────────────────────────────

def _check(kind: str, basis: str, rate) -> None:
    if kind not in COST_KINDS:
        raise ValidationError(f"Cost type must be one of: {', '.join(COST_KINDS)}")
    if basis not in COST_BASES:
        raise ValidationError(f"Basis must be one of: {', '.join(COST_BASES)}")
    if _d(rate) < 0:
        raise ValidationError("A rate can't be negative")
    if basis == "percent_of_material" and _d(rate) > 1000:
        raise ValidationError("A percentage of material cost above 1000% is almost certainly a typing mistake")


async def list_rates(db: AsyncSession, tenant_id: uuid.UUID, *, active_only: bool = False) -> list[CostRate]:
    stmt = select(CostRate).where(CostRate.tenant_id == tenant_id)
    if active_only:
        stmt = stmt.where(CostRate.is_active.is_(True))
    return list((await db.execute(stmt.order_by(CostRate.kind, CostRate.name))).scalars().all())


async def get_rate(db: AsyncSession, tenant_id: uuid.UUID, rate_id: uuid.UUID) -> CostRate:
    rate = await db.get(CostRate, rate_id)
    if rate is None or rate.tenant_id != tenant_id:
        raise NotFoundError("Cost rate not found")
    return rate


async def save_rate(db: AsyncSession, tenant_id: uuid.UUID, data: dict, rate_id: uuid.UUID | None = None, actor_id: uuid.UUID | None = None) -> CostRate:
    """Create or change a rate. A changed rate applies to runs recorded from now on; runs already recorded keep the amounts they posted."""
    from app.modules.manufacturing.service.settings import require
    await require(db, tenant_id, "conversion_costing")
    rate = await get_rate(db, tenant_id, rate_id) if rate_id else CostRate(tenant_id=tenant_id)
    merged = {"kind": rate.kind, "basis": rate.basis, "rate": rate.rate, **{k: v for k, v in data.items() if v is not None or k in ("work_centre_id", "branch_id")}}
    _check(merged["kind"], merged["basis"], merged["rate"])
    if not (merged.get("name") or rate.name):
        raise ValidationError("Name the rate (e.g. Machine operator, Oven power, Factory rent)")
    for key in ("kind", "name", "basis", "rate", "work_centre_id", "branch_id", "auto_apply", "is_active"):
        if key in merged and (key in data or rate_id is None):
            setattr(rate, key, merged[key])
    if rate_id is None:
        db.add(rate)
    await db.flush()
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=tenant_id, actor_user_id=actor_id, actor_name=None, action="manufacturing.cost_rate", entity_type="cost_rate",
                       entity_id=str(rate.id), summary=f"Cost rate {rate.name}: {rate.kind} {rate.rate} {rate.basis}")
    return rate
