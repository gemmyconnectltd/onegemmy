"""Material requirements planning (businesses with "Material planning (MRP)" switched on).

Demand   every open work order (draft to in progress) due within the horizon: what each material line still has to take from stock (its
         plan plus wastage, less what was already issued or consumed). A component with its own approved recipe is a sub-assembly: what
         stock can't cover becomes a "make" suggestion and is exploded into its materials (multi-level, `bom_engine.explode`).
Supply   stock on hand (in the branch's warehouse when looking at one branch) and purchase orders not yet received, with their dates.
Result   per material: demand, on hand, on order, shortage, the quantity to buy (covering the shortage and the minimum stock), when it is
         needed (earliest scheduled order), when it could arrive (supplier lead time) and whether that is too late.

Raising requisitions creates ordinary Pending purchase requisitions for the people who approve purchases; nothing is ordered or approved
automatically.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.supplier import Supplier
from app.modules.manufacturing.models.execution import MaterialMove
from app.modules.manufacturing.models.production_order import ProductionOrder

ZERO = Decimal(0)
OPEN = ("draft", "submitted", "approved", "in_progress")


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _n(value) -> str:
    return f"{float(value or 0):g}"


async def _taken_from_stock(db: AsyncSession, order_ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """Per work-order line: what already left stock for it (issued, less returned, plus anything a run took straight from stock)."""
    taken: dict[uuid.UUID, Decimal] = {}
    if not order_ids:
        return taken
    for m in (await db.execute(select(MaterialMove).where(MaterialMove.production_order_id.in_(order_ids)))).scalars().all():
        if m.item_id is None:
            continue
        if m.kind == "issue" or (m.kind in ("consume", "wastage", "damage") and not m.from_wip):
            taken[m.item_id] = taken.get(m.item_id, ZERO) + _d(m.quantity)
        elif m.kind == "return":
            taken[m.item_id] = taken.get(m.item_id, ZERO) - _d(m.quantity)
    return taken


async def requirements(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None, horizon_days: int = 30) -> dict:
    from app.modules.manufacturing.service.bom_engine import approved_for, explode
    from app.modules.manufacturing.service.settings import require
    await require(db, tenant_id, "mrp")
    if not 1 <= horizon_days <= 366:
        raise ValidationError("Plan between 1 and 366 days ahead")
    today = datetime.now(UTC).date()
    until = today + timedelta(days=horizon_days)
    stmt = select(ProductionOrder).where(ProductionOrder.tenant_id == tenant_id, ProductionOrder.status.in_(OPEN))
    if branch_id is not None:
        stmt = stmt.where(ProductionOrder.branch_id == branch_id)
    orders = [o for o in (await db.execute(stmt)).unique().scalars().all() if o.scheduled_date is None or o.scheduled_date <= until]
    taken = await _taken_from_stock(db, [o.id for o in orders])

    demand: dict[uuid.UUID, dict] = {}

    def add(product_id: uuid.UUID, name: str, qty: Decimal, order: ProductionOrder | None, via: str | None = None) -> None:
        d = demand.setdefault(product_id, {"product_id": product_id, "name": name, "demand": ZERO, "orders": [], "need_by": None, "via": set()})
        d["demand"] += qty
        if order is not None and order.order_number not in d["orders"]:
            d["orders"].append(order.order_number)
        if order is not None and order.scheduled_date and (d["need_by"] is None or order.scheduled_date < d["need_by"]):
            d["need_by"] = order.scheduled_date
        if via:
            d["via"].add(via)

    for o in orders:
        for i in o.items:
            if i.product_id is None:
                continue
            still = _d(i.quantity_required) + _d(i.wastage_quantity) - taken.get(i.id, ZERO)
            if still > 0:
                add(i.product_id, i.product_name or "", still, o)

    products = {p.id: p for p in (await db.execute(select(Product).where(Product.tenant_id == tenant_id))).unique().scalars().all()} if demand else {}
    on_hand = await _on_hand(db, tenant_id, branch_id, set(products))
    # Sub-assemblies: what stock can't cover is made (a suggestion) and exploded into its own materials.
    make = []
    for pid in list(demand):
        recipe = await approved_for(db, tenant_id, pid)
        if recipe is None:
            continue
        short = demand[pid]["demand"] - on_hand.get(pid, ZERO)
        if short <= 0:
            continue
        make.append({"product_id": pid, "name": demand[pid]["name"], "quantity": short, "bom_id": recipe.id, "need_by": demand[pid]["need_by"],
                     "orders": demand[pid]["orders"]})
        for need in await explode(db, tenant_id, recipe, short, stop_at_stock=on_hand):
            add(need.product_id, need.name, need.quantity, None, via=demand[pid]["name"])
            for number in demand[pid]["orders"]:
                if number not in demand[need.product_id]["orders"]:
                    demand[need.product_id]["orders"].append(number)
            nb = demand[pid]["need_by"]
            if nb and (demand[need.product_id]["need_by"] is None or nb < demand[need.product_id]["need_by"]):
                demand[need.product_id]["need_by"] = nb
    made = {m["product_id"] for m in make}
    if set(demand) - set(products):
        products.update({p.id: p for p in (await db.execute(select(Product).where(Product.id.in_(set(demand) - set(products))))).unique().scalars().all()})
        on_hand.update(await _on_hand(db, tenant_id, branch_id, set(demand) - set(on_hand)))
    incoming = await _on_order(db, tenant_id, set(demand))
    leads = dict((await db.execute(select(Supplier.id, Supplier.lead_time_days).where(Supplier.tenant_id == tenant_id))).all())
    rows = []
    for pid, d in demand.items():
        if pid in made:
            continue  # made, not bought: its materials are listed instead
        p = products.get(pid)
        have, coming = on_hand.get(pid, ZERO), incoming.get(pid, {"quantity": ZERO, "first_date": None})
        projected = have + coming["quantity"] - d["demand"]
        minimum = _d(p.min_stock) if p else ZERO
        buy = max(minimum - projected, ZERO) if projected < minimum else ZERO
        lead = leads.get(p.supplier_id) if p and p.supplier_id else None
        arrives = today + timedelta(days=int(lead)) if lead else None
        shortage = max(-projected, ZERO)
        status = "ok" if shortage == 0 and buy == 0 else "short"
        if shortage > 0 and d["need_by"] and arrives and arrives > d["need_by"]:
            status = "late"
        rows.append({"product_id": pid, "name": d["name"] or (p.name if p else ""), "sku": p.sku if p else None, "demand": d["demand"],
                     "on_hand": have, "on_order": coming["quantity"], "on_order_date": coming["first_date"], "projected": projected,
                     "shortage": shortage, "suggested_quantity": buy.to_integral_value(rounding=ROUND_CEILING) if buy else ZERO,
                     "min_stock": minimum, "need_by": d["need_by"], "lead_time_days": lead, "expected_date": arrives if buy else None,
                     "status": status, "orders": d["orders"], "via": sorted(d["via"]), "supplier_id": p.supplier_id if p else None})
    rows.sort(key=lambda r: ({"late": 0, "short": 1, "ok": 2}[r["status"]], r["need_by"] or date.max, r["name"]))
    return {"horizon_days": horizon_days, "orders": len(orders), "materials": rows, "make": make,
            "shortages": sum(1 for r in rows if r["status"] != "ok")}


async def _on_hand(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, product_ids: set[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    if not product_ids:
        return {}
    if branch_id is not None:
        from app.modules.inventory.service.stock_ledger import reachable_balances
        from app.modules.manufacturing.service.stock_place import order_warehouse
        warehouse = await order_warehouse(db, tenant_id, branch_id)
        if warehouse is not None:
            return await reachable_balances(db, tenant_id, warehouse, product_ids)
    return {pid: _d(stock) for pid, stock in (await db.execute(select(Product.id, Product.stock).where(Product.id.in_(product_ids)))).all()}


async def _on_order(db: AsyncSession, tenant_id: uuid.UUID, product_ids: set[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """Ordered from suppliers and not yet received (in base units), with the earliest expected date."""
    if not product_ids:
        return {}
    from app.modules.procurement.models.purchase_item import PurchaseItem
    from app.modules.procurement.models.purchase_order import PurchaseOrder
    rows = (await db.execute(select(PurchaseItem.product_id, PurchaseItem.quantity, PurchaseItem.received_quantity, PurchaseItem.stock_factor,
                                    PurchaseOrder.expected_date)
                             .join(PurchaseOrder, PurchaseOrder.id == PurchaseItem.purchase_order_id)
                             .where(PurchaseOrder.tenant_id == tenant_id, PurchaseOrder.status.not_in(("Received", "Cancelled")),
                                    PurchaseItem.product_id.in_(product_ids)))).all()
    out: dict[uuid.UUID, dict] = {}
    for pid, qty, received, factor, expected in rows:
        left = (_d(qty) - _d(received)) * (_d(factor) or Decimal(1))
        if left <= 0:
            continue
        entry = out.setdefault(pid, {"quantity": ZERO, "first_date": None})
        entry["quantity"] += left
        if expected and (entry["first_date"] is None or expected < entry["first_date"]):
            entry["first_date"] = expected
    return out


async def raise_requisitions(db: AsyncSession, tenant_id: uuid.UUID, lines: list[dict], actor, branch_id: uuid.UUID | None = None) -> list[dict]:
    """Pending purchase requisitions for the chosen shortages (quantities can be changed before raising). Never approved here."""
    from app.modules.audit.service import record_audit
    from app.modules.manufacturing.service.settings import require
    from app.modules.procurement.models.requisition import PurchaseRequisition
    from app.modules.procurement.repository import RequisitionRepository
    await require(db, tenant_id, "mrp")
    if not lines:
        raise ValidationError("Choose at least one material to request")
    plan = {r["product_id"]: r for r in (await requirements(db, tenant_id, branch_id, 366))["materials"]}
    repo = RequisitionRepository(db)
    created = []
    for line in lines:
        pid = uuid.UUID(str(line["product_id"]))
        qty = _d(line.get("quantity"))
        if qty <= 0:
            raise ValidationError("Request a positive quantity")
        product = await db.get(Product, pid)
        if product is None or product.tenant_id != tenant_id:
            raise ValidationError("A material is not in this business")
        row = plan.get(pid)
        why = f"MRP: {_n(row['shortage'])} short for {', '.join(row['orders'][:5])}" if row and row["orders"] else "MRP: below minimum stock"
        req = PurchaseRequisition(tenant_id=tenant_id, reference=await repo.next_reference(tenant_id), item_name=product.name, quantity=qty,
                                  notes=f"{why}{(' (need by ' + row['need_by'].isoformat() + ')') if row and row['need_by'] else ''}",
                                  requested_by=actor.id, status="Pending")
        db.add(req)
        await db.flush()
        await record_audit(db, tenant_id=tenant_id, actor_user_id=actor.id, actor_name=None, action="requisition.create", entity_type="purchase_requisition",
                           entity_id=str(req.id), summary=f"Requisition {req.reference} raised from material planning: {product.name} × {_n(qty)}")
        created.append({"id": req.id, "reference": req.reference, "item_name": product.name, "quantity": qty})
    await db.commit()
    return created
