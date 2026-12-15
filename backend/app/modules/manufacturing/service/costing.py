"""Month close: the inventory subledger, bucket by bucket, against the general ledger.

    raw materials & packaging   Σ stock × cost of raw/packaging items          ↔ 1210
    work in progress            materials issued to work orders and not yet    ↔ 1220
                                used or returned (with material issuance; a
                                backflush completion posts issue and output
                                together, so it leaves nothing here)
    blocked (on hold for QC)    Σ held batch quantity × batch cost             ↔ 1230
    available                   batch-tracked: Σ released quantity × batch cost ↔ 1200
                                other items: Σ stock × cost
"""
import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.accounting.models import Account, Transaction, TransactionLine
from app.modules.accounting.service.transaction import RAW_ITEM_TYPES
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile

BUCKETS = (("raw", "1210", "Raw materials & packaging"), ("wip", "1220", "Work in progress"), ("blocked", "1230", "Finished goods on hold (QC)"),
           ("available", "1200", "Available inventory"))


def _d(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Decimal("0.01"))


async def gl_balance(db: AsyncSession, tenant_id: uuid.UUID, code: str) -> Decimal:
    debit = func.coalesce(func.sum(TransactionLine.amount).filter(TransactionLine.type == "debit"), 0)
    credit = func.coalesce(func.sum(TransactionLine.amount).filter(TransactionLine.type == "credit"), 0)
    d, c = (await db.execute(select(debit, credit).join(Transaction, Transaction.id == TransactionLine.transaction_id)
                             .join(Account, Account.id == TransactionLine.account_id)
                             .where(Transaction.tenant_id == tenant_id, Transaction.status == "Posted", Account.code == code))).one()
    return _d(d) - _d(c)


async def inventory_reconciliation(db: AsyncSession, tenant_id: uuid.UUID) -> list[dict]:
    tracked = select(ManufacturingSkuProfile.product_id).where(ManufacturingSkuProfile.tenant_id == tenant_id, ManufacturingSkuProfile.batch_tracking.is_(True),
                                                                ManufacturingSkuProfile.is_active.is_(True))
    raw = (await db.execute(select(func.coalesce(func.sum(Product.stock * Product.cost), 0)).where(
        Product.tenant_id == tenant_id, Product.item_type.in_(RAW_ITEM_TYPES)))).scalar_one()
    other = (await db.execute(select(func.coalesce(func.sum(Product.stock * Product.cost), 0)).where(
        Product.tenant_id == tenant_id, Product.item_type.not_in(RAW_ITEM_TYPES), Product.id.not_in(tracked)))).scalar_one()
    released = (await db.execute(select(func.coalesce(func.sum(InventoryBatch.quantity_remaining * InventoryBatch.unit_cost), 0)).where(
        InventoryBatch.tenant_id == tenant_id, InventoryBatch.status == "released", InventoryBatch.product_id.in_(tracked)))).scalar_one()
    blocked = (await db.execute(select(func.coalesce(func.sum(InventoryBatch.qty_on_hold * InventoryBatch.unit_cost), 0)).where(
        InventoryBatch.tenant_id == tenant_id))).scalar_one()
    from app.modules.manufacturing.models.execution import MaterialMove
    issued = func.coalesce(func.sum(MaterialMove.cost).filter(MaterialMove.kind == "issue"), 0)
    out_of_wip = func.coalesce(func.sum(MaterialMove.cost).filter((MaterialMove.kind == "return") | MaterialMove.from_wip.is_(True)), 0)
    i, o = (await db.execute(select(issued, out_of_wip).where(MaterialMove.tenant_id == tenant_id))).one()
    sub = {"raw": _d(raw), "wip": _d(i) - _d(o), "blocked": _d(blocked), "available": _d(other) + _d(released)}
    rows = []
    for key, code, label in BUCKETS:
        gl = await gl_balance(db, tenant_id, code)
        rows.append({"bucket": key, "label": label, "account": code, "subledger": sub[key], "gl": gl, "difference": sub[key] - gl})
    return rows
