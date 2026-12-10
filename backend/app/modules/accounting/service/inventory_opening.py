"""Inventory in the ledger for every business: the per-branch reconciliation and the opening-balance backfill.

Stock value (the subledger) is what each warehouse holds × the item's unit cost (a variant's own cost, else the product's), from the
stock ledger. The GL side is the balance of the inventory accounts (1200 Inventory; for a manufacturer also 1210 Raw materials &
packaging, by item type) on journals tagged with that branch. A warehouse's stock belongs to the branch that owns it, or, for a shared
warehouse, to the one branch that sells from it (`Layout.serves`).

The backfill brings the two together without editing anything posted:

1. Branch attribution. Older inventory journals carry no branch (sales made before branches, stock changes from the product form).
   Each is attributed to its branch (the order's branch, the branch recorded in the product's audit entry, else the main branch) and
   moved there by a pair of journals against Opening Balance Equity (one without a branch, one with it), net zero for the business.
2. Opening balances. Per branch, the difference between stock value and GL inventory is posted as Dr Inventory / Cr Opening Balance
   Equity, one journal per warehouse (its share of the branch's difference, by stock value), dated when the business started
   recording stock movements (or the first open day after a closed period), source reference `OB-{business}-{warehouse}-{account}`.

Run again, both steps find nothing left to post. Finished goods on hold (1230) are not kept in warehouses; a manufacturer's 1230 is
reconciled against its batches by `manufacturing.service.costing.inventory_reconciliation` and is left alone here.
"""
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.accounting.models import Account, Transaction, TransactionLine
from app.modules.accounting.service.transaction import inventory_account, post_journal
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.warehouse import StockMovement, Warehouse

ZERO = Decimal(0)
CENT = Decimal("0.01")
NAMES = {"1200": "Inventory", "1210": "Raw Materials & Packaging Inventory"}
EQUITY = ("3050", "Opening Balance Equity")
NO_BRANCH = "none"


def _d(v: Any) -> Decimal:
    return Decimal(str(v if v is not None else 0))


def _short(value: Any) -> str:
    return str(value).replace("-", "")[:8] if value else NO_BRANCH


async def _branches(db: AsyncSession, tenant_id: uuid.UUID) -> tuple[dict[uuid.UUID, str], uuid.UUID | None]:
    from app.modules.tenants.models import Branch
    rows = (await db.execute(select(Branch.id, Branch.name, Branch.is_main).where(Branch.tenant_id == tenant_id)
                             .order_by(Branch.is_main.desc(), Branch.created_at))).all()
    return {r.id: r.name for r in rows}, (rows[0].id if rows else None)


async def stock_value(db: AsyncSession, tenant_id: uuid.UUID) -> tuple[dict[tuple[Any, str], Decimal], dict[Any, Any], bool]:
    """({(warehouse id, account code): value}, {warehouse id: branch id or None}, uses warehouses), valued exactly as the Inventory
    valuation report values stock (quantity × the product's or variant's cost). Without warehouses the business keeps one
    company-wide figure per product: the key is then (None, code)."""
    from app.modules.inventory.models.batch import InventoryBatch
    from app.modules.inventory.service.branch_inventory import layout
    from app.modules.inventory.service.branch_stock import stock_in
    from app.modules.inventory.service.valuation import inventory_valuation
    from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile
    types = {pid: t for pid, t in (await db.execute(select(Product.id, Product.item_type).where(Product.tenant_id == tenant_id))).all()}
    # A batch-tracked SKU's sellable stock is valued at its released batches' cost (what a sale credits), not the catalogue cost.
    tracked = select(ManufacturingSkuProfile.product_id).where(ManufacturingSkuProfile.tenant_id == tenant_id,
                                                               ManufacturingSkuProfile.batch_tracking.is_(True), ManufacturingSkuProfile.is_active.is_(True))
    batch_cost = {pid: (_d(v) / _d(q)) for pid, q, v in (await db.execute(
        select(InventoryBatch.product_id, func.sum(InventoryBatch.quantity_remaining), func.sum(InventoryBatch.quantity_remaining * InventoryBatch.unit_cost))
        .where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.status == "released", InventoryBatch.product_id.in_(tracked))
        .group_by(InventoryBatch.product_id))).all() if q}
    out: dict[tuple[Any, str], Decimal] = defaultdict(lambda: ZERO)

    async def add(warehouse_id, quantities) -> None:
        report = await inventory_valuation(db, tenant_id, quantities)
        for line in report.lines:
            value = _d(line.cost_value)
            if line.product_id in batch_cost:
                value = (_d(line.stock) * batch_cost[line.product_id]).quantize(CENT)
            out[(warehouse_id, inventory_account(types.get(line.product_id))[0])] += value

    lay = await layout(db, tenant_id)
    if lay is None:
        await add(None, None)
        return dict(out), {None: None}, False
    places = (await db.execute(select(Warehouse.id).where(Warehouse.tenant_id == tenant_id).order_by(Warehouse.created_at))).scalars().all()
    for w in places:
        await add(w, await stock_in(db, tenant_id, {w}))
    return dict(out), {w: lay.owner.get(w) or lay.serves.get(w) for w in places}, True


async def gl_inventory(db: AsyncSession, tenant_id: uuid.UUID) -> dict[tuple[Any, str], Decimal]:
    """{(branch id or None, account code): debit − credit} on the inventory accounts."""
    rows = (await db.execute(
        select(Transaction.branch_id, Account.code,
               func.sum(case((TransactionLine.type == "debit", TransactionLine.amount), else_=-TransactionLine.amount)))
        .join(Transaction, Transaction.id == TransactionLine.transaction_id).join(Account, Account.id == TransactionLine.account_id)
        .where(Transaction.tenant_id == tenant_id, Transaction.status == "Posted", Account.code.in_(list(NAMES)))
        .group_by(Transaction.branch_id, Account.code))).all()
    return {(b, c): _d(v) for b, c, v in rows}


async def reconciliation(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """Stock value against GL inventory, per branch and account and for the whole business."""
    values, branch_of, uses = await stock_value(db, tenant_id)
    gl = await gl_inventory(db, tenant_id)
    names, _main = await _branches(db, tenant_id)
    target: dict[tuple[Any, str], Decimal] = defaultdict(lambda: ZERO)
    for (warehouse_id, code), value in values.items():
        target[(branch_of.get(warehouse_id), code)] += value
    keys = sorted(set(target) | set(gl), key=lambda k: (names.get(k[0], "~" if k[0] else "~~"), k[1]))
    rows = [{"branch_id": b, "branch": names.get(b, "No branch") if b else "No branch", "account": code, "stock_value": float(target.get((b, code), ZERO)),
             "gl": float(gl.get((b, code), ZERO)), "difference": float(target.get((b, code), ZERO) - gl.get((b, code), ZERO))} for b, code in keys]
    total_stock, total_gl = sum(target.values(), ZERO), sum(gl.values(), ZERO)
    return {"uses_warehouses": uses, "rows": rows,
            "total": {"stock_value": float(total_stock), "gl": float(total_gl), "difference": float(total_stock - total_gl)}}


async def _attribution(db: AsyncSession, tenant_id: uuid.UUID, main: uuid.UUID | None) -> dict[tuple[uuid.UUID, str], Decimal]:
    """{(branch, code): amount} for inventory journals without a branch, by where they happened."""
    from app.modules.audit.models import AuditLog
    from app.modules.sales.models.order import Order
    lines = (await db.execute(
        select(Transaction.id, Transaction.order_id, Transaction.created_at, Transaction.client_reference, Account.code,
               func.sum(case((TransactionLine.type == "debit", TransactionLine.amount), else_=-TransactionLine.amount)))
        .join(Transaction, Transaction.id == TransactionLine.transaction_id).join(Account, Account.id == TransactionLine.account_id)
        .where(Transaction.tenant_id == tenant_id, Transaction.status == "Posted", Transaction.branch_id.is_(None), Account.code.in_(list(NAMES)))
        .group_by(Transaction.id, Account.code))).all()
    out: dict[tuple[uuid.UUID, str], Decimal] = defaultdict(lambda: ZERO)
    for txn_id, order_id, created_at, ref, code, amount in lines:
        if (ref or "").startswith(("OB-", "OBR-")):
            continue
        branch = None
        if order_id:
            branch = (await db.execute(select(Order.branch_id).where(Order.id == order_id))).scalar_one_or_none()
        if branch is None and (ref or "").startswith("stk:"):
            # The product audit entry written with the same stock change names its branch.
            changes = (await db.execute(select(AuditLog.changes).where(
                AuditLog.tenant_id == tenant_id, AuditLog.entity_type == "product", AuditLog.action.in_(("product.adjusted", "product.restocked")),
                AuditLog.created_at.between(created_at - timedelta(seconds=5), created_at + timedelta(seconds=5)))
                .order_by(func.abs(func.extract("epoch", AuditLog.created_at - created_at))).limit(1))).scalar_one_or_none()
            if changes and changes.get("branch_id"):
                branch = uuid.UUID(changes["branch_id"])
        branch = branch or main
        if branch is not None:
            out[(branch, code)] += _d(amount)
    return out


async def _attributed_so_far(db: AsyncSession, tenant_id: uuid.UUID) -> dict[tuple[uuid.UUID, str], Decimal]:
    rows = (await db.execute(
        select(Transaction.branch_id, Account.code,
               func.sum(case((TransactionLine.type == "debit", TransactionLine.amount), else_=-TransactionLine.amount)))
        .join(Transaction, Transaction.id == TransactionLine.transaction_id).join(Account, Account.id == TransactionLine.account_id)
        .where(Transaction.tenant_id == tenant_id, Transaction.client_reference.like("OBR-%"), Transaction.branch_id.is_not(None),
               Account.code.in_(list(NAMES)))
        .group_by(Transaction.branch_id, Account.code))).all()
    return {(b, c): _d(v) for b, c, v in rows}


async def _next_ref(db: AsyncSession, tenant_id: uuid.UUID, base: str) -> str:
    taken = set((await db.execute(select(Transaction.client_reference).where(
        Transaction.tenant_id == tenant_id, Transaction.client_reference.like(f"{base}%")))).scalars().all())
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


async def _opening_date(db: AsyncSession, tenant_id: uuid.UUID):
    from app.modules.accounting.models.workspace import AccountingPreference
    start = (await db.execute(select(func.min(StockMovement.created_at)).where(StockMovement.tenant_id == tenant_id))).scalar_one()
    day = (start or datetime.now(UTC)).date()
    locked = await db.scalar(select(AccountingPreference.locked_through).where(AccountingPreference.tenant_id == tenant_id))
    if locked is not None and day <= locked:
        day = locked + timedelta(days=1)
    return day


async def backfill(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """Branch attribution, then one opening-balance journal per warehouse and account. Returns what it posted. Caller commits."""
    names, main = await _branches(db, tenant_id)
    posted: list[dict] = []
    values, branch_of, uses = await stock_value(db, tenant_id)
    t8 = _short(tenant_id)
    # 1. Inventory journals without a branch move to the branch they belong to (only where branches keep their own stock).
    if uses and names:
        owed = await _attribution(db, tenant_id, main)
        done = await _attributed_so_far(db, tenant_id)
        today = datetime.now(UTC).date()
        for (branch, code), amount in sorted(owed.items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
            move = (amount - done.get((branch, code), ZERO)).quantize(CENT)
            if move == 0:
                continue
            ref = await _next_ref(db, tenant_id, f"OBR-{t8}-{_short(branch)}-{code}")
            label = NAMES[code]
            into, out_of = ("debit", "credit") if move > 0 else ("credit", "debit")
            what = f"Inventory journals recorded without a branch, attributed to {names.get(branch, 'the main branch')}"
            await post_journal(db, tenant_id, None, type="adjustment", description=f"{what} (taken off the no-branch books)", posting_date=today,
                               client_reference=f"{ref}-x", lines=[(code, label, out_of, abs(move), what), (*EQUITY, into, abs(move), what)])
            await post_journal(db, tenant_id, None, type="adjustment", description=what, posting_date=today, branch_id=branch, client_reference=ref,
                               lines=[(code, label, into, abs(move), what), (*EQUITY, out_of, abs(move), what)])
            posted.append({"kind": "branch attribution", "branch": names.get(branch), "account": code, "amount": float(move)})
        await db.flush()
    # 2. Opening balances: per branch, stock value − GL inventory, shared out over the branch's warehouses by stock value.
    gl = await gl_inventory(db, tenant_id)
    by_branch: dict[tuple[Any, str], list[tuple[Any, Decimal]]] = defaultdict(list)
    for (warehouse_id, code), value in values.items():
        by_branch[(branch_of.get(warehouse_id), code)].append((warehouse_id, value))
    for key in gl:
        by_branch.setdefault(key, [])
    on = await _opening_date(db, tenant_id)
    places = {w: n for w, n in (await db.execute(select(Warehouse.id, Warehouse.code).where(Warehouse.tenant_id == tenant_id))).all()}
    for (branch, code), stores in sorted(by_branch.items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
        diff = (sum((v for _, v in stores), ZERO) - gl.get((branch, code), ZERO)).quantize(CENT)
        if diff == 0:
            continue
        if not stores:  # GL inventory on a branch with no warehouse of its own: booked against the branch itself
            stores = [(None, ZERO)]
        total = sum((v for _, v in stores), ZERO)
        stores = sorted(stores, key=lambda s: -s[1])
        shares, left = [], diff
        for i, (warehouse_id, value) in enumerate(stores):
            part = left if i == len(stores) - 1 else (diff * value / total).quantize(CENT) if total else ZERO
            left -= part
            shares.append((warehouse_id, part))
        for warehouse_id, part in shares:
            if part == 0:
                continue
            label = NAMES[code]
            where = places.get(warehouse_id) or names.get(branch) or "the business"
            what = f"Opening stock balance: {where}"
            side, other = ("debit", "credit") if part > 0 else ("credit", "debit")
            ref = await _next_ref(db, tenant_id, f"OB-{t8}-{_short(warehouse_id) if warehouse_id else _short(branch)}-{code}")
            await post_journal(db, tenant_id, None, type="adjustment", description=f"{what} (stock at cost not yet in the books)", posting_date=on,
                               branch_id=branch, client_reference=ref,
                               lines=[(code, label, side, abs(part), what), (*EQUITY, other, abs(part), "Stock on hand when recording started")])
            posted.append({"kind": "opening balance", "warehouse": where, "branch": names.get(branch) if branch else None, "account": code,
                           "amount": float(part), "date": on.isoformat()})
    return {"posted": posted}
