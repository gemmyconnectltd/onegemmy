"""Rework orders (businesses with "Rework orders" switched on).

A batch that failed inspection is sent for rework (`batches.rework`: on hold, status "rework"). A rework order is then a work order of
kind "rework" for that batch: it goes through the same approval as any work order (reserving any extra materials), and its runs record
the extra materials, labour, machine time and overheads the rework took.

Costs stay apart: the batch keeps the cost it was made at; everything the rework adds is expensed as Rework Cost (5870), so reports show
what quality failures cost on top of production. When the rework is recorded:
    units saved          stay on hold and the batch goes back to "pending inspection": new checks, then release or reject as usual
    units not saved      leave the batch and are written off at the batch's cost (Dr 5850 Production Loss / Cr 1230 FG on hold)
"""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.manufacturing.models.production_order import ProductionOrder
from app.modules.manufacturing.schemas import ProductionItemCreate

ZERO = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


async def create_rework_order(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID, *, reason: str, items: list[ProductionItemCreate],
                              actor, scheduled_date=None) -> ProductionOrder:
    from app.modules.manufacturing.repository import ProductionOrderRepository
    from app.modules.manufacturing.service.production_order import _audit, _build_items, _get
    from app.modules.manufacturing.service.settings import require
    await require(db, tenant_id, "rework_orders")
    if not (reason or "").strip():
        raise ValidationError("Say what the rework is for (the quality problem being fixed)")
    batch = (await db.execute(select(InventoryBatch).where(InventoryBatch.id == batch_id, InventoryBatch.tenant_id == tenant_id)
                              .with_for_update(of=InventoryBatch))).unique().scalar_one_or_none()
    if batch is None:
        raise NotFoundError("Batch not found")
    if batch.status != "rework":
        raise ConflictError("Send the batch for rework from Quality first (it must be on hold with status rework)")
    held = int(_d(batch.qty_on_hold))
    if held <= 0:
        raise ConflictError("Nothing of this batch is on hold to rework")
    open_one = (await db.execute(select(ProductionOrder.order_number).where(
        ProductionOrder.tenant_id == tenant_id, ProductionOrder.rework_of_batch_id == batch.id,
        ProductionOrder.status.in_(("draft", "submitted", "approved", "in_progress"))))).scalar_one_or_none()
    if open_one:
        raise ConflictError(f"This batch already has an open rework order ({open_one})")
    repo = ProductionOrderRepository(db)
    order = ProductionOrder(tenant_id=tenant_id, order_number=await repo.next_order_number(tenant_id), branch_id=batch.branch_id,
                            product_id=batch.product_id, product_name=None, quantity=held, status="draft", kind="rework", rework_of_batch_id=batch.id,
                            scheduled_date=scheduled_date, notes=f"Rework of batch {batch.batch_number}: {reason.strip()}", created_by=actor.id)
    from app.modules.inventory.models.product import Product
    product = await db.get(Product, batch.product_id)
    order.product_name = product.name if product else None
    order = await repo.save(order)
    order = await _get(db, tenant_id, order.id)
    rows, _ = await _build_items(db, tenant_id, order, items, None, load_bom=False)
    for row in rows:
        db.add(row)
    await _audit(db, order, actor.id, "create", f"rework order for batch {batch.batch_number}: {reason.strip()}")
    await db.commit()
    return await _get(db, tenant_id, order.id)


async def after_rework_run(db: AsyncSession, tenant_id: uuid.UUID, order: ProductionOrder, good: int, rejected: int, user_id, run_number: int) -> None:
    """Apply a rework run to its batch: units not saved are written off, units saved go back to inspection."""
    from app.modules.manufacturing.service.batches import _audit as batch_audit
    from app.modules.manufacturing.service.batches import _event, _lock, _money, _post
    batch = await _lock(db, tenant_id, order.rework_of_batch_id)
    held = _d(batch.qty_on_hold)
    if Decimal(good + rejected) > held:
        raise ValidationError(f"Only {held:g} unit(s) of batch {batch.batch_number} are on hold to rework")
    before = (_d(batch.quantity_remaining), held, batch.status)
    if rejected:
        batch.qty_on_hold = held - rejected
        batch.qty_rejected = _d(batch.qty_rejected) + rejected
        value = _money(Decimal(rejected) * _d(batch.unit_cost))
        event = _event(db, batch, "reject", Decimal(rejected), avail_before=before[0], hold_before=held, from_status=before[2], user_id=user_id,
                       reason=f"Could not be saved by rework {order.order_number}", reference_type="production_order", reference_id=order.id)
        await _post(db, tenant_id, user_id, type="adjustment", description=f"Batch {batch.batch_number}: {rejected} unit(s) not saved by rework",
                    reference=f"rwk-loss:{order.id}:{run_number}", branch_id=batch.branch_id,
                    lines=[("5850", "Production Loss / Scrap", "debit", value, f"Batch {batch.batch_number}: not saved by rework"),
                           ("1230", "Finished Goods on Hold (QC)", "credit", value, f"Batch {batch.batch_number}: written off")])
        _ = event
    if batch.qty_on_hold > 0:
        batch.status = "pending_inspection"  # back through inspection: new checks, then release or reject
    else:
        batch.status = "rejected"
    _event(db, batch, "rework_done", Decimal(good), avail_before=before[0], hold_before=held, from_status=before[2], user_id=user_id,
           reason=f"Rework {order.order_number}: {good} saved, {rejected} not saved", reference_type="production_order", reference_id=order.id)
    await batch_audit(db, batch, user_id, "batch.rework_done", f"Batch {batch.batch_number}: rework {order.order_number} recorded "
                      f"({good} saved, {rejected} not saved); back to inspection", before[2])


async def rework_costs(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID) -> dict:
    """What a batch cost to make and, separately, what reworking it cost."""
    batch = (await db.execute(select(InventoryBatch).where(InventoryBatch.id == batch_id, InventoryBatch.tenant_id == tenant_id))).unique().scalar_one_or_none()
    if batch is None:
        raise NotFoundError("Batch not found")
    orders = (await db.execute(select(ProductionOrder).where(ProductionOrder.tenant_id == tenant_id, ProductionOrder.rework_of_batch_id == batch_id)
                               .order_by(ProductionOrder.created_at))).unique().scalars().all()
    original = _d(batch.unit_cost) * (_d(batch.quantity_remaining) + _d(batch.qty_on_hold) + _d(batch.qty_rejected))
    return {"batch_id": batch.id, "batch_number": batch.batch_number, "original_cost": original.quantize(Decimal("0.01")),
            "rework_cost": sum((_d(o.total_cost) for o in orders), ZERO).quantize(Decimal("0.01")),
            "rework_orders": [{"id": o.id, "order_number": o.order_number, "status": o.status, "total_cost": o.total_cost,
                               "saved": o.produced_good_qty, "not_saved": o.produced_rejected_qty} for o in orders]}
