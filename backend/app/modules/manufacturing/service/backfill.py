"""One-off repair of existing data for the quality gate and the inventory ledger, safe to run again (deploys run it after migrations).

For every business:
  * the chart of accounts gains the accounts the inventory postings use (WIP, raw materials & packaging, finished goods on hold,
    production loss / scrap, opening balance equity, inventory adjustment, GRNI, customer container deposits).

For a manufacturing business (it has SKU profiles) also:
  * batch-tracked stock that is sellable but was never inspected goes back to pending inspection (`quarantine_unreleased`);
  * stock that entered before the ledger posted it (opening balances when movement recording started, goods received at a warehouse)
    gets its journal: Dr the item's inventory account / Cr Opening Balance Equity, one per movement (`mv:<movement id>`), once;
  * whatever still separates each inventory account from its subledger (sales costed before the opening balance was booked, cost
    changes) is caught up against Opening Balance Equity, so GL = subledger afterwards. Nothing posted is edited: every repair is a
    new journal with its own source reference.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.sod import is_manufacturer
from app.modules.accounting.models import Transaction
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.accounting.service.transaction import (
    create_stock_adjustment_transaction,
    post_journal,
)
from app.modules.audit.models import AuditLog
from app.modules.audit.service import record_audit
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.warehouse import StockMovement
from app.modules.manufacturing.service.batches import quarantine_unreleased
from app.modules.manufacturing.service.costing import inventory_reconciliation

MARKER = "inventory.backfill_v2"
CATCH_UP = ("raw", "available", "blocked")


async def _movement_journals(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """Opening balances and warehouse receipts recorded before Receive posted to the ledger. Runs once per business (the audit marker):
    receipts made after it post their own journal."""
    if (await db.execute(select(AuditLog.id).where(AuditLog.tenant_id == tenant_id, AuditLog.action == MARKER).limit(1))).first():
        return 0
    rows = (await db.execute(select(StockMovement, Product).join(Product, Product.id == StockMovement.product_id).where(
        StockMovement.tenant_id == tenant_id, StockMovement.variant_id.is_(None), StockMovement.quantity > 0,
        (StockMovement.movement_type == "opening") | ((StockMovement.movement_type == "receipt") & (StockMovement.reference_type == "receipt")))
        .order_by(StockMovement.created_at))).unique().all()
    posted = 0
    for movement, product in rows:
        ref = f"mv:{movement.id}"
        if (await db.execute(select(Transaction.id).where(Transaction.tenant_id == tenant_id, Transaction.client_reference == ref))).first():
            continue
        value = (Decimal(str(movement.quantity)) * Decimal(str(product.cost or 0))).quantize(Decimal("0.01"))
        kind = "Opening balance" if movement.movement_type == "opening" else "Goods received"
        if await create_stock_adjustment_transaction(db, tenant_id, None, value, f"{kind}: {product.name} ({float(movement.quantity):g})", ref,
                                                     item_type=product.item_type, opening_balance=True):
            posted += 1
    return posted


async def _catch_up(db: AsyncSession, tenant_id: uuid.UUID) -> list[dict]:
    done = []
    for row in await inventory_reconciliation(db, tenant_id):
        diff = Decimal(str(row["difference"])).quantize(Decimal("0.01"))
        if row["bucket"] not in CATCH_UP or diff == 0:
            continue
        code, label, amount = row["account"], row["label"], abs(diff)
        side, other = ("debit", "credit") if diff > 0 else ("credit", "debit")
        await post_journal(db, tenant_id, None, type="adjustment", description=f"Inventory ledger catch-up: {label} brought to its subledger value",
                           client_reference=f"invfix:{code}:{datetime.now(UTC):%Y%m%d%H%M%S}"[:50],
                           lines=[(code, label, side, amount, "Brought to the inventory subledger"),
                                  ("3050", "Opening Balance Equity", other, amount, "Stock not booked when it was taken on")])
        done.append({"account": code, "amount": str(diff)})
    return done


async def _returns_to_hold(db: AsyncSession, tenant_id: uuid.UUID) -> list[str]:
    """Returns whose goods went to a quarantine batch but whose journal booked the cost to Inventory (the allocation was not yet saved
    when the journal was written): a new journal moves that cost to Finished Goods on Hold, once per return (`rethold:<return>`)."""
    from sqlalchemy import func

    from app.modules.accounting.models import Account, TransactionLine
    from app.modules.manufacturing.models.quality import BatchAllocation
    from app.modules.sales.models.return_ import Return
    from app.modules.sales.models.return_item import ReturnItem
    held = (await db.execute(select(ReturnItem.return_id, func.sum(BatchAllocation.quantity * BatchAllocation.unit_cost))
                             .join(BatchAllocation, BatchAllocation.return_item_id == ReturnItem.id)
                             .where(BatchAllocation.tenant_id == tenant_id, BatchAllocation.kind == "return").group_by(ReturnItem.return_id))).all()
    fixed = []
    for return_id, value in held:
        value = Decimal(str(value or 0)).quantize(Decimal("0.01"))
        booked = (await db.execute(select(func.coalesce(func.sum(TransactionLine.amount), 0)).join(Transaction, Transaction.id == TransactionLine.transaction_id)
                                   .join(Account, Account.id == TransactionLine.account_id)
                                   .where(Transaction.tenant_id == tenant_id, Transaction.client_reference.in_((f"return:{return_id}", f"rethold:{return_id}")),
                                          Account.code == "1230", TransactionLine.type == "debit"))).scalar_one()
        missing = value - Decimal(str(booked))
        if missing <= 0:
            continue
        ret = await db.get(Return, return_id)
        await post_journal(db, tenant_id, None, type="adjustment", description=f"Return {ret.return_number}: quarantined goods moved to Finished Goods on Hold",
                           client_reference=f"rethold:{return_id}", branch_id=None,
                           lines=[("1230", "Finished Goods on Hold (QC)", "debit", missing, "Returned goods in quarantine"),
                                  ("1200", "Inventory", "credit", missing, "Booked to Inventory when the return was approved")])
        fixed.append(ret.return_number)
    return fixed


async def backfill_tenant(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    await seed_default_accounts(db, tenant_id)  # commits
    if not await is_manufacturer(db, tenant_id):
        return {"accounts": True}
    quarantined = await quarantine_unreleased(db, tenant_id)
    returns_fixed = await _returns_to_hold(db, tenant_id)
    journals = await _movement_journals(db, tenant_id)
    await db.flush()
    caught_up = await _catch_up(db, tenant_id)
    summary = {"quarantined": quarantined, "movement_journals": journals, "catch_up": caught_up, "returns_to_hold": returns_fixed}
    if quarantined or journals or caught_up or returns_fixed or not (await db.execute(select(AuditLog.id).where(
            AuditLog.tenant_id == tenant_id, AuditLog.action == MARKER).limit(1))).first():
        await record_audit(db, tenant_id=tenant_id, actor_user_id=None, actor_name="System", action=MARKER, entity_type="tenant",
                           entity_id=str(tenant_id), summary="Quality gate and inventory ledger repaired for existing data", changes=summary)
    await db.commit()
    return summary
