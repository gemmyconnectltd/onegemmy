"""Production planning: what to make, how much and when, before any work order exists.

Demand    open sales orders (Pending / Awaiting Approval: stock not yet taken) and finished goods below their minimum stock, less stock
          on hand and what open work orders will already make. Only products with an approved recipe can be planned.
Plan      lines of product, quantity, dates, work centre and priority; edited while draft.
Check     materials for every line (multi-level, against stock and what other open orders need) and, where work centres are set up,
          their capacity over the plan's dates and any conflicts.
Approve   someone other than the planner (the business's work-order approval rule), then
Generate  draft work orders, one per line, each going through its own submit and approval as any work order. Nothing is bought:
          shortages are for Material planning, which raises requisitions for approval.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.bom import BillOfMaterial
from app.modules.manufacturing.models.execution import (
    ProductionPlan,
    ProductionPlanLine,
    WorkCentre,
)
from app.modules.manufacturing.models.production_order import ProductionOrder

ZERO = Decimal(0)
OPEN = ("draft", "submitted", "approved", "in_progress")
PRIORITIES = ("low", "normal", "high", "urgent")


def _d(v) -> Decimal:
    return Decimal(str(v if v is not None else 0))


async def _approved_boms(db: AsyncSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, BillOfMaterial]:
    rows = (await db.execute(select(BillOfMaterial).where(BillOfMaterial.tenant_id == tenant_id, BillOfMaterial.status == "Approved"))).unique().scalars().all()
    return {b.product_id: b for b in rows if b.product_id}


async def demand(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None) -> list[dict]:
    """Products worth making now: open sales demand and reorder levels against stock and open work orders."""
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    boms = await _approved_boms(db, tenant_id)
    if not boms:
        return []
    stmt = (select(OrderItem.product_id, func.sum(OrderItem.quantity), func.min(Order.due_date), func.count(func.distinct(Order.id)))
            .join(Order, Order.id == OrderItem.order_id)
            .where(Order.tenant_id == tenant_id, Order.status.in_(("Pending", "Awaiting Approval")), OrderItem.product_id.in_(set(boms)),
                   Order.archived_at.is_(None)))
    if branch_id is not None:
        stmt = stmt.where(Order.branch_id == branch_id)
    sales = {pid: (_d(q), due, n) for pid, q, due, n in (await db.execute(stmt.group_by(OrderItem.product_id))).all()}
    making = dict((await db.execute(select(ProductionOrder.product_id, func.sum(ProductionOrder.quantity - ProductionOrder.produced_good_qty))
                                    .where(ProductionOrder.tenant_id == tenant_id, ProductionOrder.status.in_(OPEN), ProductionOrder.kind == "standard",
                                           ProductionOrder.product_id.in_(set(boms))).group_by(ProductionOrder.product_id))).all())
    products = {p.id: p for p in (await db.execute(select(Product).where(Product.id.in_(set(boms))))).unique().scalars().all()}
    out = []
    for pid, product in products.items():
        sold, due, orders = sales.get(pid, (ZERO, None, 0))
        stock, coming = _d(product.stock), _d(making.get(pid))
        minimum = _d(product.min_stock)
        for_sales = max(sold - stock - coming, ZERO)
        for_reorder = max(minimum - max(stock + coming - sold, ZERO), ZERO)
        need = for_sales + (for_reorder if for_sales == 0 else max(for_reorder - for_sales, ZERO))
        if need <= 0:
            continue
        out.append({"product_id": pid, "name": product.name, "sku": product.sku, "bom_id": boms[pid].id, "bom": f"{boms[pid].name} v{boms[pid].version}",
                    "on_hand": stock, "in_production": coming, "sales_demand": sold, "sales_orders": orders, "earliest_due": due,
                    "min_stock": minimum, "suggested": int(need.to_integral_value(rounding=ROUND_CEILING)),
                    "source": "sales" if for_sales > 0 else "reorder"})
    return sorted(out, key=lambda r: (r["source"] != "sales", r["earliest_due"] or date.max, r["name"]))


async def _get(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID, lock: bool = False) -> ProductionPlan:
    stmt = select(ProductionPlan).where(ProductionPlan.id == plan_id, ProductionPlan.tenant_id == tenant_id)
    if lock:
        stmt = stmt.with_for_update(of=ProductionPlan)
    plan = (await db.execute(stmt)).unique().scalar_one_or_none()
    if plan is None:
        raise NotFoundError("Production plan not found")
    return plan


async def _lines(db: AsyncSession, tenant_id: uuid.UUID, plan: ProductionPlan, lines: list[dict]) -> None:
    boms = await _approved_boms(db, tenant_id)
    plan.lines.clear()
    await db.flush()
    if not lines:
        raise ValidationError("Add at least one product to the plan")
    for line in lines:
        pid = uuid.UUID(str(line["product_id"]))
        product = await db.get(Product, pid)
        if product is None or product.tenant_id != tenant_id:
            raise ValidationError("A product is not in this business")
        if pid not in boms:
            raise ValidationError(f"'{product.name}' has no approved recipe; approve its BOM before planning it")
        qty = int(line.get("quantity") or 0)
        if qty <= 0:
            raise ValidationError(f"Plan a positive quantity of '{product.name}'")
        start, due = line.get("start_date"), line.get("due_date")
        start = date.fromisoformat(str(start)) if start else None
        due = date.fromisoformat(str(due)) if due else None
        if start and due and due < start:
            raise ValidationError(f"'{product.name}' is due before it starts")
        centre = line.get("work_centre_id")
        if centre:
            wc = await db.get(WorkCentre, uuid.UUID(str(centre)))
            if wc is None or wc.tenant_id != tenant_id:
                raise ValidationError("A work centre is not in this business")
        priority = line.get("priority") or "normal"
        if priority not in PRIORITIES:
            raise ValidationError(f"Priority is one of: {', '.join(PRIORITIES)}")
        plan.lines.append(ProductionPlanLine(plan_id=plan.id, product_id=pid, product_name=product.name, bom_id=boms[pid].id, quantity=qty,
                                             start_date=start, due_date=due, work_centre_id=uuid.UUID(str(centre)) if centre else None,
                                             priority=priority, source=line.get("source") or "manual"))


async def create_plan(db: AsyncSession, tenant_id: uuid.UUID, *, name: str, lines: list[dict], notes: str | None, branch_id, actor_id) -> ProductionPlan:
    if not (name or "").strip():
        raise ValidationError("Name the plan (e.g. Week 51)")
    count = (await db.execute(select(func.count()).select_from(ProductionPlan).where(ProductionPlan.tenant_id == tenant_id))).scalar_one()
    plan = ProductionPlan(tenant_id=tenant_id, branch_id=branch_id, reference=f"PP-{count + 1:04d}", name=name.strip(), notes=notes, created_by=actor_id,
                          lines=[])
    db.add(plan)
    await db.flush()
    await _lines(db, tenant_id, plan, lines)
    await _audit(db, plan, actor_id, "create", f"plan created with {len(lines)} line(s)")
    return plan


async def update_plan(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID, *, name: str | None, lines: list[dict] | None, notes: str | None,
                      actor_id) -> ProductionPlan:
    plan = await _get(db, tenant_id, plan_id, lock=True)
    if plan.status != "draft":
        raise ConflictError(f"A {plan.status} plan can't be edited")
    if name is not None:
        plan.name = name.strip() or plan.name
    if notes is not None:
        plan.notes = notes
    if lines is not None:
        await _lines(db, tenant_id, plan, lines)
    await _audit(db, plan, actor_id, "update", "plan edited")
    return plan


async def check_plan(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID) -> dict:
    """Materials and capacity for the whole plan: shortages against stock (less what other open orders still need) and work-centre load."""
    from app.modules.manufacturing.service.bom_engine import explode
    plan = await _get(db, tenant_id, plan_id)
    need: dict[uuid.UUID, dict] = {}
    for line in plan.lines:
        if line.bom_id is None:
            continue
        bom = await db.get(BillOfMaterial, line.bom_id)
        for n in await explode(db, tenant_id, bom, Decimal(line.quantity)):
            e = need.setdefault(n.product_id, {"product_id": n.product_id, "name": n.name, "needed": ZERO, "for": []})
            e["needed"] += n.quantity
            if line.product_name not in e["for"]:
                e["for"].append(line.product_name)
    # What other open work orders still have to take from stock.
    committed: dict[uuid.UUID, Decimal] = {}
    for o in (await db.execute(select(ProductionOrder).where(ProductionOrder.tenant_id == tenant_id, ProductionOrder.status.in_(OPEN)))).unique().scalars().all():
        for i in o.items:
            if i.product_id:
                left = _d(i.quantity_required) + _d(i.wastage_quantity) - _d(i.issued_qty) - (_d(i.actual_quantity) if not _d(i.issued_qty) else ZERO)
                committed[i.product_id] = committed.get(i.product_id, ZERO) + max(left, ZERO)
    stock = dict((await db.execute(select(Product.id, Product.stock).where(Product.id.in_(set(need))))).all()) if need else {}
    materials = []
    for pid, e in need.items():
        free = _d(stock.get(pid)) - committed.get(pid, ZERO)
        materials.append({**e, "on_hand": _d(stock.get(pid)), "committed": committed.get(pid, ZERO), "free": free, "short": max(e["needed"] - free, ZERO)})
    materials.sort(key=lambda m: (-m["short"], m["name"]))
    # Capacity: hours each work centre needs for its lines, against what it has between their dates.
    capacity = []
    by_centre: dict[uuid.UUID, list[ProductionPlanLine]] = {}
    for line in plan.lines:
        if line.work_centre_id:
            by_centre.setdefault(line.work_centre_id, []).append(line)
    for centre_id, lines in by_centre.items():
        wc = await db.get(WorkCentre, centre_id)
        hours = sum((Decimal(line.quantity) / _d(wc.capacity_per_hour) for line in lines), ZERO) if wc.capacity_per_hour else None
        starts = [line.start_date for line in lines if line.start_date]
        ends = [line.due_date or line.start_date for line in lines if line.due_date or line.start_date]
        available = None
        if starts and ends:
            working = {int(d) for d in (wc.working_days or "").split(",") if d.strip().isdigit()} or set(range(1, 8))
            days = sum(1 for n in range((max(ends) - min(starts)).days + 1) if (min(starts).toordinal() + n) % 7 + 1 in working)
            available = Decimal(days) * _d(wc.hours_per_day) * max(int(wc.max_parallel or 1), 1)
        capacity.append({"work_centre_id": centre_id, "name": wc.name, "hours_needed": hours.quantize(Decimal("0.1")) if hours is not None else None,
                         "hours_available": available, "over": bool(hours is not None and available is not None and hours > available)})
    return {"plan_id": plan.id, "materials": materials, "short_materials": sum(1 for m in materials if m["short"] > 0), "capacity": capacity,
            "over_capacity": sum(1 for c in capacity if c["over"])}


async def approve_plan(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID, actor) -> ProductionPlan:
    from app.core.sod import enforce, is_owner_role
    plan = await _get(db, tenant_id, plan_id, lock=True)
    if plan.status != "draft":
        raise ConflictError(f"Only a draft plan can be approved (this one is {plan.status})")
    if not plan.lines:
        raise ValidationError("The plan has no lines")
    await enforce(db, tenant_id, "work_order_approval", creator_id=plan.created_by, actor_id=actor.id, actor_is_owner=is_owner_role(actor),
                  branch_id=plan.branch_id, entity_type="production_plan", entity_id=str(plan.id))
    plan.status, plan.approved_by, plan.approved_at = "approved", actor.id, datetime.now(UTC)
    await _audit(db, plan, actor.id, "approve", "plan approved")
    return plan


async def generate_orders(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID, actor) -> list[uuid.UUID]:
    """One draft work order per line of an approved plan (each then goes through its own submit and approval)."""
    from app.modules.manufacturing.schemas import ProductionOrderCreate
    from app.modules.manufacturing.service.production_order import create_production_order
    plan = await _get(db, tenant_id, plan_id, lock=True)
    if plan.status != "approved":
        raise ConflictError("Approve the plan before generating its work orders")
    made = []
    lines = [(line.id, line.product_id, line.bom_id, line.quantity, line.start_date, line.priority, line.work_centre_id) for line in plan.lines
             if line.production_order_id is None]
    reference, branch_id = plan.reference, plan.branch_id
    for line_id, product_id, bom_id, quantity, start, priority, centre in lines:
        order = await create_production_order(db, tenant_id, ProductionOrderCreate(product_id=product_id, quantity=quantity, bom_id=bom_id,
                                                                                   scheduled_date=start, priority=priority, notes=f"From plan {reference}"),
                                              branch_id, actor_id=actor.id)
        row = await db.get(ProductionOrder, order.id)
        row.plan_id = plan_id
        if centre:
            row.work_centre_id = centre
        line = await db.get(ProductionPlanLine, line_id)
        line.production_order_id = order.id
        made.append(order.id)
    plan = await _get(db, tenant_id, plan_id, lock=True)
    plan.status = "generated"
    await _audit(db, plan, actor.id, "generate", f"{len(made)} work order(s) generated")
    await db.commit()
    return made


async def cancel_plan(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID, reason: str, actor_id) -> ProductionPlan:
    plan = await _get(db, tenant_id, plan_id, lock=True)
    if plan.status in ("generated", "cancelled"):
        raise ConflictError(f"A {plan.status} plan can't be cancelled; cancel its work orders instead" if plan.status == "generated" else "Already cancelled")
    if not (reason or "").strip():
        raise ValidationError("Say why the plan is cancelled")
    plan.status, plan.cancel_reason = "cancelled", reason.strip()
    await _audit(db, plan, actor_id, "cancel", f"plan cancelled: {reason.strip()}")
    return plan


async def list_plans(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, status: str | None, offset: int, limit: int) -> tuple[list[ProductionPlan], int]:
    stmt = select(ProductionPlan).where(ProductionPlan.tenant_id == tenant_id)
    if branch_id is not None:
        stmt = stmt.where(ProductionPlan.branch_id == branch_id)
    if status:
        stmt = stmt.where(ProductionPlan.status == status)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(ProductionPlan.created_at.desc()).offset(offset).limit(limit))).unique().scalars().all()
    return list(rows), total


def read(plan: ProductionPlan) -> dict:
    return {"id": plan.id, "reference": plan.reference, "name": plan.name, "status": plan.status, "notes": plan.notes, "branch_id": plan.branch_id,
            "created_by": plan.created_by, "approved_by": plan.approved_by, "approved_at": plan.approved_at, "cancel_reason": plan.cancel_reason,
            "created_at": plan.created_at,
            "lines": [{"id": line.id, "product_id": line.product_id, "product_name": line.product_name, "bom_id": line.bom_id, "quantity": line.quantity,
                       "start_date": line.start_date, "due_date": line.due_date, "work_centre_id": line.work_centre_id, "priority": line.priority,
                       "source": line.source, "production_order_id": line.production_order_id} for line in plan.lines]}


async def _audit(db: AsyncSession, plan: ProductionPlan, user_id, action: str, summary: str) -> None:
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=plan.tenant_id, actor_user_id=user_id, actor_name=None, action=f"production_plan.{action}",
                       entity_type="production_plan", entity_id=str(plan.id), summary=f"{plan.reference}: {summary}")
