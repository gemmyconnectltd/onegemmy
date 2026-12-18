"""Manufacturing dashboard and reports, aggregated on the server.

Every figure comes from what work orders recorded, so orders completed before the newer workflows existed are included: their output is
`good_qty` / `rejected_qty`, their consumption the planned lines plus wastage and damage (what that completion took), their cost
`material_cost`. Orders recorded in runs add actual consumption, conversion costs and run-level detail.

The period applies to when output was completed (or, for open orders, when they were created). Branch scoping is the caller's active
branch, as on every other list.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.core.period import DatePeriod
from app.modules.manufacturing.models.execution import (
    CostEntry,
    MaterialMove,
    OrderStage,
    WorkCentre,
)
from app.modules.manufacturing.models.production_item import ProductionItem
from app.modules.manufacturing.models.production_order import ProductionOrder

ZERO = Decimal(0)
OPEN = ("draft", "submitted", "approved", "in_progress")
DONE = ("completed", "reconciled", "closed")
REPORTS = ("performance", "consumption", "wastage", "costing", "labour", "machines", "losses", "plan_vs_actual", "issuance", "quality", "rework", "wip",
           "made_at_sale")


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _money(value: Decimal) -> Decimal:
    return _d(value).quantize(Decimal("0.01"))


def _orders_stmt(tenant_id: uuid.UUID, branch_id: uuid.UUID | None, period: DatePeriod | None, *, done_only: bool = False, filters: dict | None = None):
    stmt = select(ProductionOrder).where(ProductionOrder.tenant_id == tenant_id)
    f = filters or {}
    if f.get("product_id"):
        stmt = stmt.where(ProductionOrder.product_id == f["product_id"])
    if f.get("status"):
        stmt = stmt.where(ProductionOrder.status == f["status"])
    if f.get("work_centre_id"):
        stmt = stmt.where(ProductionOrder.work_centre_id == f["work_centre_id"])
    if f.get("warehouse_id"):
        stmt = stmt.where(ProductionOrder.production_warehouse_id == f["warehouse_id"])
    if branch_id is not None:
        stmt = stmt.where(ProductionOrder.branch_id == branch_id)
    if done_only:
        stmt = stmt.where(ProductionOrder.status.in_(DONE))
        if period is not None and period.active:
            stmt = period.apply(stmt, ProductionOrder.completed_at)
    elif period is not None and period.active:
        stmt = period.apply(stmt, func.coalesce(ProductionOrder.completed_at, ProductionOrder.created_at))
    return stmt


def _today(period: DatePeriod | None) -> tuple[date, datetime]:
    """Today in the business's own time zone (an order scheduled for yesterday there is late), and now."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    now = datetime.now(UTC)
    try:
        zone = ZoneInfo(period.timezone) if period is not None else UTC
    except (ZoneInfoNotFoundError, ValueError):
        zone = UTC
    return now.astimezone(zone).date(), now


def _delayed(o: ProductionOrder, today: date, now: datetime) -> bool:
    if o.status not in OPEN:
        return False
    if o.planned_end_at is not None:
        return o.planned_end_at < now
    return o.scheduled_date is not None and o.scheduled_date < today


def _consumed(i: ProductionItem) -> Decimal:
    """What a line used: recorded actuals, else (a single completion) the plan plus its wastage."""
    return _d(i.actual_quantity) if i.actual_quantity is not None else _d(i.quantity_required) + _d(i.wastage_quantity)


async def dashboard(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, period: DatePeriod | None, filters: dict | None = None) -> dict:
    orders = (await db.execute(_orders_stmt(tenant_id, branch_id, period, filters=filters))).unique().scalars().all()
    today, now = _today(period)
    by_status: dict[str, int] = defaultdict(int)
    planned = good = rejected = cancelled = downtime = 0
    material = labour = machine = overhead = total = wastage_cost = ZERO
    wastage_qty = ZERO
    done = [o for o in orders if o.status in DONE]
    for o in orders:
        by_status[o.status] += 1
        planned += int(o.quantity or 0)
        good += int(o.produced_good_qty or o.good_qty or 0)
        rejected += int(o.produced_rejected_qty or o.rejected_qty or 0)
        cancelled += int(o.cancelled_qty or 0)
        downtime += int(o.downtime_minutes or 0)
        material += _d(o.material_cost)
        labour += _d(o.labour_cost)
        machine += _d(o.machine_cost)
        overhead += _d(o.overhead_cost)
        total += _d(o.total_cost) if o.total_cost is not None else _d(o.material_cost)
        if o.status in DONE or int(o.completion_count or 0) > 0:
            for i in o.items:
                waste = _d(i.wastage_quantity) + _d(i.damaged_qty) if i.actual_quantity is None else ZERO
                wastage_qty += waste
                if waste and _consumed(i):
                    wastage_cost += _d(i.issued_cost) * waste / (_consumed(i) + _d(i.damaged_qty))
    ids = [o.id for o in orders]
    if ids:  # orders recorded with actual consumption: their wastage and damage are material moves
        w_qty, w_cost = (await db.execute(select(func.coalesce(func.sum(MaterialMove.quantity), 0), func.coalesce(func.sum(MaterialMove.cost), 0))
                                          .where(MaterialMove.production_order_id.in_(ids), MaterialMove.kind.in_(("wastage", "damage"))))).one()
        wastage_qty += _d(w_qty)
        wastage_cost += _d(w_cost)
    produced = good + rejected
    from app.modules.inventory.models.batch import InventoryBatch
    pending_q = select(func.count()).select_from(InventoryBatch).where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.status == "pending_inspection")
    if branch_id is not None:
        pending_q = pending_q.where(InventoryBatch.branch_id == branch_id)
    pending_inspections = (await db.execute(pending_q)).scalar_one()
    shortages = None
    from app.modules.manufacturing.service.settings import is_on
    if await is_on(db, tenant_id, "mrp"):
        from app.modules.manufacturing.service.planning import requirements
        shortages = (await requirements(db, tenant_id, branch_id, 30))["shortages"]
    # Monthly trends: output, material used and cost, by the month output was completed.
    trend: dict[str, dict] = {}
    for o in orders:
        if o.completed_at is None or (o.status not in DONE and not int(o.completion_count or 0)):
            continue
        key = o.completed_at.strftime("%Y-%m")
        t = trend.setdefault(key, {"month": key, "good": 0, "rejected": 0, "material_cost": ZERO, "total_cost": ZERO, "materials": ZERO})
        t["good"] += int(o.produced_good_qty or o.good_qty or 0)
        t["rejected"] += int(o.produced_rejected_qty or o.rejected_qty or 0)
        t["material_cost"] += _d(o.material_cost)
        t["total_cost"] += _d(o.total_cost) if o.total_cost is not None else _d(o.material_cost)
        t["materials"] += sum((_consumed(i) for i in o.items), ZERO)
    upcoming = sorted([o for o in orders if o.status in OPEN and (o.planned_start_at or o.scheduled_date)
                       and (o.planned_start_at.date() if o.planned_start_at else o.scheduled_date) >= today],
                      key=lambda o: o.planned_start_at.date() if o.planned_start_at else o.scheduled_date)[:8]
    alerts = []
    delayed = [o for o in orders if _delayed(o, today, now)]
    if delayed:
        alerts.append({"kind": "delayed", "tone": "warning", "text": f"{len(delayed)} work order(s) past their date: " + ", ".join(o.order_number for o in delayed[:5])})
    paused = [o for o in orders if o.paused_at is not None]
    if paused:
        alerts.append({"kind": "paused", "tone": "warning", "text": "Paused: " + ", ".join(f"{o.order_number} ({o.pause_reason})" for o in paused[:5])})
    if pending_inspections:
        alerts.append({"kind": "inspection", "tone": "info", "text": f"{pending_inspections} batch(es) waiting for quality inspection"})
    if shortages:
        alerts.append({"kind": "shortage", "tone": "error", "text": f"{shortages} material(s) short for open work orders"})
    return {
        "pending_inspections": pending_inspections, "material_shortages": shortages,
        "trends": [{**t, "material_cost": _money(t["material_cost"]), "total_cost": _money(t["total_cost"])} for t in sorted(trend.values(), key=lambda t: t["month"])[-12:]],
        "upcoming": [{"id": o.id, "order_number": o.order_number, "product_name": o.product_name, "quantity": o.quantity, "status": o.status,
                      "starts": o.planned_start_at or o.scheduled_date, "priority": o.priority} for o in upcoming],
        "alerts": alerts,
        "total_orders": len(orders), "by_status": dict(by_status),
        "open_orders": sum(1 for o in orders if o.status in OPEN), "in_progress_orders": by_status.get("in_progress", 0) + by_status.get("approved", 0),
        "completed_orders": len(done), "delayed_orders": sum(1 for o in orders if _delayed(o, today, now)),
        "planned_units": planned, "good_units": good, "rejected_units": rejected, "cancelled_units": cancelled,
        "yield_pct": round(good * 100 / produced, 2) if produced else None,
        "wastage_quantity": wastage_qty, "wastage_cost": _money(wastage_cost),
        "material_cost": _money(material), "labour_cost": _money(labour), "machine_cost": _money(machine), "overhead_cost": _money(overhead),
        "total_cost": _money(total), "cost_per_good_unit": _money(total / good) if good else None, "downtime_minutes": downtime,
        "recent": [{"id": o.id, "order_number": o.order_number, "product_name": o.product_name, "status": o.status, "quantity": o.quantity,
                    "good": int(o.produced_good_qty or o.good_qty or 0), "scheduled_date": o.scheduled_date, "delayed": _delayed(o, today, now)}
                   for o in sorted(orders, key=lambda o: o.created_at or now, reverse=True)[:8]],
    }


async def report(db: AsyncSession, tenant_id: uuid.UUID, kind: str, branch_id: uuid.UUID | None, period: DatePeriod | None,
                 offset: int = 0, limit: int = 50, filters: dict | None = None) -> tuple[list[dict], int, dict]:
    """(rows of the page, total rows, totals) for one report."""
    if kind not in REPORTS:
        raise ValidationError(f"Report must be one of: {', '.join(REPORTS)}")
    today, now = _today(period)
    if kind in ("issuance", "quality", "rework", "wip", "made_at_sale"):
        rows, totals = await _more(db, tenant_id, kind, branch_id, period, filters)
        return rows[offset:offset + limit], len(rows), totals
    if kind in ("performance", "costing", "plan_vs_actual", "losses"):
        orders = (await db.execute(_orders_stmt(tenant_id, branch_id, period, done_only=kind != "performance", filters=filters)
                                   .order_by(ProductionOrder.created_at.desc()))).unique().scalars().all()
        rows = []
        for o in orders:
            good, rejected = int(o.produced_good_qty or o.good_qty or 0), int(o.produced_rejected_qty or o.rejected_qty or 0)
            produced = good + rejected
            cost = _d(o.total_cost) if o.total_cost is not None else _d(o.material_cost)
            unit = cost / produced if produced else ZERO
            row = {"id": o.id, "order_number": o.order_number, "product_name": o.product_name, "status": o.status, "kind": o.kind,
                   "planned": int(o.quantity), "good": good, "rejected": rejected, "cancelled": int(o.cancelled_qty or 0),
                   "yield_pct": round(good * 100 / int(o.quantity), 2) if o.quantity else None, "scheduled_date": o.scheduled_date,
                   "completed_at": o.completed_at, "delayed": _delayed(o, today, now), "downtime_minutes": o.downtime_minutes}
            if kind in ("costing", "plan_vs_actual"):
                row.update({"material_cost": _money(o.material_cost), "labour_cost": _money(o.labour_cost), "machine_cost": _money(o.machine_cost),
                            "overhead_cost": _money(o.overhead_cost), "byproduct_credit": _money(o.byproduct_credit), "total_cost": _money(cost),
                            "unit_cost": _money(unit), "estimated_cost": _money(o.estimated_cost) if o.estimated_cost is not None else None,
                            "cost_variance": _money(cost - _d(o.estimated_cost)) if o.estimated_cost is not None else None})
            if kind == "losses":
                damaged = sum((_d(i.issued_cost) * _d(i.damaged_qty) / (_consumed(i) + _d(i.damaged_qty))
                               for i in o.items if _d(i.damaged_qty) and (_consumed(i) + _d(i.damaged_qty))), ZERO)
                row.update({"rejected_value": _money(unit * rejected), "damaged_material_value": _money(damaged),
                            "loss_value": _money(unit * rejected + damaged)})
                if not rejected and not damaged:
                    continue
            rows.append(row)
        totals = {k: sum((r.get(k) or 0 for r in rows), 0) for k in ("planned", "good", "rejected", "cancelled")}
        if kind in ("costing", "plan_vs_actual"):
            totals.update({k: _money(sum((_d(r[k]) for r in rows), ZERO)) for k in ("material_cost", "labour_cost", "machine_cost", "overhead_cost", "total_cost")})
        if kind == "losses":
            totals["loss_value"] = _money(sum((r["loss_value"] for r in rows), ZERO))
        produced = totals["good"] + totals["rejected"]
        totals["yield_pct"] = round(totals["good"] * 100 / produced, 2) if produced else None
        return rows[offset:offset + limit], len(rows), totals

    if kind in ("consumption", "wastage"):
        orders = (await db.execute(_orders_stmt(tenant_id, branch_id, period, done_only=True, filters=filters))).unique().scalars().all()
        mats: dict = {}
        for o in orders:
            for i in o.items:
                key = i.product_id or i.product_name
                m = mats.setdefault(key, {"product_id": i.product_id, "material": i.product_name, "unit": i.unit_of_measure, "planned": ZERO,
                                          "consumed": ZERO, "wastage": ZERO, "damaged": ZERO, "returned": ZERO, "cost": ZERO, "orders": 0})
                m["planned"] += _d(i.quantity_required)
                m["consumed"] += _consumed(i)
                m["wastage"] += _d(i.wastage_quantity) if i.actual_quantity is None else ZERO
                m["damaged"] += _d(i.damaged_qty)
                m["returned"] += _d(i.returned_quantity)
                m["cost"] += _d(i.issued_cost)
                m["orders"] += 1
        ids = [o.id for o in orders]
        if ids:
            for pid, q in (await db.execute(select(MaterialMove.product_id, func.sum(MaterialMove.quantity)).where(
                    MaterialMove.production_order_id.in_(ids), MaterialMove.kind == "wastage").group_by(MaterialMove.product_id))).all():
                if pid in mats:
                    mats[pid]["wastage"] += _d(q)
        rows = []
        for m in mats.values():
            m["variance"] = m["consumed"] + m["damaged"] - m["planned"]
            m["wastage_pct"] = round(float((m["wastage"] + m["damaged"]) * 100 / m["consumed"]), 2) if m["consumed"] else None
            m["cost"] = _money(m["cost"])
            rows.append(m)
        rows.sort(key=lambda r: (-(r["wastage"] + r["damaged"]) if kind == "wastage" else -r["cost"], r["material"] or ""))
        if kind == "wastage":
            rows = [r for r in rows if r["wastage"] + r["damaged"] > 0]
        totals = {"cost": _money(sum((r["cost"] for r in rows), ZERO))}
        return rows[offset:offset + limit], len(rows), totals

    if kind == "labour":
        stmt = (select(CostEntry.kind, CostEntry.description, CostEntry.basis, func.sum(CostEntry.quantity), func.sum(CostEntry.amount),
                       func.count(func.distinct(CostEntry.production_order_id)))
                .join(ProductionOrder, ProductionOrder.id == CostEntry.production_order_id).where(CostEntry.tenant_id == tenant_id))
        if branch_id is not None:
            stmt = stmt.where(ProductionOrder.branch_id == branch_id)
        if period is not None and period.active:
            stmt = period.apply(stmt, CostEntry.created_at)
        found = (await db.execute(stmt.group_by(CostEntry.kind, CostEntry.description, CostEntry.basis)
                                  .order_by(CostEntry.kind, func.sum(CostEntry.amount).desc()))).all()
        rows = [{"kind": k, "description": desc, "basis": basis, "quantity": _d(q), "amount": _money(a), "orders": n}
                for k, desc, basis, q, a, n in found]
        totals = {k: _money(sum((r["amount"] for r in rows if r["kind"] == k), ZERO)) for k in ("labour", "machine", "overhead")}
        return rows[offset:offset + limit], len(rows), totals

    # machines: planned and recorded hours against capacity for each work centre
    centre_stmt = select(WorkCentre).where(WorkCentre.tenant_id == tenant_id, WorkCentre.is_active.is_(True))
    if branch_id is not None:
        centre_stmt = centre_stmt.where(WorkCentre.branch_id == branch_id)
    centres = (await db.execute(centre_stmt.order_by(WorkCentre.name))).scalars().all()
    start = period.from_date if period and period.from_date else today.replace(day=1)
    end = period.to_date if period and period.to_date else today
    days = (end - start).days + 1
    rows = []
    for c in centres:
        working = {int(d) for d in (c.working_days or "").split(",") if d.strip().isdigit()}
        open_days = sum(1 for n in range(max(days, 0)) if (start.toordinal() + n) % 7 + 1 in working) if working else days
        available = Decimal(open_days) * _d(c.hours_per_day) * max(int(c.max_parallel or 1), 1)
        planned_rows = (await db.execute(select(ProductionOrder.planned_start_at, ProductionOrder.planned_end_at).where(
            ProductionOrder.work_centre_id == c.id, ProductionOrder.status.not_in(("cancelled",)),
            ProductionOrder.planned_start_at.is_not(None), ProductionOrder.planned_end_at.is_not(None)))).all()
        window = (datetime.combine(start, datetime.min.time(), UTC), datetime.combine(end, datetime.max.time(), UTC))
        planned_h = sum((max(Decimal((min(e, window[1]) - max(s, window[0])).total_seconds()), ZERO) / 3600 for s, e in planned_rows if e > s), ZERO)
        stage_rows = (await db.execute(select(OrderStage.started_at, OrderStage.finished_at).where(
            OrderStage.work_centre_id == c.id, OrderStage.status == "done", OrderStage.finished_at.is_not(None)))).all()
        actual_h = sum((Decimal((f - s).total_seconds()) / 3600 for s, f in stage_rows if s and f and s.date() >= start and f.date() <= end), ZERO)
        rows.append({"id": c.id, "code": c.code, "name": c.name, "kind": c.kind, "available_hours": available.quantize(Decimal("0.1")),
                     "planned_hours": planned_h.quantize(Decimal("0.1")), "actual_hours": actual_h.quantize(Decimal("0.1")),
                     "planned_utilisation_pct": round(float(planned_h * 100 / available), 1) if available else None,
                     "actual_utilisation_pct": round(float(actual_h * 100 / available), 1) if available else None})
    return rows[offset:offset + limit], len(rows), {"from": start, "to": end}


# ── Work in progress, quality, issuance and rework ───────────────────────────

async def wip(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None) -> dict:
    """Open work orders: what was issued, used and made, the stage they are at, their accumulated cost and the value still in progress
    (materials issued and not yet used or returned, the same figure the month-close check compares with account 1220)."""
    from app.modules.manufacturing.models.execution import ProductionOutput
    stmt = select(ProductionOrder).where(ProductionOrder.tenant_id == tenant_id, ProductionOrder.status.in_(("approved", "in_progress")))
    if branch_id is not None:
        stmt = stmt.where(ProductionOrder.branch_id == branch_id)
    orders = (await db.execute(stmt.order_by(ProductionOrder.created_at))).unique().scalars().all()
    ids = [o.id for o in orders]
    moves = (await db.execute(select(MaterialMove).where(MaterialMove.production_order_id.in_(ids)))).scalars().all() if ids else []
    stages = (await db.execute(select(OrderStage).where(OrderStage.production_order_id.in_(ids), OrderStage.status == "in_progress"))).scalars().all() if ids else []
    last_run = dict((await db.execute(select(ProductionOutput.production_order_id, func.max(ProductionOutput.created_at))
                                      .where(ProductionOutput.production_order_id.in_(ids)).group_by(ProductionOutput.production_order_id))).all()) if ids else {}
    today, now = _today(None)
    rows, total_value, total_left_units, issued_unused = [], ZERO, 0, ZERO
    for o in orders:
        mine = [m for m in moves if m.production_order_id == o.id]
        issued = sum((_d(m.cost) for m in mine if m.kind == "issue"), ZERO)
        out_of_wip = sum((_d(m.cost) for m in mine if m.kind == "return" or m.from_wip), ZERO)
        value = issued - out_of_wip
        left = max(int(o.quantity) - int(o.produced_good_qty or 0) - int(o.produced_rejected_qty or 0) - int(o.cancelled_qty or 0), 0)
        stage = next((s.name for s in stages if s.production_order_id == o.id), None)
        last = max(filter(None, [o.updated_at, last_run.get(o.id), *[m.created_at for m in mine]]), default=None)
        rows.append({"id": o.id, "order_number": o.order_number, "product_name": o.product_name, "status": o.status, "stage": stage,
                     "paused": o.paused_at is not None, "planned": int(o.quantity), "completed": int(o.produced_good_qty or 0) + int(o.produced_rejected_qty or 0),
                     "remaining": left, "materials_issued": _money(issued), "materials_used": _money(sum((_d(m.cost) for m in mine if m.from_wip), ZERO)),
                     "wip_value": _money(value), "accumulated_cost": _money(_d(o.total_cost) + value), "last_activity": last, "delayed": _delayed(o, today, now)})
        total_value += value
        total_left_units += left
        issued_unused += value
    return {"active_orders": len(rows), "units_in_progress": total_left_units, "wip_value": _money(total_value), "issued_not_used": _money(issued_unused),
            "stages_in_progress": len(stages), "delayed": sum(1 for r in rows if r["delayed"]), "orders": rows}


async def quality_summary(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, period: DatePeriod | None) -> dict:
    from app.modules.inventory.models.batch import InventoryBatch
    from app.modules.manufacturing.models.quality import QualityCheck
    checks = select(QualityCheck.result, QualityCheck.stage, func.count()).join(InventoryBatch, InventoryBatch.id == QualityCheck.batch_id).where(
        QualityCheck.tenant_id == tenant_id)
    if branch_id is not None:
        checks = checks.where(InventoryBatch.branch_id == branch_id)
    if period is not None and period.active:
        checks = period.apply(checks, QualityCheck.created_at)
    counts = (await db.execute(checks.group_by(QualityCheck.result, QualityCheck.stage))).all()
    by_result: dict[str, int] = defaultdict(int)
    by_stage: dict[str, dict] = {}
    for result, stage, n in counts:
        by_result[result] += n
        by_stage.setdefault(stage, {"pending": 0, "pass": 0, "fail": 0})[result] = n
    batches = select(InventoryBatch.status, func.count(), func.coalesce(func.sum(InventoryBatch.quantity), 0), func.coalesce(func.sum(InventoryBatch.qty_rejected), 0)
                     ).where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.production_order_id.is_not(None))
    if branch_id is not None:
        batches = batches.where(InventoryBatch.branch_id == branch_id)
    if period is not None and period.active:
        batches = period.apply(batches, InventoryBatch.created_at)
    status_rows = (await db.execute(batches.group_by(InventoryBatch.status))).all()
    made = sum((_d(q) for _, _, q, _ in status_rows), ZERO)
    rejected = sum((_d(r) for _, _, _, r in status_rows), ZERO)
    status = {st: n for st, n, _, _ in status_rows}
    return {"checks_pending": by_result.get("pending", 0), "checks_passed": by_result.get("pass", 0), "checks_failed": by_result.get("fail", 0),
            "by_stage": by_stage, "batches_pending": status.get("pending_inspection", 0), "batches_on_hold": status.get("quarantined", 0),
            "rework_required": status.get("rework", 0), "rejection_rate_pct": round(float(rejected * 100 / made), 2) if made else None}


async def _more(db: AsyncSession, tenant_id: uuid.UUID, kind: str, branch_id: uuid.UUID | None, period: DatePeriod | None, filters: dict | None) -> tuple[list[dict], dict]:
    if kind == "made_at_sale":
        return await _made_at_sale(db, tenant_id, branch_id, period)
    if kind == "wip":
        data = await wip(db, tenant_id, branch_id)
        return data["orders"], {"wip_value": data["wip_value"], "remaining": data["units_in_progress"]}
    if kind == "issuance":
        stmt = (select(MaterialMove, ProductionOrder.order_number, ProductionItem.product_name).join(ProductionOrder, ProductionOrder.id == MaterialMove.production_order_id)
                .outerjoin(ProductionItem, ProductionItem.id == MaterialMove.item_id)
                .where(MaterialMove.tenant_id == tenant_id, MaterialMove.kind.in_(("issue", "return", "damage"))))
        if branch_id is not None:
            stmt = stmt.where(ProductionOrder.branch_id == branch_id)
        if period is not None and period.active:
            stmt = period.apply(stmt, MaterialMove.created_at)
        rows = [{"id": m.id, "date": m.created_at, "order_number": number, "material": name, "kind": m.kind, "quantity": _d(m.quantity),
                 "cost": _money(m.cost), "reason": m.reason} for m, number, name in (await db.execute(stmt.order_by(MaterialMove.created_at.desc()))).all()]
        return rows, {"issued": _money(sum((r["cost"] for r in rows if r["kind"] == "issue"), ZERO)),
                      "returned": _money(sum((r["cost"] for r in rows if r["kind"] == "return"), ZERO))}
    if kind == "quality":
        from app.modules.inventory.models.batch import InventoryBatch
        from app.modules.manufacturing.models.quality import QualityCheck
        stmt = (select(QualityCheck, InventoryBatch.batch_number, InventoryBatch.status, ProductionOrder.order_number)
                .join(InventoryBatch, InventoryBatch.id == QualityCheck.batch_id)
                .outerjoin(ProductionOrder, ProductionOrder.id == InventoryBatch.production_order_id).where(QualityCheck.tenant_id == tenant_id))
        if branch_id is not None:
            stmt = stmt.where(InventoryBatch.branch_id == branch_id)
        if period is not None and period.active:
            stmt = period.apply(stmt, QualityCheck.created_at)
        rows = [{"id": c.id, "date": c.created_at, "batch_number": number, "batch_status": bstatus, "order_number": order, "stage": c.stage,
                 "check": c.name, "acceptable_range": c.acceptable_range, "result_value": c.result_value, "result": c.result}
                for c, number, bstatus, order in (await db.execute(stmt.order_by(QualityCheck.created_at.desc()))).all()]
        return rows, {"passed": sum(1 for r in rows if r["result"] == "pass"), "failed": sum(1 for r in rows if r["result"] == "fail")}
    # rework orders
    from app.modules.inventory.models.batch import InventoryBatch
    stmt = (select(ProductionOrder, InventoryBatch.batch_number).outerjoin(InventoryBatch, InventoryBatch.id == ProductionOrder.rework_of_batch_id)
            .where(ProductionOrder.tenant_id == tenant_id, ProductionOrder.kind == "rework"))
    if branch_id is not None:
        stmt = stmt.where(ProductionOrder.branch_id == branch_id)
    if period is not None and period.active:
        stmt = period.apply(stmt, ProductionOrder.created_at)
    rows = [{"id": o.id, "order_number": o.order_number, "product_name": o.product_name, "batch_number": number, "quantity": int(o.quantity),
             "saved": int(o.produced_good_qty or 0), "not_saved": int(o.produced_rejected_qty or 0), "status": o.status, "reason": o.notes,
             "rework_cost": _money(o.total_cost), "created_at": o.created_at}
            for o, number in (await db.execute(stmt.order_by(ProductionOrder.created_at.desc()))).unique().all()]
    return rows, {"rework_cost": _money(sum((r["rework_cost"] for r in rows), ZERO))}


async def _made_at_sale(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, period: DatePeriod | None) -> tuple[list[dict], dict]:
    """Products made when sold (refills): units sold on completed sales, revenue without VAT, the materials' cost and the margin, per
    product; and the materials those sales used (net of what voids and returns put back)."""
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.models.warehouse import StockMovement
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    lines_used = select(StockMovement.reference_id).where(StockMovement.tenant_id == tenant_id, StockMovement.movement_type == "used_at_sale",
                                                          StockMovement.reference_type == "order_item")
    revenue = func.coalesce(OrderItem.taxable_base, OrderItem.line_total)
    stmt = (select(OrderItem.product_id, OrderItem.product_name, func.sum(OrderItem.quantity), func.sum(revenue),
                   func.sum(OrderItem.quantity * func.coalesce(OrderItem.cost_at_sale, 0)))
            .join(Order, Order.id == OrderItem.order_id)
            .where(Order.tenant_id == tenant_id, Order.status == "Completed", OrderItem.id.in_(lines_used))
            .group_by(OrderItem.product_id, OrderItem.product_name))
    if branch_id is not None:
        stmt = stmt.where(Order.branch_id == branch_id)
    if period is not None and period.active:
        stmt = period.apply(stmt, Order.ordered_at)
    rows = []
    for product_id, name, qty, rev, cost in (await db.execute(stmt.order_by(func.sum(OrderItem.quantity).desc()))).all():
        qty, rev, cost = _d(qty), _money(_d(rev)), _money(_d(cost))
        rows.append({"id": product_id, "product_name": name, "units_sold": qty, "revenue": rev, "material_cost": cost, "margin": _money(rev - cost),
                     "margin_per_unit": _money((rev - cost) / qty) if qty else ZERO, "margin_pct": round(float((rev - cost) * 100 / rev), 2) if rev else None})
    used = (select(Product.name, func.sum(-StockMovement.quantity)).join(Product, Product.id == StockMovement.product_id)
            .where(StockMovement.tenant_id == tenant_id, StockMovement.reference_type == "order_item",
                   StockMovement.movement_type.in_(("used_at_sale", "customer_return")), StockMovement.reference_id.in_(lines_used))
            .group_by(Product.name))
    if branch_id is not None:
        from app.modules.inventory.models.warehouse import Warehouse
        used = used.join(Warehouse, Warehouse.id == StockMovement.warehouse_id).where(Warehouse.branch_id == branch_id)
    if period is not None and period.active:
        used = period.apply(used, StockMovement.created_at)
    materials = [{"material": n, "quantity": _d(q)} for n, q in (await db.execute(used)).all()]
    revenue_total, cost_total = sum((r["revenue"] for r in rows), ZERO), sum((r["material_cost"] for r in rows), ZERO)
    return rows, {"units_sold": sum((r["units_sold"] for r in rows), ZERO), "revenue": revenue_total, "material_cost": cost_total,
                  "margin": _money(revenue_total - cost_total), "materials_used": materials}


# ── Manufacturing Overview (one call for the whole page) ─────────────────────

KPI_KEYS = ("total_orders", "in_progress_orders", "completed_orders", "yield_pct", "total_cost", "cost_per_good_unit")


async def overview(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, period: DatePeriod | None, filters: dict | None = None) -> dict:
    """Everything the Manufacturing Overview shows, in one round trip: the dashboard figures, the same KPIs for the previous period of the
    same length, planned against actual output, output by product, the tab tables and recent activity."""
    from datetime import timedelta

    from app.modules.audit.models.audit import AuditLog
    from app.modules.inventory.models.batch import InventoryBatch
    from app.modules.inventory.models.product import Product
    from app.modules.manufacturing.models.quality import MaterialReservation
    from app.modules.tenants.models import User
    data = await dashboard(db, tenant_id, branch_id, period, filters)
    previous = None
    if period is not None and period.from_date and period.to_date:
        days = (period.to_date - period.from_date).days + 1
        before = DatePeriod(from_date=period.from_date - timedelta(days=days), to_date=period.from_date - timedelta(days=1), timezone=period.timezone)
        prev = await dashboard(db, tenant_id, branch_id, before, filters)
        if prev["total_orders"]:
            previous = {k: prev[k] for k in KPI_KEYS}
    orders = (await db.execute(_orders_stmt(tenant_id, branch_id, period, filters=filters).order_by(ProductionOrder.created_at.desc()))).unique().scalars().all()
    today, now = _today(period)

    # Planned vs actual by month (planned by the order's date, actual by when output was completed) and output by product.
    months: dict[str, dict] = {}
    by_product: dict[str, dict] = {}
    for o in orders:
        if o.status == "cancelled":
            continue
        planned_on = o.scheduled_date or (o.created_at.date() if o.created_at else None)
        if planned_on:
            m = months.setdefault(planned_on.strftime("%Y-%m"), {"month": planned_on.strftime("%Y-%m"), "planned": 0, "actual": 0, "good": 0})
            m["planned"] += int(o.quantity)
        good, rejected = int(o.produced_good_qty or o.good_qty or 0), int(o.produced_rejected_qty or o.rejected_qty or 0)
        if o.completed_at and good + rejected:
            m = months.setdefault(o.completed_at.strftime("%Y-%m"), {"month": o.completed_at.strftime("%Y-%m"), "planned": 0, "actual": 0, "good": 0})
            m["actual"] += good + rejected
            m["good"] += good
        if good + rejected:
            p = by_product.setdefault(o.product_name or "—", {"product": o.product_name or "—", "good": 0, "rejected": 0})
            p["good"] += good
            p["rejected"] += rejected
    series = sorted(months.values(), key=lambda m: m["month"])[-12:]
    for m in series:
        m["yield_pct"] = round(m["good"] * 100 / m["actual"], 1) if m["actual"] else None

    # Production orders tab.
    order_rows = []
    for o in orders[:300]:
        made = int(o.produced_good_qty or o.good_qty or 0) + int(o.produced_rejected_qty or o.rejected_qty or 0)
        order_rows.append({"id": o.id, "order_number": o.order_number, "product_name": o.product_name, "planned": int(o.quantity), "actual": made,
                           "good": int(o.produced_good_qty or o.good_qty or 0), "status": o.status, "paused": o.paused_at is not None,
                           "progress_pct": min(100, round(made * 100 / int(o.quantity))) if o.quantity else 0,
                           "expected": o.planned_end_at or o.scheduled_date, "delayed": _delayed(o, today, now), "priority": o.priority})

    # Material requirements tab: what open orders still need from stock, against stock and reservations.
    open_orders = [o for o in orders if o.status in OPEN]
    need: dict[uuid.UUID, dict] = {}
    for o in open_orders:
        for i in o.items:
            if i.product_id is None:
                continue
            left = _d(i.quantity_required) + _d(i.wastage_quantity) - _d(i.issued_qty) - (_d(i.actual_quantity) if not _d(i.issued_qty) else ZERO)
            if left <= 0:
                continue
            e = need.setdefault(i.product_id, {"product_id": i.product_id, "material": i.product_name, "unit": i.unit_of_measure, "required": ZERO, "orders": []})
            e["required"] += left
            if o.order_number not in e["orders"]:
                e["orders"].append(o.order_number)
    stock = dict((await db.execute(select(Product.id, Product.stock).where(Product.id.in_(set(need))))).all()) if need else {}
    reserved = dict((await db.execute(select(MaterialReservation.product_id, func.sum(MaterialReservation.quantity)).where(
        MaterialReservation.tenant_id == tenant_id, MaterialReservation.status == "active", MaterialReservation.product_id.in_(set(need)))
        .group_by(MaterialReservation.product_id))).all()) if need else {}
    material_rows = []
    for pid, e in need.items():
        available = _d(stock.get(pid))
        material_rows.append({**e, "available": available, "reserved": _d(reserved.get(pid)), "shortage": max(e["required"] - available, ZERO)})
    material_rows.sort(key=lambda r: (-r["shortage"], r["material"] or ""))

    # Quality tab: production batches and what inspection decided.
    bq = select(InventoryBatch).where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.production_order_id.is_not(None))
    if branch_id is not None:
        bq = bq.where(InventoryBatch.branch_id == branch_id)
    if period is not None and period.active:
        bq = period.apply(bq, InventoryBatch.created_at)
    batches = (await db.execute(bq.order_by(InventoryBatch.created_at.desc()).limit(300))).unique().scalars().all()
    names = dict((await db.execute(select(Product.id, Product.name).where(Product.id.in_({b.product_id for b in batches})))).all()) if batches else {}
    quality_rows = [{"id": b.id, "batch_number": b.batch_number, "product_name": names.get(b.product_id), "inspected": _d(b.quantity),
                     "accepted": max(_d(b.quantity) - _d(b.qty_rejected) - _d(b.qty_on_hold), ZERO), "rejected": _d(b.qty_rejected),
                     "on_hold": _d(b.qty_on_hold), "result": b.status, "created_at": b.created_at} for b in batches]
    failed = sum(1 for b in batches if b.status in ("quarantined", "rejected", "rework"))

    # Costing summary.
    done = [o for o in orders if o.status in DONE or int(o.completion_count or 0)]
    estimated = sum((_d(o.estimated_cost) for o in done if o.estimated_cost is not None), ZERO)
    actual_on_estimated = sum(((_d(o.total_cost) if o.total_cost is not None else _d(o.material_cost)) for o in done if o.estimated_cost is not None), ZERO)
    overruns = [o for o in done if o.estimated_cost is not None and (_d(o.total_cost) if o.total_cost is not None else _d(o.material_cost)) > _d(o.estimated_cost) * Decimal("1.1")]
    costing = {"total_cost": data["total_cost"], "cost_per_good_unit": data["cost_per_good_unit"], "material_cost": data["material_cost"],
               "labour_cost": data["labour_cost"], "machine_cost": data["machine_cost"], "overhead_cost": data["overhead_cost"],
               "estimated_cost": _money(estimated) if estimated else None, "variance": _money(actual_on_estimated - estimated) if estimated else None}

    alerts = list(data["alerts"])
    if failed:
        alerts.append({"kind": "inspection_failed", "tone": "error", "text": f"{failed} batch(es) failed inspection or are on hold"})
    if data["downtime_minutes"]:
        alerts.append({"kind": "downtime", "tone": "info", "text": f"{round(data['downtime_minutes'] / 60, 1)} h of production downtime recorded"})
    if overruns:
        alerts.append({"kind": "cost_overrun", "tone": "warning",
                       "text": "Cost more than 10% over estimate: " + ", ".join(o.order_number for o in overruns[:5])})
    if not data.get("material_shortages") and any(r["shortage"] > 0 for r in material_rows):
        alerts.append({"kind": "shortage", "tone": "error", "text": f"{sum(1 for r in material_rows if r['shortage'] > 0)} material(s) short for open work orders"})

    # Recent activity, from the audit trail of work orders, batches and plans.
    aq = (select(AuditLog.created_at, AuditLog.action, AuditLog.summary, AuditLog.actor_name, User.full_name)
          .outerjoin(User, User.id == AuditLog.actor_user_id)
          .where(AuditLog.tenant_id == tenant_id, AuditLog.entity_type.in_(("production_order", "batch", "production_plan")))
          .order_by(AuditLog.created_at.desc()).limit(25))
    activity = [{"at": at, "action": action, "summary": summary, "by": actor or name} for at, action, summary, actor, name in (await db.execute(aq)).all()]

    return {**data, "previous": previous, "planned_vs_actual": series, "by_product": sorted(by_product.values(), key=lambda p: -p["good"])[:10],
            "orders_table": order_rows, "materials_table": material_rows, "quality_table": quality_rows, "costing": costing, "alerts": alerts,
            "activity": activity}
