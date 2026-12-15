"""Recording production for businesses that switched on any of the newer workflows (Manufacturing › Settings):

* actual consumption  — each run records what every material really used, wasted and damaged; otherwise the plan is used
                        (in proportion to the run's output, and the rest of the plan on the final run).
* partial production  — output in several runs, each its own batch and journals; the order stays in progress until finished, and
                        what is not produced is cancelled with a reason.
* conversion costing  — labour, machine and overhead entries (and auto-applied rates) absorbed into each run's cost.
* material issuance   — materials issued to the order before production (work in progress) and returned unused; runs consume from
                        what was issued instead of from stock.
* production stages   — by-products and co-products of the recipe received with each run.

Without any of them, `production_order.complete_production_order` keeps the original single completion exactly as it was.

Accounting, per run (each with its own idempotent reference `wo-…:<order>:<run>`):
    materials from stock      Dr 1220 WIP              / Cr 1210|1200 inventory     (backflush; issuance posts this at issue time)
    conversion costs          Dr 1220 WIP              / Cr 5860 / 5861 / 5862 applied
    by- and co-products       Dr 1200|1210 inventory   / Cr 1220 WIP
    output                    Dr 1230 FG on hold (batch-tracked) or 1200 + Dr 5850 loss for rejects / Cr 1220 WIP
Everything for a run happens in one transaction: stock movements, lots, journals and the run's records commit together or not at all.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.stock_context import set_reason
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.execution import (
    CostEntry,
    CostRate,
    MaterialMove,
    ProductionOutput,
)
from app.modules.manufacturing.models.production_item import ProductionItem
from app.modules.manufacturing.models.production_order import ProductionOrder
from app.modules.manufacturing.models.quality import MaterialReservation
from app.modules.manufacturing.schemas.production_order import (
    MaterialIssue,
    MaterialReturn,
    OutputRun,
    ProductionCompletion,
)

ZERO = Decimal(0)
Q4 = Decimal("0.0001")
NEW_FLOW_SWITCHES = ("actual_consumption", "partial_production", "conversion_costing", "material_issuance", "routing")


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _q(value: Decimal) -> Decimal:
    return value.quantize(Q4, rounding=ROUND_HALF_UP)


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _n(value) -> str:
    return f"{float(value or 0):g}"


def _num(value) -> int | float:
    d = _d(value)
    return int(d) if d == d.to_integral_value() else float(d)


async def uses_new_flow(db: AsyncSession, tenant_id: uuid.UUID, order: ProductionOrder | None = None) -> bool:
    """Whether a completion goes through this engine: the business switched on a newer workflow, or the order already has runs (it was
    started under one and must be finished the same way even if the switch was turned off since) or is a rework order."""
    if order is not None and (int(order.completion_count or 0) > 0 or order.kind == "rework"):
        return True
    from app.modules.manufacturing.service.settings import get_settings
    flags = await get_settings(db, tenant_id)
    return any(flags.get(k) for k in NEW_FLOW_SWITCHES)


async def _lock_order(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> ProductionOrder:
    await db.execute(select(ProductionOrder.id).where(ProductionOrder.id == order_id, ProductionOrder.tenant_id == tenant_id).with_for_update())
    order = (await db.execute(select(ProductionOrder).where(ProductionOrder.id == order_id, ProductionOrder.tenant_id == tenant_id)
                              .execution_options(populate_existing=True))).unique().scalar_one_or_none()
    if order is None:
        raise NotFoundError("Production order not found")
    return order


def _remaining(order: ProductionOrder) -> int:
    return max(int(order.quantity) - int(order.produced_good_qty or 0) - int(order.produced_rejected_qty or 0) - int(order.cancelled_qty or 0), 0)


async def _moves(db: AsyncSession, order_id: uuid.UUID) -> list[MaterialMove]:
    return list((await db.execute(select(MaterialMove).where(MaterialMove.production_order_id == order_id))).scalars().all())


def _wip_left(item: ProductionItem, moves: list[MaterialMove]) -> tuple[Decimal, Decimal]:
    """(quantity, cost) of this line issued to the order and not yet consumed or returned."""
    qty = cost = ZERO
    for m in moves:
        if m.item_id != item.id:
            continue
        if m.kind == "issue":
            qty, cost = qty + _d(m.quantity), cost + _d(m.cost)
        elif m.kind == "return" or m.from_wip:
            qty, cost = qty - _d(m.quantity), cost - _d(m.cost)
    return qty, cost


async def _lock_products(db: AsyncSession, tenant_id: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, Product]:
    if not ids:
        return {}
    rows = (await db.execute(select(Product).where(Product.id.in_(ids), Product.tenant_id == tenant_id).order_by(Product.id)
                             .with_for_update(of=Product).execution_options(populate_existing=True))).unique().scalars().all()
    found = {p.id: p for p in rows}
    if set(ids) - set(found):
        raise ValidationError("A material or product is no longer available in this company")
    if any(p.has_variants or p.tracks_serials for p in found.values()):
        raise ValidationError("Variant or serialized materials are not supported by this production flow")
    return found


async def _take_from_stock(db: AsyncSession, tenant_id: uuid.UUID, order: ProductionOrder, product: Product, quantity: Decimal, warehouse_id,
                           user_id) -> Decimal:
    """Materials out of stock (and their lots, oldest expiry first) into production; returns their cost."""
    from app.modules.manufacturing.service.production_order import _issue_lots
    cost = _money(await _issue_lots(db, tenant_id, order, product, quantity, user_id))
    set_reason("production", reference_type="production_order", reference_id=order.id, reference_number=order.order_number,
               note="Materials issued", warehouse_id=warehouse_id)
    product.stock = _d(product.stock) - quantity
    await db.flush()
    return cost


async def _check_place(db: AsyncSession, tenant_id: uuid.UUID, order: ProductionOrder, wanted: dict[uuid.UUID, Decimal], products: dict) -> uuid.UUID | None:
    from app.modules.manufacturing.service.stock_place import warehouse_for, warehouse_shortages
    for pid, qty in wanted.items():
        if _d(products[pid].stock) < qty:
            raise ValidationError(f"Not enough '{products[pid].name}': {_n(products[pid].stock)} in stock, {_n(qty)} needed")
    warehouse_id = await warehouse_for(db, tenant_id, order)
    short = await warehouse_shortages(db, tenant_id, warehouse_id, wanted, {p.id: p.name for p in products.values()})
    if short:
        raise ValidationError("Not enough materials in this branch: " + "; ".join(short) + ". Move them here with a stock transfer first.")
    return warehouse_id


# ── Material issuance and returns (work in progress) ─────────────────────────

async def issue_materials(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, data: MaterialIssue, actor) -> ProductionOrder:
    """Issue materials to an approved or running work order: out of the order's branch warehouse into work in progress."""
    from app.modules.accounting.service.transaction import inventory_account, post_journal
    from app.modules.manufacturing.service.reservations import draw_down
    from app.modules.manufacturing.service.settings import require
    await require(db, tenant_id, "material_issuance")
    order = await _lock_order(db, tenant_id, order_id)
    if order.paused_at is not None:
        raise ConflictError(f"{order.order_number} is paused; resume it first")
    if order.status not in ("approved", "in_progress"):
        raise ConflictError(f"Materials are issued to an approved or running work order (this one is {order.status.replace('_', ' ')})")
    lines = {i.id: i for i in order.items}
    wanted: dict[uuid.UUID, Decimal] = {}
    for line in data.lines:
        item = lines.get(line.item_id)
        if item is None or item.product_id is None:
            raise ValidationError("A line doesn't belong to this work order")
        planned = _d(item.quantity_required) + _d(item.wastage_quantity)
        net_issued = _d(item.issued_qty) - _d(item.returned_quantity)
        if net_issued + _d(line.quantity) > planned and not (data.note or "").strip():
            raise ValidationError(f"'{item.product_name}': issuing {_n(net_issued + _d(line.quantity))} is more than the {_n(planned)} planned. "
                                  "Say why in the note to issue extra.")
        wanted[item.product_id] = wanted.get(item.product_id, ZERO) + _d(line.quantity)
    products = await _lock_products(db, tenant_id, set(wanted))
    warehouse_id = await _check_place(db, tenant_id, order, wanted, products)
    user_id = getattr(actor, "id", None)
    credits, total = [], ZERO
    for line in data.lines:
        item, qty = lines[line.item_id], _d(line.quantity)
        product = products[item.product_id]
        cost = await _take_from_stock(db, tenant_id, order, product, qty, warehouse_id, user_id)
        move = MaterialMove(tenant_id=tenant_id, production_order_id=order.id, item_id=item.id, product_id=product.id, warehouse_id=warehouse_id,
                            kind="issue", quantity=qty, unit_cost=_q(cost / qty), cost=cost, reason=(data.note or "").strip() or None, created_by=user_id)
        db.add(move)
        item.issued_qty = _d(item.issued_qty) + qty
        item.issued_cost = _money(_d(item.issued_cost) + cost)
        await draw_down(db, order.id, product.id, qty)
        code, label = inventory_account(product.item_type)
        credits.append((code, label, "credit", cost, f"{product.name} issued ({_n(qty)})"))
        total += cost
    await db.flush()
    if total > 0:
        await post_journal(db, tenant_id, user_id, type="production", description=f"Materials issued to {order.order_number}", branch_id=order.branch_id,
                           client_reference=f"wo-iss:{move.id}",
                           lines=[("1220", "Work in Progress", "debit", total, f"Materials issued to {order.order_number}"), *credits])
    if order.status == "approved":
        order.status, order.started_at = "in_progress", order.started_at or datetime.now(UTC)
    await _audit(db, order, user_id, "issue", "materials issued: " + ", ".join(f"{lines[l.item_id].product_name} {_n(l.quantity)}" for l in data.lines))
    await db.commit()
    return order


async def return_materials(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, data: MaterialReturn, actor) -> ProductionOrder:
    """Return issued material that wasn't used: good material goes back into the branch's stock at its issue cost; damaged material is
    written off as a production loss."""
    from app.modules.accounting.service.transaction import inventory_account, post_journal
    from app.modules.manufacturing.service.settings import require
    from app.modules.manufacturing.service.stock_place import warehouse_for
    await require(db, tenant_id, "material_issuance")
    order = await _lock_order(db, tenant_id, order_id)
    if order.status not in ("approved", "in_progress", "completed", "cancelled"):
        raise ConflictError(f"Nothing can be returned from a {order.status.replace('_', ' ')} work order")
    lines = {i.id: i for i in order.items}
    moves = await _moves(db, order.id)
    asked: dict[uuid.UUID, Decimal] = {}
    for line in data.lines:
        item = lines.get(line.item_id)
        if item is None or item.product_id is None:
            raise ValidationError("A line doesn't belong to this work order")
        asked[item.id] = asked.get(item.id, ZERO) + _d(line.quantity)
        left, _ = _wip_left(item, moves)
        if asked[item.id] > left:
            raise ValidationError(f"'{item.product_name}': only {_n(left)} issued and not yet used can be returned")
    products = await _lock_products(db, tenant_id, {lines[l.item_id].product_id for l in data.lines})
    warehouse_id = await warehouse_for(db, tenant_id, order)
    user_id = getattr(actor, "id", None)
    journal: list[tuple] = []
    for line in data.lines:
        item, qty = lines[line.item_id], _d(line.quantity)
        left_qty, left_cost = _wip_left(item, await _moves(db, order.id))
        unit = left_cost / left_qty if left_qty else ZERO
        cost = _money(unit * qty)
        product = products[item.product_id]
        if line.condition == "good":
            stock = _d(product.stock)
            if stock + qty > 0:
                product.cost = _money((stock * _d(product.cost) + cost) / (stock + qty))
            set_reason("production", reference_type="production_order", reference_id=order.id, reference_number=order.order_number,
                       note="Unused materials returned", warehouse_id=warehouse_id)
            product.stock = stock + qty
            code, label = inventory_account(product.item_type)
            journal.append((code, label, "debit", cost, f"{product.name} returned unused ({_n(qty)})"))
        else:
            item.damaged_qty = _d(item.damaged_qty) + qty
            journal.append(("5850", "Production Loss / Scrap", "debit", cost, f"{product.name} damaged in production ({_n(qty)})"))
        if line.condition == "good":
            item.returned_quantity = _d(item.returned_quantity) + qty
        db.add(MaterialMove(tenant_id=tenant_id, production_order_id=order.id, item_id=item.id, product_id=product.id,
                            warehouse_id=warehouse_id if line.condition == "good" else None, kind="return" if line.condition == "good" else "damage",
                            quantity=qty, unit_cost=_q(unit), cost=cost, reason=line.reason, created_by=user_id,
                            from_wip=line.condition != "good"))  # damaged: used up out of work in progress, as a loss
        await db.flush()
    total = sum((row[3] for row in journal), ZERO)
    if total > 0:
        ref = (await db.execute(select(func.count()).select_from(MaterialMove).where(MaterialMove.production_order_id == order.id))).scalar_one()
        await post_journal(db, tenant_id, user_id, type="production", description=f"Materials returned from {order.order_number}",
                           branch_id=order.branch_id, client_reference=f"wo-ret:{order.id}:{ref}",
                           lines=[*journal, ("1220", "Work in Progress", "credit", total, f"Returned from {order.order_number}")])
    await _audit(db, order, user_id, "return", "materials returned: " + ", ".join(
        f"{lines[l.item_id].product_name} {_n(l.quantity)} ({l.condition})" for l in data.lines))
    await db.commit()
    return order


# ── Conversion costs ─────────────────────────────────────────────────────────

async def _conversion(db: AsyncSession, tenant_id: uuid.UUID, order: ProductionOrder, run: ProductionCompletion, units: int,
                      material_cost: Decimal, costing_on: bool, first_run: bool) -> list[dict]:
    """The run's labour, machine and overhead entries: those entered with the run plus the rates set to apply automatically."""
    entered = [("labour", c) for c in run.labour] + [("machine", c) for c in run.machine] + [("overhead", c) for c in run.overhead]
    if not costing_on:
        if entered:
            raise ForbiddenError("Labour, machine and overhead costs are not switched on for this business. An owner can switch them on "
                                 "in Manufacturing › Settings.")
        return []
    rates = {r.id: r for r in (await db.execute(select(CostRate).where(CostRate.tenant_id == tenant_id, CostRate.is_active.is_(True)))).scalars().all()}

    def amount_of(rate: CostRate, quantity: Decimal | None) -> tuple[Decimal, Decimal]:
        if rate.basis == "per_hour":
            if quantity is None:
                raise ValidationError(f"Enter the hours for '{rate.name}'")
            return quantity, _money(quantity * _d(rate.rate))
        if rate.basis == "per_unit":
            q = Decimal(units) if quantity is None else quantity
            return q, _money(q * _d(rate.rate))
        if rate.basis == "per_order":
            return Decimal(1), _money(_d(rate.rate))
        return material_cost, _money(material_cost * _d(rate.rate) / 100)

    entries: list[dict] = []
    used: set[uuid.UUID] = set()
    for kind, c in entered:
        if c.rate_id is not None:
            rate = rates.get(c.rate_id)
            if rate is None:
                raise ValidationError("A cost rate is not active in this business")
            if rate.kind != kind:
                raise ValidationError(f"'{rate.name}' is a {rate.kind} rate, not {kind}")
            qty, amount = amount_of(rate, c.quantity)
            entries.append({"kind": kind, "rate_id": rate.id, "description": c.description or rate.name, "basis": rate.basis, "quantity": qty,
                            "rate": _d(rate.rate), "amount": amount})
            used.add(rate.id)
        else:
            if c.amount is None or not (c.description or "").strip():
                raise ValidationError(f"A {kind} cost needs a rate, or a description and an amount")
            entries.append({"kind": kind, "rate_id": None, "description": c.description.strip(), "basis": "amount", "quantity": Decimal(1),
                            "rate": _d(c.amount), "amount": _money(_d(c.amount))})
    for rate in rates.values():
        if not rate.auto_apply or rate.id in used:
            continue
        if rate.branch_id is not None and rate.branch_id != order.branch_id:
            continue
        if rate.work_centre_id is not None and rate.work_centre_id != order.work_centre_id:
            continue
        if rate.basis == "per_hour":
            continue  # hours are entered, never guessed
        if rate.basis == "per_order" and not first_run:
            continue
        qty, amount = amount_of(rate, None)
        entries.append({"kind": rate.kind, "rate_id": rate.id, "description": rate.name, "basis": rate.basis, "quantity": qty,
                        "rate": _d(rate.rate), "amount": amount})
    return [e for e in entries if e["amount"] > 0]


# ── Output runs ──────────────────────────────────────────────────────────────

async def record_run(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, run: OutputRun | ProductionCompletion, actor,
                     *, finish: bool | None = None) -> ProductionOutput:
    from app.modules.accounting.service.transaction import inventory_account, post_journal
    from app.modules.manufacturing.service.batches import create_production_batch, tracked_profile
    from app.modules.manufacturing.service.costing_rates import APPLIED_ACCOUNTS
    from app.modules.manufacturing.service.settings import get_settings
    flags = await get_settings(db, tenant_id)
    user_id = getattr(actor, "id", None)
    order = await _lock_order(db, tenant_id, order_id)
    if order.paused_at is not None:
        raise ConflictError(f"{order.order_number} is paused ({order.pause_reason}); resume it first")
    if order.status not in ("approved", "in_progress"):
        if order.status in ("completed", "reconciled", "closed"):
            raise ConflictError("Production order is already completed")
        raise ConflictError(f"Can't record output for a {order.status.replace('_', ' ')} work order")
    finishing = bool(getattr(run, "finish", True) if finish is None else finish)
    if not flags.get("partial_production") and int(order.completion_count or 0) == 0:
        finishing = True  # one completion, as always
    good, rejected = int(run.good_qty), int(run.rejected_qty)
    if good + rejected <= 0:
        raise ValidationError("Record the units produced: good and rejected")
    if order.product_id is None or (not order.items and order.kind != "rework") or any(i.product_id is None for i in order.items):
        raise ValidationError("Link a finished product and all raw materials to inventory before recording production")
    if run.materials and not flags.get("actual_consumption"):
        raise ForbiddenError("Recording actual consumption is not switched on for this business. An owner can switch it on in Manufacturing › Settings.")
    if finishing and (flags.get("partial_production") or int(order.completion_count or 0) > 0):
        short_of_plan = _remaining(order) - (good + rejected)
        if short_of_plan > 0 and not (getattr(run, "cancel_reason", None) or "").strip():
            raise ValidationError(f"{short_of_plan} unit(s) of the plan were not produced: say why to cancel them, or record another run")
    issuance = bool(flags.get("material_issuance")) or any(_d(i.issued_qty) > 0 for i in order.items)
    lines = {i.id: i for i in order.items}
    if {d.item_id for d in run.damaged} - set(lines) or {m.item_id for m in run.materials} - set(lines):
        raise ValidationError("A material line doesn't belong to this work order")

    # What each line uses in this run: what was recorded, else its share of the plan (all of the plan still unused on the final run).
    planned_units = Decimal(int(order.quantity)) or Decimal(1)
    this_units = Decimal(good + rejected)
    moves = await _moves(db, order.id)
    actual = {m.item_id: m for m in run.materials}
    damaged_extra = {d.item_id: _d(d.quantity) for d in run.damaged}
    # The rest of the plan is used up only when this run completes it (or there's a single completion, as always); a final run that
    # cancels what's left uses only its own share, so materials for units never made stay in stock.
    takes_rest = finishing and (not flags.get("partial_production") or _remaining(order) <= good + rejected)
    use: dict[uuid.UUID, tuple[Decimal, Decimal, Decimal]] = {}  # item → (used, wastage, damaged)
    for item in order.items:
        if item.id in actual:
            m = actual[item.id]
            use[item.id] = (_d(m.used), _d(m.wastage), _d(m.damaged) + damaged_extra.get(item.id, ZERO))
            continue
        consumed_so_far = sum((_d(m.quantity) for m in moves if m.item_id == item.id and m.kind in ("consume", "wastage")), ZERO)
        wasted_so_far = sum((_d(m.quantity) for m in moves if m.item_id == item.id and m.kind == "wastage"), ZERO)
        plan_left = max(_d(item.quantity_required) + _d(item.wastage_quantity) - consumed_so_far, ZERO)
        wastage_left = max(_d(item.wastage_quantity) - wasted_so_far, ZERO)
        if takes_rest:
            share, wastage_share = plan_left, min(plan_left, wastage_left)
        else:
            share = min(plan_left, _q((_d(item.quantity_required) + _d(item.wastage_quantity)) * this_units / planned_units))
            wastage_share = min(share, wastage_left, _q(_d(item.wastage_quantity) * this_units / planned_units))
        use[item.id] = (share - wastage_share, wastage_share, damaged_extra.get(item.id, ZERO))

    total_by_item = {iid: sum(v, ZERO) for iid, v in use.items()}
    if issuance:  # checked before anything moves: a run can't use more than was issued, and the last run must use or return the rest
        over, unused = [], []
        for item in order.items:
            left_qty, _ = _wip_left(item, moves)
            if total_by_item[item.id] > left_qty:
                over.append(f"{item.product_name}: uses {_n(total_by_item[item.id])}, {_n(left_qty)} issued and unused")
            elif finishing and left_qty - total_by_item[item.id] > 0:
                unused.append(f"{item.product_name}: {_n(left_qty - total_by_item[item.id])}")
        if over:
            raise ValidationError("This run uses more than was issued. Issue more first: " + "; ".join(over))
        if unused:
            raise ValidationError("Materials issued to this order were not all used. Record them in the run or return them first: " + "; ".join(unused))
    products = await _lock_products(db, tenant_id, {i.product_id for i in order.items} | {order.product_id})
    from app.modules.manufacturing.service.stock_place import warehouse_for
    warehouse_id = await warehouse_for(db, tenant_id, order)
    run_number = int(order.completion_count or 0) + 1
    output = ProductionOutput(tenant_id=tenant_id, production_order_id=order.id, run_number=run_number, good_qty=good, rejected_qty=rejected,
                              warehouse_id=warehouse_id, downtime_minutes=run.downtime_minutes, notes=getattr(run, "notes", None),
                              is_final=finishing, recorded_by=user_id)
    db.add(output)
    await db.flush()

    # 1) Materials: from what was issued (work in progress) or out of stock now.
    material_cost = ZERO
    from_stock: dict[uuid.UUID, Decimal] = {}
    for item in order.items:
        qty = total_by_item[item.id]
        if qty <= 0:
            continue
        if issuance:
            left_qty, _ = _wip_left(item, moves)
            if qty > left_qty:
                raise ValidationError(f"'{item.product_name}': this run uses {_n(qty)} but only {_n(left_qty)} was issued and not yet used. "
                                      "Issue more first.")
        else:
            from_stock[item.product_id] = from_stock.get(item.product_id, ZERO) + qty
    if from_stock:
        await _check_place(db, tenant_id, order, from_stock, products)
    stock_credits: list[tuple] = []
    for item in order.items:
        used, wastage, damaged = use[item.id]
        qty = used + wastage + damaged
        if qty <= 0:
            continue
        product = products[item.product_id]
        if issuance:
            left_qty, left_cost = _wip_left(item, moves)
            cost = _money(left_cost / left_qty * qty) if left_qty else ZERO
        else:
            cost = await _take_from_stock(db, tenant_id, order, product, qty, warehouse_id, user_id)
            code, label = inventory_account(product.item_type)
            stock_credits.append((code, label, "credit", cost, f"{product.name} used ({_n(qty)})"))
            item.issued_cost = _money(_d(item.issued_cost) + cost)
        unit = cost / qty
        for kind, q in (("consume", used), ("wastage", wastage), ("damage", damaged)):
            if q > 0:
                move = MaterialMove(tenant_id=tenant_id, production_order_id=order.id, item_id=item.id, output_id=output.id, product_id=product.id,
                                    warehouse_id=None if issuance else warehouse_id, kind=kind, quantity=q, unit_cost=_q(unit),
                                    cost=_money(unit * q), from_wip=issuance, created_by=user_id,
                                    planned_quantity=_q((_d(item.quantity_required) + _d(item.wastage_quantity)) * this_units / planned_units)
                                    if kind == "consume" else None)
                db.add(move)
                moves.append(move)
        item.actual_quantity = _d(item.actual_quantity) + used + wastage
        item.damaged_qty = _d(item.damaged_qty) + damaged
        material_cost += cost
    await db.flush()
    if stock_credits:
        await post_journal(db, tenant_id, user_id, type="production", description=f"Materials used by {order.order_number} (run {run_number})",
                           branch_id=order.branch_id, client_reference=f"wo-issue:{order.id}:{run_number}",
                           lines=[("1220", "Work in Progress", "debit", sum((c[3] for c in stock_credits), ZERO), f"Materials for {order.order_number}"),
                                  *stock_credits])

    # 2) Conversion costs.
    entries = await _conversion(db, tenant_id, order, run, good + rejected, material_cost, bool(flags.get("conversion_costing")), run_number == 1)
    conversion = {"labour": ZERO, "machine": ZERO, "overhead": ZERO}
    for e in entries:
        conversion[e["kind"]] += e["amount"]
        db.add(CostEntry(tenant_id=tenant_id, production_order_id=order.id, output_id=output.id, created_by=user_id, **e))
    conversion_total = sum(conversion.values(), ZERO)
    if conversion_total > 0:
        from app.modules.manufacturing.service.costing_rates import ensure_accounts
        await ensure_accounts(db, tenant_id)
        await post_journal(db, tenant_id, user_id, type="production", description=f"Conversion costs of {order.order_number} (run {run_number})",
                           branch_id=order.branch_id, client_reference=f"wo-conv:{order.id}:{run_number}",
                           lines=[("1220", "Work in Progress", "debit", conversion_total, f"Labour, machine and overhead for {order.order_number}"),
                                  *[(APPLIED_ACCOUNTS[k][0], APPLIED_ACCOUNTS[k][1], "credit", v, f"{k.title()} applied to {order.order_number}")
                                    for k, v in conversion.items() if v > 0]])
    run_cost = material_cost + conversion_total

    # 3) By-products (at their own cost, reducing the main product's cost) and co-products (their share of the run's cost).
    secondary_debits, secondary_value = [], ZERO
    if order.bom_id is not None and flags.get("routing"):
        from app.modules.manufacturing.models.bom import BillOfMaterial
        from app.modules.manufacturing.models.execution import BomOutput
        bom = await db.get(BillOfMaterial, order.bom_id)
        outs = (await db.execute(select(BomOutput).where(BomOutput.bom_id == order.bom_id))).unique().scalars().all()
        extra = await _lock_products(db, tenant_id, {o.product_id for o in outs if o.product_id}) if outs else {}
        for o in outs:
            if o.product_id is None:
                continue
            product = extra[o.product_id]
            qty = _q(_d(o.quantity) / (_d(bom.output_quantity) or Decimal(1)) * good)
            if qty <= 0:
                continue
            value = _money(_d(product.cost) * qty) if o.kind == "by_product" else _money(run_cost * _d(o.cost_share_percent) / 100)
            value = min(value, run_cost - secondary_value)
            stock = _d(product.stock)
            if stock + qty > 0 and value > 0:
                product.cost = _money((stock * _d(product.cost) + value) / (stock + qty))
            set_reason("production", reference_type="production_order", reference_id=order.id, reference_number=order.order_number,
                       note=f"{'By' if o.kind == 'by_product' else 'Co'}-product", warehouse_id=warehouse_id)
            product.stock = stock + qty
            await db.flush()
            code, label = inventory_account(product.item_type)
            secondary_debits.append((code, label, "debit", value, f"{_n(qty)} {product.name} ({o.kind.replace('_', '-')})"))
            secondary_value += value
        if secondary_value > 0:
            await post_journal(db, tenant_id, user_id, type="production", description=f"By- and co-products of {order.order_number} (run {run_number})",
                               branch_id=order.branch_id, client_reference=f"wo-byp:{order.id}:{run_number}",
                               lines=[*secondary_debits, ("1220", "Work in Progress", "credit", secondary_value, f"Secondary output of {order.order_number}")])

    # 4) The main output: good units into a batch on hold (batch-tracked) or stock; rejected units are a production loss.
    main_cost = run_cost - secondary_value
    finished = products[order.product_id]
    unit_cost = _q(main_cost / Decimal(good + rejected))
    good_value = _money(unit_cost * good)
    loss_value = main_cost - good_value
    batch = None
    if order.kind == "rework":
        # Reworking costs are kept apart from what the batch originally cost: expensed as Rework Cost; the batch itself goes back to
        # inspection (good units) or is written off (units that could not be saved) by the rework module.
        from app.modules.manufacturing.service.costing_rates import REWORK_ACCOUNT, ensure_accounts
        from app.modules.manufacturing.service.rework import after_rework_run
        await ensure_accounts(db, tenant_id)
        await after_rework_run(db, tenant_id, order, good, rejected, user_id, run_number)
        output_account, good_value, loss_value = REWORK_ACCOUNT, main_cost, ZERO
    else:
        profile = await tracked_profile(db, tenant_id, finished.id)
        if good > 0 and profile is not None:
            batch = await create_production_batch(db, tenant_id=tenant_id, product=finished, order=order, quantity=good, unit_cost=unit_cost,
                                                  user_id=user_id, expiry_days=profile.expiry_policy_days)
            output_account = ("1230", "Finished Goods on Hold (QC)")
        else:
            if good > 0:
                set_reason("production", reference_type="production_order", reference_id=order.id, reference_number=order.order_number,
                           note="Finished goods", warehouse_id=warehouse_id)
                stock = _d(finished.stock)
                if stock + good > 0 and good_value > 0:
                    finished.cost = _money((stock * _d(finished.cost) + good_value) / (stock + good))
                finished.stock = stock + good
            output_account = inventory_account(finished.item_type)
    if main_cost > 0:
        await post_journal(db, tenant_id, user_id, type="production", description=f"Output of {order.order_number} (run {run_number})",
                           branch_id=order.branch_id, client_reference=f"wo-output:{order.id}:{run_number}",
                           lines=[(output_account[0], output_account[1], "debit", good_value,
                                   f"Reworking {good + rejected} units of {finished.name}" if order.kind == "rework" else f"{good} good units of {finished.name}"),
                                  ("5850", "Production Loss / Scrap", "debit", loss_value, f"{rejected} rejected units"),
                                  ("1220", "Work in Progress", "credit", main_cost, f"Work in progress of {order.order_number}")])

    # 5) The run's record and the order's running totals (the legacy fields too, so reports and reconciliation keep working).
    output.batch_id = batch.id if batch else None
    output.material_cost, output.labour_cost = _money(material_cost), _money(conversion["labour"])
    output.machine_cost, output.overhead_cost = _money(conversion["machine"]), _money(conversion["overhead"])
    output.byproduct_credit, output.total_cost, output.unit_cost = _money(secondary_value), _money(run_cost), unit_cost
    order.produced_good_qty = int(order.produced_good_qty or 0) + good
    order.produced_rejected_qty = int(order.produced_rejected_qty or 0) + rejected
    order.good_qty, order.rejected_qty = order.produced_good_qty, order.produced_rejected_qty
    order.completion_count = run_number
    order.material_cost = _money(_d(order.material_cost) + material_cost)
    order.labour_cost = _money(_d(order.labour_cost) + conversion["labour"])
    order.machine_cost = _money(_d(order.machine_cost) + conversion["machine"])
    order.overhead_cost = _money(_d(order.overhead_cost) + conversion["overhead"])
    order.byproduct_credit = _money(_d(order.byproduct_credit) + secondary_value)
    order.total_cost = _money(_d(order.total_cost) + run_cost)
    if run.downtime_minutes is not None:
        order.downtime_minutes = int(order.downtime_minutes or 0) + int(run.downtime_minutes)
    if run.actual_water_litres is not None:
        order.actual_water_litres = _d(order.actual_water_litres) + _d(run.actual_water_litres)
    if run.variance_reason:
        order.variance_reason = "\n".join(filter(None, [order.variance_reason, run.variance_reason]))
    if not order.started_at:
        order.started_at = datetime.now(UTC)
    if finishing:
        remaining = _remaining(order)
        if remaining > 0:
            reason = (getattr(run, "cancel_reason", None) or "").strip()
            if int(order.completion_count) > 1 or flags.get("partial_production"):
                if not reason:
                    raise ValidationError(f"{remaining} unit(s) of the plan were not produced: say why to cancel them, or record another run")
                order.cancelled_qty = int(order.cancelled_qty or 0) + remaining
                order.variance_reason = "\n".join(filter(None, [order.variance_reason, f"Not produced ({remaining}): {reason}"]))
        await _finish(db, order, user_id, moves)
    else:
        order.status = "in_progress"
    await db.flush()
    order.reconciliation = await _reconciliation(db, order, batch)
    await _audit(db, order, user_id, "complete" if finishing else "record-output",
                 f"run {run_number}: {good} good, {rejected} rejected" + (f", batch {batch.batch_number}" if batch else "") + (" (final)" if finishing else ""))
    await db.commit()
    return output


async def _finish(db: AsyncSession, order: ProductionOrder, user_id, moves: list[MaterialMove]) -> None:
    unused = []
    for item in order.items:
        left, _ = _wip_left(item, moves)
        if left > 0:
            unused.append(f"{item.product_name}: {_n(left)}")
    if unused:
        raise ValidationError("Materials issued to this order were not all used. Record them in the run or return them first: " + "; ".join(unused))
    order.status, order.completed_at, order.completed_by = "completed", datetime.now(UTC), user_id
    for r in (await db.execute(select(MaterialReservation).where(MaterialReservation.production_order_id == order.id,
                                                                  MaterialReservation.status == "active"))).scalars().all():
        r.status, r.released_at = "consumed", datetime.now(UTC)


async def finish_order(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, cancel_reason: str | None, actor) -> ProductionOrder:
    """Complete a work order after its runs, cancelling what was not produced (with a reason)."""
    from app.modules.manufacturing.service.settings import require
    await require(db, tenant_id, "partial_production")
    user_id = getattr(actor, "id", None)
    order = await _lock_order(db, tenant_id, order_id)
    if order.status != "in_progress" or int(order.completion_count or 0) == 0:
        raise ConflictError("Record at least one output run before finishing the work order")
    remaining = _remaining(order)
    if remaining > 0:
        if not (cancel_reason or "").strip():
            raise ValidationError(f"{remaining} unit(s) of the plan were not produced: say why to cancel them")
        order.cancelled_qty = int(order.cancelled_qty or 0) + remaining
        order.variance_reason = "\n".join(filter(None, [order.variance_reason, f"Not produced ({remaining}): {cancel_reason.strip()}"]))
    await _finish(db, order, user_id, await _moves(db, order.id))
    order.reconciliation = await _reconciliation(db, order, None)
    await _audit(db, order, user_id, "complete", f"finished after {order.completion_count} run(s)" + (f"; {remaining} not produced" if remaining else ""))
    await db.commit()
    return order


async def _reconciliation(db: AsyncSession, order: ProductionOrder, last_batch) -> dict:
    """Plan against actual, in the shape the single completion always wrote (units, materials, water, unit cost, batch), plus the runs and
    the cost breakdown."""
    outputs = (await db.execute(select(ProductionOutput).where(ProductionOutput.production_order_id == order.id).order_by(ProductionOutput.run_number))
               ).scalars().all()
    good, rejected, planned = int(order.produced_good_qty or 0), int(order.produced_rejected_qty or 0), int(order.quantity)
    produced = good + rejected
    return {
        **(order.reconciliation or {}),
        "units": {"planned": planned, "good": good, "rejected": rejected, "cancelled": int(order.cancelled_qty or 0),
                  "variance": produced - planned, "yield_pct": round(good * 100 / planned, 2) if planned else None},
        "materials": [{"component": i.product_name, "planned": _num(i.quantity_required), "wastage": _num(i.wastage_quantity),
                       "damaged": _num(i.damaged_qty), "issued": _num(_d(i.actual_quantity) + _d(i.damaged_qty)),
                       "consumed": _num(i.actual_quantity), "returned": _num(i.returned_quantity), "cost": str(i.issued_cost or 0)}
                      for i in order.items],
        "water_litres": {"planned": str(order.planned_litres) if order.planned_litres is not None else None,
                         "allocated": str(order.water_allocation_litres) if order.water_allocation_litres is not None else None,
                         "actual": str(order.actual_water_litres) if order.actual_water_litres is not None else None},
        "unit_cost": str(_q(_d(order.total_cost) / produced)) if produced else "0",
        "batch": last_batch.batch_number if last_batch else (order.reconciliation or {}).get("batch"),
        "costs": {"material": str(order.material_cost or 0), "labour": str(order.labour_cost or 0), "machine": str(order.machine_cost or 0),
                  "overhead": str(order.overhead_cost or 0), "byproduct_credit": str(order.byproduct_credit or 0), "total": str(order.total_cost or 0),
                  "estimated": str(order.estimated_cost) if order.estimated_cost is not None else None},
        "runs": [{"run": o.run_number, "good": o.good_qty, "rejected": o.rejected_qty, "unit_cost": str(o.unit_cost), "total_cost": str(o.total_cost),
                  "final": o.is_final} for o in outputs],
    }


async def _audit(db: AsyncSession, order: ProductionOrder, user_id, action: str, summary: str) -> None:
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=order.tenant_id, actor_user_id=user_id, actor_name=None, action=f"work_order.{action}", entity_type="production_order",
                       entity_id=str(order.id), summary=f"{order.order_number}: {summary}")


async def runs_of(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> dict:
    """The runs, material moves and cost entries of a work order, for its detail screen."""
    order = (await db.execute(select(ProductionOrder).where(ProductionOrder.id == order_id, ProductionOrder.tenant_id == tenant_id))).unique().scalar_one_or_none()
    if order is None:
        raise NotFoundError("Production order not found")
    outputs = (await db.execute(select(ProductionOutput).where(ProductionOutput.production_order_id == order_id).order_by(ProductionOutput.run_number))).scalars().all()
    moves = (await db.execute(select(MaterialMove).where(MaterialMove.production_order_id == order_id).order_by(MaterialMove.created_at))).scalars().all()
    entries = (await db.execute(select(CostEntry).where(CostEntry.production_order_id == order_id).order_by(CostEntry.created_at))).scalars().all()
    batch_numbers = {}
    if any(o.batch_id for o in outputs):
        from app.modules.inventory.models.batch import InventoryBatch
        batch_numbers = dict((await db.execute(select(InventoryBatch.id, InventoryBatch.batch_number).where(
            InventoryBatch.id.in_({o.batch_id for o in outputs if o.batch_id})))).all())
    names = {i.id: i.product_name for i in order.items}
    wip = ZERO
    for item in order.items:
        wip += _wip_left(item, list(moves))[1]
    return {
        "remaining": _remaining(order),
        "wip_value": _money(wip),
        "runs": [{"id": o.id, "run_number": o.run_number, "good_qty": o.good_qty, "rejected_qty": o.rejected_qty, "batch_id": o.batch_id,
                  "batch_number": batch_numbers.get(o.batch_id), "material_cost": o.material_cost, "labour_cost": o.labour_cost,
                  "machine_cost": o.machine_cost, "overhead_cost": o.overhead_cost, "byproduct_credit": o.byproduct_credit, "total_cost": o.total_cost,
                  "unit_cost": o.unit_cost, "downtime_minutes": o.downtime_minutes, "notes": o.notes, "is_final": o.is_final, "created_at": o.created_at}
                 for o in outputs],
        "moves": [{"id": m.id, "kind": m.kind, "item_id": m.item_id, "material": names.get(m.item_id), "quantity": m.quantity,
                   "planned_quantity": m.planned_quantity, "cost": m.cost, "from_wip": m.from_wip, "reason": m.reason, "output_id": m.output_id,
                   "created_at": m.created_at} for m in moves],
        "costs": [{"id": e.id, "kind": e.kind, "description": e.description, "basis": e.basis, "quantity": e.quantity, "rate": e.rate,
                   "amount": e.amount, "output_id": e.output_id, "created_at": e.created_at} for e in entries],
    }


# ── Order preview, activity and batches (the Production Orders screens) ──────

async def preview(db: AsyncSession, tenant_id: uuid.UUID, *, product_id: uuid.UUID, quantity: int, bom_id: uuid.UUID | None,
                  branch_id: uuid.UUID | None, warehouse_id: uuid.UUID | None = None) -> dict:
    """What a new work order would need and cost, before it exists: its recipe's materials against the stock it would use (less what
    other approved orders hold), and an estimate (materials at current cost plus labour, machine and overhead rates that apply per unit,
    per order or on material cost; hours are entered later, so hourly rates are left out of the estimate)."""
    from app.modules.inventory.service.stock_ledger import reachable_balances
    from app.modules.manufacturing.service.bom_engine import lines as bom_lines
    from app.modules.manufacturing.service.production_order import _approved_bom
    from app.modules.manufacturing.service.stock_place import (
        check_production_warehouse,
        order_warehouse,
        reserved_in_branch,
    )
    if quantity <= 0:
        raise ValidationError("Plan a positive quantity")
    bom = await _approved_bom(db, tenant_id, product_id, bom_id)
    if bom is None:
        return {"bom": None, "materials": [], "estimate": None, "short_materials": 0}
    recipe = [line for line in await bom_lines(db, bom) if line.product_id]
    ids = {line.product_id for line in recipe}
    await check_production_warehouse(db, tenant_id, branch_id, warehouse_id)
    place = warehouse_id or await order_warehouse(db, tenant_id, branch_id)
    have = await reachable_balances(db, tenant_id, place, ids) if place else {
        p.id: _d(p.stock) for p in (await db.execute(select(Product).where(Product.id.in_(ids)))).unique().scalars().all()}
    held = await reserved_in_branch(db, tenant_id, branch_id, ids, None)
    products = {p.id: p for p in (await db.execute(select(Product).where(Product.id.in_(ids)))).unique().scalars().all()}
    materials, material_cost = [], ZERO
    for line in recipe:
        need = _q((line.per_unit + line.wastage_per_unit) * quantity)
        on_hand, reserved = have.get(line.product_id, ZERO), held.get(line.product_id, ZERO)
        free = on_hand - reserved
        cost = _money(need * _d(products[line.product_id].cost)) if line.product_id in products else ZERO
        material_cost += cost
        materials.append({"product_id": line.product_id, "name": line.name, "unit": line.unit, "required": need, "wastage": _q(line.wastage_per_unit * quantity),
                          "on_hand": on_hand, "reserved": reserved, "available": free, "shortage": max(need - free, ZERO), "optional": line.is_optional,
                          "estimated_cost": cost})
    rates = (await db.execute(select(CostRate).where(CostRate.tenant_id == tenant_id, CostRate.is_active.is_(True), CostRate.auto_apply.is_(True)))).scalars().all()
    conv = {"labour": ZERO, "machine": ZERO, "overhead": ZERO}
    for r in rates:
        if r.branch_id is not None and r.branch_id != branch_id:
            continue
        amount = (_d(r.rate) * quantity if r.basis == "per_unit" else _d(r.rate) if r.basis == "per_order"
                  else material_cost * _d(r.rate) / 100 if r.basis == "percent_of_material" else ZERO)
        conv[r.kind] += _money(amount)
    total = material_cost + sum(conv.values(), ZERO)
    estimate = {"materials": _money(material_cost), **{k: _money(v) for k, v in conv.items()}, "total": _money(total),
                "per_unit": _q(total / quantity), "hourly_rates_excluded": True}
    return {"bom": {"id": bom.id, "name": bom.name, "version": bom.version, "output_quantity": bom.output_quantity, "yield_percent": bom.yield_percent},
            "materials": materials, "estimate": estimate, "short_materials": sum(1 for m in materials if m["shortage"] > 0 and not m["optional"])}


async def activity(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> list[dict]:
    """Everything recorded about a work order and its batches, newest first, with who did it."""
    from app.modules.audit.models.audit import AuditLog
    from app.modules.inventory.models.batch import InventoryBatch
    from app.modules.tenants.models import User
    batch_ids = [str(b) for b in (await db.execute(select(InventoryBatch.id).where(InventoryBatch.production_order_id == order_id))).scalars().all()]
    rows = (await db.execute(select(AuditLog.created_at, AuditLog.action, AuditLog.summary, AuditLog.actor_name, User.full_name)
                             .outerjoin(User, User.id == AuditLog.actor_user_id)
                             .where(AuditLog.tenant_id == tenant_id, AuditLog.entity_id.in_([str(order_id), *batch_ids]))
                             .order_by(AuditLog.created_at.desc()).limit(200))).all()
    return [{"at": at, "action": action, "summary": summary, "by": actor or name} for at, action, summary, actor, name in rows]


async def order_batches(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> list[dict]:
    """The order's finished-goods batches with their inspection results."""
    from app.modules.inventory.models.batch import InventoryBatch
    from app.modules.manufacturing.models.quality import QualityCheck
    batches = (await db.execute(select(InventoryBatch).where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.production_order_id == order_id)
                                .order_by(InventoryBatch.created_at))).unique().scalars().all()
    checks = (await db.execute(select(QualityCheck).where(QualityCheck.batch_id.in_([b.id for b in batches])).order_by(QualityCheck.created_at))
              ).scalars().all() if batches else []
    return [{"id": b.id, "batch_number": b.batch_number, "status": b.status, "quantity": _d(b.quantity), "released": _d(b.quantity_remaining),
             "on_hold": _d(b.qty_on_hold), "rejected": _d(b.qty_rejected), "unit_cost": _d(b.unit_cost), "manufactured_date": b.manufactured_date,
             "expiry_date": b.expiry_date, "created_at": b.created_at,
             "checks": [{"id": c.id, "name": c.name, "stage": c.stage, "acceptable_range": c.acceptable_range, "result_value": c.result_value,
                         "result": c.result, "created_at": c.created_at} for c in checks if c.batch_id == b.id]} for b in batches]
