"""Scheduling and work centres (businesses with "Scheduling and work centres" switched on).

A work centre is a line, machine, workstation or team of one branch, with working days, hours a day, how many work orders it runs at
once and, optionally, its capacity (units an hour) and an hourly cost rate. Downtimes (maintenance, breakdowns, holidays) block it.

Scheduling a work order puts it on a work centre from a start to an end (the end can be worked out from the capacity). It is refused when
it would overlap more work orders than the centre runs at once, or a downtime. The simple scheduled date every work order has is kept in
step (the start day), so lists, reports and businesses that don't schedule keep working as before.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.manufacturing.models.execution import CENTRE_KINDS, Downtime, WorkCentre
from app.modules.manufacturing.models.production_order import ProductionOrder

SCHEDULABLE = ("draft", "submitted", "approved", "in_progress")


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


async def _require(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    from app.modules.manufacturing.service.settings import require
    await require(db, tenant_id, "scheduling")


def _days(text: str | None) -> set[int]:
    days = {int(d) for d in (text or "").split(",") if d.strip().isdigit() and 1 <= int(d) <= 7}
    return days or set(range(1, 8))


async def get_centre(db: AsyncSession, tenant_id: uuid.UUID, centre_id: uuid.UUID) -> WorkCentre:
    centre = await db.get(WorkCentre, centre_id)
    if centre is None or centre.tenant_id != tenant_id:
        raise NotFoundError("Work centre not found")
    return centre


async def list_centres(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None, active_only: bool = False) -> list[WorkCentre]:
    stmt = select(WorkCentre).where(WorkCentre.tenant_id == tenant_id)
    if branch_id is not None:
        stmt = stmt.where(or_(WorkCentre.branch_id == branch_id, WorkCentre.branch_id.is_(None)))
    if active_only:
        stmt = stmt.where(WorkCentre.is_active.is_(True))
    return list((await db.execute(stmt.order_by(WorkCentre.name))).scalars().all())


async def save_centre(db: AsyncSession, tenant_id: uuid.UUID, data: dict, centre_id: uuid.UUID | None = None, actor_id=None) -> WorkCentre:
    from app.modules.tenants.models import Branch
    await _require(db, tenant_id)
    centre = await get_centre(db, tenant_id, centre_id) if centre_id else WorkCentre(tenant_id=tenant_id)
    if centre_id is None and not (data.get("code") and data.get("name")):
        raise ValidationError("Give the work centre a code and a name")
    if data.get("kind") is not None and data["kind"] not in CENTRE_KINDS:
        raise ValidationError(f"Kind must be one of: {', '.join(CENTRE_KINDS)}")
    if data.get("branch_id") is not None:
        branch = await db.get(Branch, data["branch_id"])
        if branch is None or branch.tenant_id != tenant_id:
            raise ValidationError("That branch is not in this business")
    if data.get("hours_per_day") is not None and not 0 < _d(data["hours_per_day"]) <= 24:
        raise ValidationError("Hours a day must be between 0 and 24")
    if data.get("max_parallel") is not None and int(data["max_parallel"]) < 1:
        raise ValidationError("A work centre runs at least one work order at a time")
    if data.get("working_days") is not None:
        data["working_days"] = ",".join(str(d) for d in sorted(_days(data["working_days"])))
    if data.get("code"):
        clash = (await db.execute(select(WorkCentre.id).where(WorkCentre.tenant_id == tenant_id, WorkCentre.code == data["code"].strip(),
                                                              WorkCentre.id != (centre.id or uuid.UUID(int=0))))).first()
        if clash:
            raise ConflictError("Another work centre already uses that code")
        data["code"] = data["code"].strip()
    for key in ("code", "name", "kind", "branch_id", "capacity_per_hour", "max_parallel", "hours_per_day", "working_days", "cost_rate_per_hour", "is_active"):
        if key in data:
            setattr(centre, key, data[key])
    if centre_id is None:
        db.add(centre)
    await db.flush()
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=tenant_id, actor_user_id=actor_id, actor_name=None, action="manufacturing.work_centre", entity_type="work_centre",
                       entity_id=str(centre.id), summary=f"Work centre {centre.code} {centre.name} saved")
    return centre


async def add_downtime(db: AsyncSession, tenant_id: uuid.UUID, centre_id: uuid.UUID, starts_at: datetime, ends_at: datetime, kind: str,
                       reason: str | None, actor_id) -> Downtime:
    await _require(db, tenant_id)
    await get_centre(db, tenant_id, centre_id)
    if ends_at <= starts_at:
        raise ValidationError("A downtime ends after it starts")
    if kind not in ("maintenance", "breakdown", "holiday"):
        raise ValidationError("Downtime is maintenance, a breakdown or a holiday")
    row = Downtime(tenant_id=tenant_id, work_centre_id=centre_id, starts_at=starts_at, ends_at=ends_at, kind=kind, reason=reason, created_by=actor_id)
    db.add(row)
    await db.flush()
    return row


async def remove_downtime(db: AsyncSession, tenant_id: uuid.UUID, downtime_id: uuid.UUID) -> None:
    await _require(db, tenant_id)
    row = await db.get(Downtime, downtime_id)
    if row is None or row.tenant_id != tenant_id:
        raise NotFoundError("Downtime not found")
    await db.delete(row)


def planned_end(centre: WorkCentre, start: datetime, hours: Decimal) -> datetime:
    """When `hours` of work on this centre end, counting only its working days and its hours a day from the start time."""
    per_day = _d(centre.hours_per_day) or Decimal(24)
    days = _days(centre.working_days)
    left, cursor = hours, start
    for _ in range(3660):
        if cursor.isoweekday() in days:
            today = min(left, per_day)
            if left <= per_day:
                return cursor + timedelta(hours=float(today))
            left -= per_day
        cursor = (cursor + timedelta(days=1)).replace(hour=start.hour, minute=start.minute, second=0, microsecond=0)
    raise ValidationError("That schedule is more than ten years long; check the capacity")


async def conflicts(db: AsyncSession, tenant_id: uuid.UUID, centre: WorkCentre, start: datetime, end: datetime, exclude: uuid.UUID | None) -> list[str]:
    """What stops a work order running on this centre from `start` to `end`."""
    out = []
    downs = (await db.execute(select(Downtime).where(Downtime.work_centre_id == centre.id, Downtime.starts_at < end, Downtime.ends_at > start))).scalars().all()
    out += [f"{d.kind.title()} from {d.starts_at:%d %b %H:%M} to {d.ends_at:%d %b %H:%M}" + (f" ({d.reason})" if d.reason else "") for d in downs]
    overlapping = (await db.execute(select(ProductionOrder.order_number, ProductionOrder.planned_start_at, ProductionOrder.planned_end_at).where(
        ProductionOrder.tenant_id == tenant_id, ProductionOrder.work_centre_id == centre.id, ProductionOrder.status.in_(SCHEDULABLE),
        ProductionOrder.id != (exclude or uuid.UUID(int=0)), ProductionOrder.planned_start_at < end, ProductionOrder.planned_end_at > start))).all()
    # The most orders running at the same moment: check at every start inside the window.
    points = sorted({start, *[max(s, start) for _, s, _ in overlapping]})
    worst = max((sum(1 for _, s, e in overlapping if s <= p < e) for p in points), default=0)
    if worst >= int(centre.max_parallel or 1):
        out.append(f"{centre.name} already runs {', '.join(n for n, _, _ in overlapping)} at that time "
                   f"(it runs {centre.max_parallel} work order{'s' if int(centre.max_parallel or 1) > 1 else ''} at once)")
    return out


async def schedule_order(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, *, work_centre_id: uuid.UUID, start: datetime,
                         end: datetime | None, crew_size: int | None, actor_id) -> ProductionOrder:
    await _require(db, tenant_id)
    order = (await db.execute(select(ProductionOrder).where(ProductionOrder.id == order_id, ProductionOrder.tenant_id == tenant_id)
                              .with_for_update(of=ProductionOrder))).unique().scalar_one_or_none()
    if order is None:
        raise NotFoundError("Production order not found")
    if order.status not in SCHEDULABLE:
        raise ConflictError(f"A {order.status.replace('_', ' ')} work order can't be scheduled")
    centre = await get_centre(db, tenant_id, work_centre_id)
    if not centre.is_active:
        raise ValidationError(f"{centre.name} is not active")
    if centre.branch_id is not None and order.branch_id is not None and centre.branch_id != order.branch_id:
        raise ValidationError(f"{centre.name} belongs to another branch")
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    if end is None:
        if not centre.capacity_per_hour:
            raise ValidationError(f"Give the end time: {centre.name} has no capacity set to work it out")
        end = planned_end(centre, start, Decimal(int(order.quantity)) / _d(centre.capacity_per_hour))
    elif end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    if end <= start:
        raise ValidationError("The work order must end after it starts")
    found = await conflicts(db, tenant_id, centre, start, end, order.id)
    if found:
        raise ConflictError("Can't schedule it then: " + "; ".join(found))
    order.work_centre_id, order.planned_start_at, order.planned_end_at = centre.id, start, end
    order.scheduled_date = start.date()
    if crew_size is not None:
        if crew_size < 1:
            raise ValidationError("A crew has at least one person")
        order.crew_size = crew_size
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=tenant_id, actor_user_id=actor_id, actor_name=None, action="work_order.schedule", entity_type="production_order",
                       entity_id=str(order.id), summary=f"{order.order_number}: scheduled on {centre.name} {start:%d %b %H:%M} – {end:%d %b %H:%M}")
    return order


async def unschedule_order(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, actor_id) -> ProductionOrder:
    await _require(db, tenant_id)
    order = (await db.execute(select(ProductionOrder).where(ProductionOrder.id == order_id, ProductionOrder.tenant_id == tenant_id)
                              .with_for_update(of=ProductionOrder))).unique().scalar_one_or_none()
    if order is None:
        raise NotFoundError("Production order not found")
    order.work_centre_id = order.planned_start_at = order.planned_end_at = None
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=tenant_id, actor_user_id=actor_id, actor_name=None, action="work_order.unschedule", entity_type="production_order",
                       entity_id=str(order.id), summary=f"{order.order_number}: taken off the schedule")
    return order


async def calendar(db: AsyncSession, tenant_id: uuid.UUID, start: datetime, end: datetime, branch_id: uuid.UUID | None = None) -> dict:
    """Work centres with their scheduled work orders and downtimes between `start` and `end`, plus open orders not yet scheduled."""
    await _require(db, tenant_id)
    if end <= start or end - start > timedelta(days=93):
        raise ValidationError("Show between a day and three months")
    centres = await list_centres(db, tenant_id, branch_id, active_only=True)
    ids = [c.id for c in centres]
    orders = (await db.execute(select(ProductionOrder).where(ProductionOrder.tenant_id == tenant_id, ProductionOrder.work_centre_id.in_(ids),
                                                            ProductionOrder.planned_start_at < end, ProductionOrder.planned_end_at > start))
              ).unique().scalars().all() if ids else []
    downs = (await db.execute(select(Downtime).where(Downtime.work_centre_id.in_(ids), Downtime.starts_at < end, Downtime.ends_at > start))
             ).scalars().all() if ids else []
    unplanned_stmt = select(ProductionOrder).where(ProductionOrder.tenant_id == tenant_id, ProductionOrder.status.in_(SCHEDULABLE),
                                                   ProductionOrder.work_centre_id.is_(None))
    if branch_id is not None:
        unplanned_stmt = unplanned_stmt.where(ProductionOrder.branch_id == branch_id)
    unplanned = (await db.execute(unplanned_stmt.order_by(ProductionOrder.scheduled_date.nulls_last(), ProductionOrder.created_at).limit(100))).unique().scalars().all()
    now = datetime.now(UTC)

    def card(o: ProductionOrder) -> dict:
        return {"id": o.id, "order_number": o.order_number, "product_name": o.product_name, "quantity": o.quantity, "status": o.status,
                "kind": o.kind, "planned_start_at": o.planned_start_at, "planned_end_at": o.planned_end_at, "scheduled_date": o.scheduled_date,
                "crew_size": o.crew_size, "late": bool(o.planned_end_at and o.planned_end_at < now and o.status in SCHEDULABLE)}
    return {"centres": [{"id": c.id, "code": c.code, "name": c.name, "kind": c.kind, "branch_id": c.branch_id, "capacity_per_hour": c.capacity_per_hour,
                         "max_parallel": c.max_parallel, "hours_per_day": c.hours_per_day, "working_days": c.working_days,
                         "orders": [card(o) for o in orders if o.work_centre_id == c.id],
                         "downtimes": [{"id": d.id, "kind": d.kind, "starts_at": d.starts_at, "ends_at": d.ends_at, "reason": d.reason}
                                       for d in downs if d.work_centre_id == c.id]} for c in centres],
            "unscheduled": [card(o) for o in unplanned]}
