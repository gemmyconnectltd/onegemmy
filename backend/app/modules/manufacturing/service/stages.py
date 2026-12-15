"""Production stages of a work order (businesses with "Production stages and by-products" switched on).

A recipe's stages (mixing, baking, cooling, packing) are copied onto each approved work order of it, in order, with their standard time
(setup + minutes a unit × planned units). On the floor each stage is started and finished in turn (or skipped with a reason), with what
passed and failed at it, so progress, delays and the time each work centre really worked are known. Stages record progress; the output
itself is still recorded on the work order (one run or several).
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.manufacturing.models.execution import BomOperation, OrderStage
from app.modules.manufacturing.models.production_order import ProductionOrder

ACTIVE = ("approved", "in_progress")


async def _require(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    from app.modules.manufacturing.service.settings import require
    await require(db, tenant_id, "routing")


async def _order(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> ProductionOrder:
    order = (await db.execute(select(ProductionOrder).where(ProductionOrder.id == order_id, ProductionOrder.tenant_id == tenant_id))).unique().scalar_one_or_none()
    if order is None:
        raise NotFoundError("Production order not found")
    return order


async def stages_of(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> list[OrderStage]:
    """The order's stages; copied from its recipe the first time they are looked at once the order is approved."""
    order = await _order(db, tenant_id, order_id)
    rows = list((await db.execute(select(OrderStage).where(OrderStage.production_order_id == order_id).order_by(OrderStage.sequence))).scalars().all())
    if rows or order.bom_id is None or order.status not in (*ACTIVE, "completed", "reconciled", "closed"):
        return rows
    from app.modules.manufacturing.service.settings import is_on
    if not await is_on(db, tenant_id, "routing"):
        return rows
    ops = (await db.execute(select(BomOperation).where(BomOperation.bom_id == order.bom_id).order_by(BomOperation.sequence))).scalars().all()
    for op in ops:
        minutes = Decimal(str(op.setup_minutes or 0)) + Decimal(str(op.minutes_per_unit or 0)) * int(order.quantity)
        db.add(OrderStage(tenant_id=tenant_id, production_order_id=order.id, sequence=op.sequence, name=op.name, work_centre_id=op.work_centre_id,
                          planned_minutes=minutes.quantize(Decimal("0.01"))))
    await db.flush()
    return list((await db.execute(select(OrderStage).where(OrderStage.production_order_id == order_id).order_by(OrderStage.sequence))).scalars().all())


async def _stage(db: AsyncSession, tenant_id: uuid.UUID, stage_id: uuid.UUID) -> tuple[OrderStage, ProductionOrder, list[OrderStage]]:
    stage = (await db.execute(select(OrderStage).where(OrderStage.id == stage_id, OrderStage.tenant_id == tenant_id).with_for_update())).scalar_one_or_none()
    if stage is None:
        raise NotFoundError("Stage not found")
    order = await _order(db, tenant_id, stage.production_order_id)
    if order.status not in ACTIVE:
        raise ConflictError(f"Stages are worked on an approved or running work order (this one is {order.status.replace('_', ' ')})")
    siblings = list((await db.execute(select(OrderStage).where(OrderStage.production_order_id == order.id).order_by(OrderStage.sequence))).scalars().all())
    return stage, order, siblings


async def start_stage(db: AsyncSession, tenant_id: uuid.UUID, stage_id: uuid.UUID, actor_id) -> OrderStage:
    await _require(db, tenant_id)
    stage, order, siblings = await _stage(db, tenant_id, stage_id)
    if stage.status != "pending":
        raise ConflictError(f"This stage is already {stage.status.replace('_', ' ')}")
    waiting = [s.name for s in siblings if s.sequence < stage.sequence and s.status not in ("done", "skipped")]
    if waiting:
        raise ConflictError(f"Finish {', '.join(waiting)} first")
    stage.status, stage.started_at, stage.operator_id = "in_progress", datetime.now(UTC), actor_id
    if order.status == "approved":
        order.status, order.started_at = "in_progress", order.started_at or datetime.now(UTC)
    return stage


async def finish_stage(db: AsyncSession, tenant_id: uuid.UUID, stage_id: uuid.UUID, good: int | None, rejected: int | None, notes: str | None, actor_id) -> OrderStage:
    await _require(db, tenant_id)
    stage, _, _ = await _stage(db, tenant_id, stage_id)
    if stage.status != "in_progress":
        raise ConflictError("Start the stage before finishing it")
    if (good is not None and good < 0) or (rejected is not None and rejected < 0):
        raise ValidationError("Quantities can't be negative")
    stage.status, stage.finished_at = "done", datetime.now(UTC)
    stage.good_qty, stage.rejected_qty, stage.notes = good, rejected, notes
    return stage


async def skip_stage(db: AsyncSession, tenant_id: uuid.UUID, stage_id: uuid.UUID, reason: str, actor_id) -> OrderStage:
    await _require(db, tenant_id)
    if not (reason or "").strip():
        raise ValidationError("Say why the stage is skipped")
    stage, _, _ = await _stage(db, tenant_id, stage_id)
    if stage.status in ("done", "skipped"):
        raise ConflictError(f"This stage is already {stage.status}")
    stage.status, stage.notes, stage.finished_at = "skipped", reason.strip(), datetime.now(UTC)
    return stage


def read(stage: OrderStage) -> dict:
    actual = None
    if stage.started_at and stage.finished_at:
        actual = round((stage.finished_at - stage.started_at).total_seconds() / 60, 1)
    return {"id": stage.id, "sequence": stage.sequence, "name": stage.name, "work_centre_id": stage.work_centre_id, "planned_minutes": stage.planned_minutes,
            "status": stage.status, "started_at": stage.started_at, "finished_at": stage.finished_at, "actual_minutes": actual,
            "good_qty": stage.good_qty, "rejected_qty": stage.rejected_qty, "operator_id": stage.operator_id, "notes": stage.notes}


