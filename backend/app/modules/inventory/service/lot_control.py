"""Batch management and Expiry management for a pharmacy: what every batch holds and when it expires, quarantine and disposal.

Quarantine takes stock of a batch out of sellable stock (expired, damaged, recalled); its value moves from Inventory to stock on hold.
From there it goes back to stock (never once expired) or is disposed of: someone asks, a person who may approve stock changes decides,
and only then is the value written off. Everything is on the batch's movements with who and when.

Only for pharmacies (`lots.lots_on`); every function here refuses any other business. A branch-limited person sees their branches only."""
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, case, distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.stock_context import set_reason
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.supplier import Supplier
from app.modules.inventory.models.variant import ProductVariant
from app.modules.inventory.service import lots
from app.modules.tenants.models import Branch

ZERO = Decimal(0)
SOON = 90  # days: "near expiry" everywhere in batch and expiry management
HOLD_REASONS = {"expired": "Expired", "damaged": "Damaged", "recalled": "Recalled", "other": "Other"}
DISPOSAL_METHODS = {"destroyed": "Destroyed", "returned": "Returned to the supplier", "handed_over": "Handed over for safe disposal", "other": "Other"}
WINDOWS = {"30": (0, 30), "60": (31, 60), "90": (61, 90), "soon": (0, SOON)}
STATUSES = ("in_stock", "active", "near", "expired", "quarantined", "disposal", "finished")

_LEFT, _HELD = InventoryBatch.quantity_remaining, InventoryBatch.qty_on_hold
_COST = func.coalesce(func.nullif(InventoryBatch.unit_cost, 0), ProductVariant.cost, Product.cost, 0)


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _money(value) -> float:
    return float(_d(value).quantize(Decimal("0.01")))


async def require(db: AsyncSession, user: Any) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant.")
    if not await lots.lots_on(db, user.tenant_id):
        raise ForbiddenError("Batch and expiry management is for pharmacies.")
    return user.tenant_id


def may_approve(user: Any) -> bool:
    """Who decides a disposal: owners, administrators and people who may approve stock changes."""
    held = set(getattr(user, "permissions_names", None) or [])
    return bool(getattr(user, "is_superuser", False)) or (getattr(user, "role", "") or "").lower() in ("admin", "owner") or bool(held & {"stock:approve", "approvals:approve"})


async def _scope(db: AsyncSession, user: Any, branch_id: uuid.UUID | None) -> list:
    """The batches this person may see: those of the branch chosen, else of their own branches, else all."""
    from app.modules.inventory.models.warehouse import Warehouse
    from app.modules.inventory.service.branch_stock import restricted_branches, viewing_warehouses
    mine = restricted_branches(user)
    if branch_id is not None and mine is not None and branch_id not in mine:
        raise ForbiddenError("You can only see stock in your own branches.")
    warehouses = await viewing_warehouses(db, user, branch_id)
    if warehouses is None:
        return []  # every branch, or one stock figure for the whole business
    owners = set((await db.execute(select(Warehouse.branch_id).where(Warehouse.id.in_(warehouses)))).scalars().all())
    if branch_id is not None:
        owners.add(branch_id)
    where = [InventoryBatch.branch_id.in_([o for o in owners if o is not None])]
    if None in owners:
        where.append(InventoryBatch.branch_id.is_(None))
    return [or_(*where)]


def _base(tenant_id: uuid.UUID, columns: Sequence) -> Any:
    return (select(*columns).select_from(InventoryBatch).join(Product, Product.id == InventoryBatch.product_id)
            .outerjoin(ProductVariant, ProductVariant.id == InventoryBatch.variant_id)
            .where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.is_lot.is_(True), InventoryBatch.status != "void"))


def _filters(today: date, *, search: str | None = None, product_id: uuid.UUID | None = None, supplier_id: uuid.UUID | None = None,
             window: str | None = None, status: str | None = None) -> list:
    in_window = {k: InventoryBatch.expiry_date.between(today + timedelta(days=a), today + timedelta(days=b)) for k, (a, b) in WINDOWS.items()}
    past = InventoryBatch.expiry_date < today
    out: list = []
    if search and (needle := search.strip()):
        like = f"%{needle.replace(chr(92), chr(92) * 2).replace('%', chr(92) + '%').replace('_', chr(92) + '_')}%"
        out.append(or_(Product.name.ilike(like), Product.sku.ilike(like), Product.barcode.ilike(like), InventoryBatch.batch_number.ilike(like)))
    if product_id:
        out.append(InventoryBatch.product_id == product_id)
    if supplier_id:
        out.append(InventoryBatch.supplier_id == supplier_id)
    if window == "expired":
        out.append(past)
    elif window == "watch":  # everything Expiry management is about
        out.append(or_(past, in_window["soon"]))
    elif window in in_window:
        out.append(in_window[window])
    if status == "active":
        out += [_LEFT > 0, ~past]
    elif status == "near":
        out += [_LEFT > 0, in_window["soon"]]
    elif status == "expired":
        out += [_LEFT > 0, past]
    elif status == "quarantined":
        out.append(_HELD > 0)
    elif status == "disposal":
        out += [_HELD > 0, InventoryBatch.disposal_requested_at.is_not(None)]
    elif status == "finished":
        out += [_LEFT <= 0, _HELD <= 0]
    elif status != "all":
        out.append(or_(_LEFT > 0, _HELD > 0))
    return out


def _row(batch: InventoryBatch, cost, today: date, branches: dict, users: dict) -> dict:
    left, held, cost = _d(batch.quantity_remaining), _d(batch.qty_on_hold), _d(cost)
    days = (batch.expiry_date - today).days if batch.expiry_date else None
    if left > 0:
        state = "expired" if days is not None and days < 0 else "near" if days is not None and days <= SOON else "active"
    else:
        state = "quarantined" if held > 0 else "finished"
    product, variant = batch.product, batch.variant
    name = product.name + (f" · {' / '.join(str(v) for v in variant.attributes.values())}" if variant is not None and variant.attributes else "")
    return {
        "id": batch.id, "product_id": batch.product_id, "variant_id": batch.variant_id, "product_name": name,
        "unit": (product.unit.abbreviation or product.unit.name) if getattr(product, "unit", None) else None,
        "batch_number": batch.batch_number, "supplier_id": batch.supplier_id, "supplier_name": batch.supplier.name if batch.supplier else None,
        "branch_id": batch.branch_id, "branch_name": branches.get(batch.branch_id), "received_at": batch.received_at,
        "manufactured_date": batch.manufactured_date, "expiry_date": batch.expiry_date, "days_left": days,
        "quantity": float(batch.quantity), "remaining": float(left), "on_hold": float(held), "disposed": float(batch.qty_rejected or 0),
        "unit_cost": float(cost), "cost_value": _money((left + held) * cost), "state": state,
        "hold_reason": batch.hold_reason if held > 0 else None, "hold_reason_label": HOLD_REASONS.get(batch.hold_reason or "") if held > 0 else None,
        "disposal_requested_at": batch.disposal_requested_at, "disposal_method": batch.disposal_method, "disposal_note": batch.disposal_note,
        "disposal_method_label": DISPOSAL_METHODS.get(batch.disposal_method or ""), "disposal_requested_by": users.get(batch.disposal_requested_by),
    }


async def _names(db: AsyncSession, batches: Sequence[InventoryBatch], extra_users: Sequence = ()) -> tuple[dict, dict]:
    from app.modules.tenants.models import User
    branches = {b.branch_id for b in batches if b.branch_id}
    users = {b.disposal_requested_by for b in batches if b.disposal_requested_by} | {u for u in extra_users if u}
    return (dict((await db.execute(select(Branch.id, Branch.name).where(Branch.id.in_(branches)))).tuples().all()) if branches else {},
            dict((await db.execute(select(User.id, func.coalesce(User.full_name, User.email)).where(User.id.in_(users)))).tuples().all()) if users else {})


async def list_lots(db: AsyncSession, user: Any, *, branch_id: uuid.UUID | None, sort: str = "expiry", offset: int = 0, limit: int = 25,
                    **filters) -> tuple[list[dict], int]:
    tenant_id = await require(db, user)
    today = await lots.business_today(db, tenant_id)
    where = [*await _scope(db, user, branch_id), *_filters(today, **filters)]
    total = (await db.execute(_base(tenant_id, [func.count(InventoryBatch.id)]).where(*where))).scalar_one()
    order = [InventoryBatch.received_at.desc()] if sort == "received" else [InventoryBatch.expiry_date.asc().nulls_last(), Product.name]
    rows = (await db.execute(_base(tenant_id, [InventoryBatch, _COST]).where(*where).order_by(*order, InventoryBatch.id).offset(offset).limit(limit))).unique().all()
    names = await _names(db, [b for b, _ in rows])
    return [_row(b, cost, today, *names) for b, cost in rows], total


async def summary(db: AsyncSession, user: Any, branch_id: uuid.UUID | None) -> dict:
    """The figures at the top of both pages, for every batch in view whatever the filters say."""
    tenant_id = await require(db, user)
    today = await lots.business_today(db, tenant_id)
    past = InventoryBatch.expiry_date < today
    groups = {"active": and_(_LEFT > 0, ~past), "near": and_(_LEFT > 0, InventoryBatch.expiry_date.between(today, today + timedelta(days=SOON))),
              **{f"within_{k}": and_(_LEFT > 0, InventoryBatch.expiry_date.between(today + timedelta(days=WINDOWS[k][0]), today + timedelta(days=WINDOWS[k][1])))
                 for k in ("30", "60", "90")},
              "expired": and_(_LEFT > 0, past), "quarantined": _HELD > 0, "past": and_(past, or_(_LEFT > 0, _HELD > 0)),
              "hold_expired": and_(_HELD > 0, InventoryBatch.hold_reason == "expired"), "hold_damaged": and_(_HELD > 0, InventoryBatch.hold_reason == "damaged"),
              "disposal": and_(_HELD > 0, InventoryBatch.disposal_requested_at.is_not(None))}
    worth = {"quarantined": _HELD, "hold_expired": _HELD, "hold_damaged": _HELD, "disposal": _HELD, "past": _LEFT + _HELD}
    columns = [func.count(distinct(case((groups["active"], InventoryBatch.product_id))))]
    for key, test in groups.items():
        columns += [func.count(case((test, 1))), func.coalesce(func.sum(case((test, worth.get(key, _LEFT) * _COST))), 0)]
    found = (await db.execute(_base(tenant_id, columns).where(*await _scope(db, user, branch_id)))).one()
    out: dict[str, Any] = {key: {"batches": found[1 + 2 * i], "cost_value": _money(found[2 + 2 * i])} for i, key in enumerate(groups)}
    out["medicines"] = found[0]
    return out


async def _find(db: AsyncSession, user: Any, batch_id: uuid.UUID, *, lock: bool = False) -> InventoryBatch:
    tenant_id = await require(db, user)
    where = [InventoryBatch.id == batch_id, InventoryBatch.tenant_id == tenant_id, InventoryBatch.is_lot.is_(True), *await _scope(db, user, None)]
    if lock:  # the product first, then its batch: the same order as a sale, so the two never wait for each other
        product = (await db.execute(select(InventoryBatch.product_id, InventoryBatch.variant_id).where(*where))).one_or_none()
        if product is not None:
            from app.modules.inventory.repository import ProductRepository
            await ProductRepository(db).lock_stock(tenant_id, {product[0]}, {product[1]} if product[1] else set())
    stmt = select(InventoryBatch).where(*where)
    if lock:
        stmt = stmt.with_for_update(of=InventoryBatch).execution_options(populate_existing=True)
    batch = (await db.execute(stmt)).unique().scalar_one_or_none()
    if batch is None:
        raise NotFoundError("Batch not found")
    return batch


KINDS = {"receive": "Received", "sale": "Sold", "sale_reversed": "Sale undone", "return": "Returned by a customer", "adjust": "Stock adjusted",
         "supplier_return": "Sent back to the supplier", "return_undone": "Supplier return undone", "transfer_out": "Transfer out", "transfer_in": "Transfer in",
         "transfer_undone": "Transfer cancelled", "hold": "Quarantined", "release": "Returned to stock", "dispose_request": "Disposal requested",
         "dispose_refused": "Disposal refused", "dispose": "Disposed of", "date_change": "Expiry date changed", "untracked": "Tracking switched off", "void": "Voided"}


async def detail(db: AsyncSession, user: Any, batch_id: uuid.UUID) -> dict:
    from app.modules.manufacturing.models.quality import BatchEvent
    from app.modules.procurement.models import PurchaseOrder
    batch = await _find(db, user, batch_id)
    today = await lots.business_today(db, user.tenant_id)
    cost = (await db.execute(_base(user.tenant_id, [_COST]).where(InventoryBatch.id == batch.id))).scalar_one_or_none()
    events = (await db.execute(select(BatchEvent).where(BatchEvent.batch_id == batch.id).order_by(BatchEvent.created_at.desc(), BatchEvent.id).limit(100))).scalars().all()
    branches, users = await _names(db, [batch], [e.user_id for e in events])
    twins = (await db.execute(_base(user.tenant_id, [InventoryBatch, _COST]).where(
        *await _scope(db, user, None), InventoryBatch.product_id == batch.product_id, InventoryBatch.variant_id.is_not_distinct_from(batch.variant_id),
        func.lower(InventoryBatch.batch_number) == batch.batch_number.lower(), InventoryBatch.id != batch.id))).unique().all()
    twin_names = await _names(db, [b for b, _ in twins])
    reference = None
    if batch.purchase_order_id:
        reference = (await db.execute(select(PurchaseOrder.reference).where(PurchaseOrder.id == batch.purchase_order_id))).scalar_one_or_none()

    def change(e: BatchEvent) -> float:
        # Holding and disposing move stock out of what can be sold or out of quarantine; the figure says by how much.
        moved = _d(e.available_after) - _d(e.available_before)
        return float(moved if moved else _d(e.hold_after) - _d(e.hold_before))

    return {**_row(batch, cost, today, branches, users), "purchase_order_id": batch.purchase_order_id, "purchase_reference": reference,
            "received_note": next((e.reason for e in reversed(events) if e.kind == "receive"), None), "notes": batch.notes, "can_approve": may_approve(user),
            "movements": [{"id": e.id, "kind": e.kind, "label": KINDS.get(e.kind, e.kind), "change": change(e), "left": float(e.available_after),
                           "reason": e.reason, "by": users.get(e.user_id), "at": e.created_at} for e in events],
            "other_branches": [_row(b, c, today, *twin_names) for b, c in twins if _d(b.quantity_remaining) > 0 or _d(b.qty_on_hold) > 0]}


async def product_figures(db: AsyncSession, user: Any, product_id: uuid.UUID, branch_id: uuid.UUID | None) -> dict:
    """One product's stock seen by batch: on hand, what can be sold, the nearest expiry and what has no batch yet."""
    from app.modules.inventory.service.branch_stock import stock_in, viewing_warehouses
    tenant_id = await require(db, user)
    product = (await db.execute(select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id))).unique().scalar_one_or_none()
    if product is None:
        raise NotFoundError("Product not found")
    today = await lots.business_today(db, tenant_id)
    scope = await _scope(db, user, branch_id)
    warehouses = await viewing_warehouses(db, user, branch_id)
    if warehouses is not None:
        stock = sum((q for (p, _), q in (await stock_in(db, tenant_id, warehouses)).items() if p == product_id), ZERO)
    elif product.has_variants:
        stock = _d((await db.execute(select(func.sum(ProductVariant.stock)).where(ProductVariant.product_id == product_id))).scalar_one())
    else:
        stock = _d(product.stock)
    good = and_(_LEFT > 0, InventoryBatch.expiry_date >= today)
    left, late, held, nearest = (await db.execute(_base(tenant_id, [
        func.coalesce(func.sum(_LEFT), 0), func.coalesce(func.sum(case((InventoryBatch.expiry_date < today, _LEFT))), 0), func.coalesce(func.sum(_HELD), 0),
        func.min(case((good, InventoryBatch.expiry_date)))]).where(InventoryBatch.product_id == product_id, *scope))).one()
    return {"tracked": await lots.needs_lot(db, tenant_id, product), "on_hand": float(stock), "sellable": float(max(ZERO, stock - _d(late))), "expired": float(late),
            "quarantined": float(held), "no_batch": float(max(ZERO, stock - _d(left))), "nearest_expiry": nearest,
            "nearest_days": (nearest - today).days if nearest else None,
            "last_30": await _last_month(db, user, product_id, branch_id, today, max(ZERO, stock - _d(late)))}


async def _last_month(db: AsyncSession, user: Any, product_id: uuid.UUID, branch_id: uuid.UUID | None, today: date, sellable: Decimal) -> dict:
    """How the medicine moved in the last 30 days, from the product's own history, and how long what can be sold will last at that pace.
    What the person has no access to (sales, purchases, costs) is left out as None."""
    from app.core.cost_visibility import can_see_costs
    from app.core.period import DatePeriod
    from app.modules.inventory.models.supplier import Supplier
    from app.modules.inventory.repository.history import ProductHistoryRepository
    from app.modules.inventory.service.history import context
    from app.modules.procurement.models import PurchaseItem, PurchaseOrder
    from app.modules.tenants.models import Tenant
    _, branches, modules = await context(db, user, product_id, branch_id)
    repo = ProductHistoryRepository(db)
    events = repo.events(user.tenant_id, product_id, modules)
    zone = (await db.execute(select(Tenant.timezone).where(Tenant.id == user.tenant_id))).scalar_one() or "UTC"
    recent = repo.filtered(events, branches, DatePeriod(from_date=today - timedelta(days=29), to_date=today, timezone=zone), None, None, branch_id)
    out: dict[str, Any] = {"sold": None, "received": None, "daily": None, "days_of_stock": None, "last_purchase": None, "price_change": None}
    if "sales" in modules:
        sold = max(ZERO, _d(await repo.sold(recent)))
        out |= {"sold": float(sold), "daily": round(float(sold / 30), 1), "days_of_stock": int(sellable * 30 / sold) if sold > 0 else None}
    if "procurement" in modules:
        rows = recent.subquery()
        out["received"] = float((await db.execute(select(func.coalesce(func.sum(rows.c.quantity_change), 0)).where(rows.c.type == "receipt"))).scalar_one())
        ever = repo.filtered(events, branches, DatePeriod(), None, None, branch_id).subquery()
        at = func.max(ever.c.occurred_at)
        latest = (await db.execute(select(ever.c.source_id, at.label("on")).where(ever.c.type == "receipt").group_by(ever.c.source_id).order_by(at.desc()).limit(2))).all()

        async def lines(order: str) -> Any:
            return (await db.execute(select(PurchaseOrder.id, PurchaseOrder.reference, PurchaseOrder.currency_code, Supplier.name, PurchaseItem.unit_cost, PurchaseItem.stock_factor,
                                            PurchaseItem.variant_id)
                                     .join(PurchaseItem, PurchaseItem.purchase_order_id == PurchaseOrder.id).outerjoin(Supplier, Supplier.id == PurchaseOrder.supplier_id)
                                     .where(PurchaseOrder.id == uuid.UUID(order), PurchaseOrder.tenant_id == user.tenant_id, PurchaseItem.product_id == product_id)
                                     .order_by(PurchaseItem.id))).all()

        def each(line: Any) -> Decimal:
            return _d(line.unit_cost) / (_d(line.stock_factor) or 1)
        bought = next(iter(await lines(latest[0].source_id)), None) if latest else None
        if bought is not None:
            costs = can_see_costs(user)
            out["last_purchase"] = {"order_id": bought.id, "reference": bought.reference, "supplier": bought.name, "on": latest[0].on,
                                    "unit_cost": float(each(bought)) if costs else None, "currency": bought.currency_code}
            if costs and len(latest) > 1:  # only like with like: the same variant, bought in the same currency
                before = next((x for x in await lines(latest[1].source_id) if x.variant_id == bought.variant_id and x.currency_code == bought.currency_code and each(x) > 0), None)
                if before is not None:
                    out["price_change"] = {"percent": round(float((each(bought) - each(before)) / each(before) * 100), 1), "since": latest[1].on}
    return out


# ── Quarantine and disposal ──────────────────────────────────────────────────

async def _warehouse_for(db: AsyncSession, batch: InventoryBatch, *, taking: bool) -> uuid.UUID | None:
    """The warehouse whose stock changes with this batch: the one its branch sells from, or where the stock really is when taking."""
    from app.modules.inventory.models.warehouse import StockMovement, Warehouse
    from app.modules.inventory.service.branch_stock import _selling, _warehouses
    rows = [r for r in await _warehouses(db, batch.tenant_id, active_only=True) if r.branch_id == batch.branch_id]
    if not rows:
        return None
    chosen = _selling(rows, batch.branch_id) or rows[0].id
    if taking:
        held = (await db.execute(select(StockMovement.warehouse_id, func.sum(StockMovement.quantity)).join(Warehouse, Warehouse.id == StockMovement.warehouse_id).where(
            StockMovement.tenant_id == batch.tenant_id, StockMovement.product_id == batch.product_id, StockMovement.variant_id.is_not_distinct_from(batch.variant_id),
            StockMovement.warehouse_id.in_([r.id for r in rows])).group_by(StockMovement.warehouse_id))).tuples().all()
        most = dict(held)
        if most and _d(most.get(chosen)) <= 0:
            chosen = max(most, key=lambda w: _d(most[w]))
    return chosen


async def _stock_of(db: AsyncSession, batch: InventoryBatch) -> tuple[Product | ProductVariant, Decimal, str]:
    product = await db.get(Product, batch.product_id)
    variant = await db.get(ProductVariant, batch.variant_id) if batch.variant_id else None
    return variant or product, _d((variant.cost if variant is not None and variant.cost else product.cost) or 0), product.item_type


async def _record(db: AsyncSession, user: Any, batch: InventoryBatch, kind: str, quantity: Decimal, before: tuple, reason: str, action: str, summary_: str) -> None:
    from app.modules.audit.service import record_audit
    from app.modules.manufacturing.service.batches import _event
    _event(db, batch, kind, quantity, avail_before=before[0], hold_before=before[1], from_status=before[2], user_id=user.id, reason=reason[:500])
    await record_audit(db, tenant_id=batch.tenant_id, actor_user_id=user.id, actor_name=getattr(user, "full_name", None), action=action, entity_type="batch",
                       entity_id=str(batch.id), summary=summary_, changes={"quantity": str(quantity), "reason": reason})


async def _book(db: AsyncSession, user: Any, batch: InventoryBatch, description: str, debit: tuple[str, str], credit: tuple[str, str], value: Decimal) -> None:
    from app.modules.accounting.service.transaction import post_journal
    if value > 0:
        await post_journal(db, batch.tenant_id, user.id, type="adjustment", description=description[:500], branch_id=batch.branch_id,
                           client_reference=f"lot:{uuid.uuid4().hex}", lines=[(*debit, "debit", value, description[:200]), (*credit, "credit", value, description[:200])])


ON_HOLD = ("1230", "Stock on hold")
LOSS = ("5800", "Inventory Adjustment")


def _state(batch: InventoryBatch) -> tuple:
    return _d(batch.quantity_remaining), _d(batch.qty_on_hold), batch.status


async def quarantine(db: AsyncSession, user: Any, batch_id: uuid.UUID, *, reason: str, note: str | None, quantity: Decimal | None) -> dict:
    """Takes a batch, or part of it, out of stock: it can't be sold, moved or counted until someone decides what happens to it."""
    from app.modules.accounting.service.transaction import inventory_account
    batch = await _find(db, user, batch_id, lock=True)
    left = _d(batch.quantity_remaining)
    if left <= 0:
        raise ConflictError("This batch has nothing left in stock to quarantine.")
    if batch.disposal_requested_at is not None:
        raise ConflictError("A disposal of this batch is waiting for approval. Decide it first.")
    quantity = left if quantity is None else quantity
    if quantity > left:
        message = f"Only {lots._n(left)} of this batch is in stock."
        raise ValidationError(message, field_errors={"quantity": [message]})
    today = await lots.business_today(db, batch.tenant_id)
    if reason == "expired" and not lots.expired(batch, today):
        message = "This batch has not expired yet. Choose another reason."
        raise ValidationError(message, field_errors={"reason": [message]})
    target, cost, item_type = await _stock_of(db, batch)
    here = await lots.on_hand(db, batch.tenant_id, batch.product_id, batch.variant_id, lots.Place(await _by_branch(db, batch.tenant_id), batch.branch_id))
    if here < quantity:
        raise ConflictError(f"Only {lots._n(max(ZERO, here))} of this medicine is in stock here. Count the stock first.")
    before = _state(batch)
    text = HOLD_REASONS[reason] + (f": {note.strip()}" if note and note.strip() else "")
    set_reason("quality_hold", reference_type="batch", reference_id=batch.id, reference_number=batch.batch_number, note=f"Quarantined ({text})"[:200],
               warehouse_id=await _warehouse_for(db, batch, taking=True))
    target.stock = _d(target.stock) - quantity
    value = (quantity * cost).quantize(Decimal("0.01"))
    batch.quantity_remaining, batch.qty_on_hold = left - quantity, _d(batch.qty_on_hold) + quantity
    batch.hold_reason, batch.hold_value = reason, _d(batch.hold_value) + value
    if batch.quantity_remaining == 0:
        batch.status = "quarantined"
    await db.flush()
    await _book(db, user, batch, f"Batch {batch.batch_number} quarantined: {text}", ON_HOLD, inventory_account(item_type), value)
    await _record(db, user, batch, "hold", quantity, before, text, "batch.quarantine", f"Batch {batch.batch_number} quarantined: {text}")
    await db.commit()
    return await detail(db, user, batch.id)


async def _by_branch(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    from app.modules.inventory.service.branch_stock import _warehouses
    return bool(await _warehouses(db, tenant_id, active_only=True))


async def release(db: AsyncSession, user: Any, batch_id: uuid.UUID, *, note: str) -> dict:
    """Quarantined stock that turned out fine goes back on the shelf. Never once it has expired."""
    from app.modules.accounting.service.transaction import inventory_account
    if not may_approve(user):
        raise ForbiddenError("Only a manager can return quarantined stock to the shelf.")
    batch = await _find(db, user, batch_id, lock=True)
    held = _d(batch.qty_on_hold)
    if held <= 0:
        raise ConflictError("This batch has nothing in quarantine.")
    if batch.disposal_requested_at is not None:
        raise ConflictError("A disposal of this batch is waiting for approval. Refuse it first.")
    if lots.expired(batch, await lots.business_today(db, batch.tenant_id)):
        raise ConflictError("This batch has expired, so it can't go back to stock. Record its disposal instead.")
    target, _, item_type = await _stock_of(db, batch)
    before, value = _state(batch), _d(batch.hold_value)
    set_reason("release", reference_type="batch", reference_id=batch.id, reference_number=batch.batch_number, note=f"Returned to stock: {note}"[:200],
               warehouse_id=await _warehouse_for(db, batch, taking=False))
    target.stock = _d(target.stock) + held
    batch.quantity_remaining, batch.qty_on_hold, batch.status = _d(batch.quantity_remaining) + held, 0, "released"
    batch.hold_reason, batch.hold_value = None, 0
    await db.flush()
    await _book(db, user, batch, f"Batch {batch.batch_number} returned to stock: {note}", inventory_account(item_type), ON_HOLD, value)
    await _record(db, user, batch, "release", held, before, note, "batch.release", f"Batch {batch.batch_number} returned to stock: {note}")
    await db.commit()
    return await detail(db, user, batch.id)


async def request_disposal(db: AsyncSession, user: Any, batch_id: uuid.UUID, *, method: str, note: str) -> dict:
    """Asks to dispose of what is in quarantine. Someone who may approve it records it at once; anyone else waits for a manager."""
    batch = await _find(db, user, batch_id, lock=True)
    if _d(batch.qty_on_hold) <= 0:
        raise ConflictError("Quarantine the batch first, then record its disposal.")
    if batch.disposal_requested_at is not None:
        raise ConflictError("A disposal of this batch is already waiting for approval.")
    batch.disposal_method, batch.disposal_note = method, note
    batch.disposal_requested_by, batch.disposal_requested_at = user.id, datetime.now(UTC)
    text = f"{DISPOSAL_METHODS[method]}: {note}"
    if may_approve(user):
        await _dispose(db, user, batch, text)
    else:
        await _record(db, user, batch, "dispose_request", _d(batch.qty_on_hold), _state(batch), text, "batch.dispose_request",
                      f"Disposal of batch {batch.batch_number} requested: {text}")
        from app.modules.notifications.engine import publish
        await publish(db, batch.tenant_id, "inventory.disposal_requested", title=f"Disposal of batch {batch.batch_number} needs approval",
                      body=f"{lots._n(batch.qty_on_hold)} of {batch.product.name}. {text}"[:500], dedupe=f"disposal:{batch.id}:{batch.disposal_requested_at.isoformat()}",
                      link=f"/inventory/expiry?batch={batch.id}", branch_ids=[batch.branch_id], reference=batch.batch_number, actor=user.id)
    await db.commit()
    return await detail(db, user, batch.id)


async def _dispose(db: AsyncSession, user: Any, batch: InventoryBatch, text: str) -> None:
    before, quantity, value = _state(batch), _d(batch.qty_on_hold), _d(batch.hold_value)
    batch.qty_rejected, batch.qty_on_hold, batch.hold_value = _d(batch.qty_rejected) + quantity, 0, 0
    batch.disposal_requested_at = batch.disposal_requested_by = None
    batch.status = "released" if _d(batch.quantity_remaining) > 0 else "rejected"
    await db.flush()
    await _book(db, user, batch, f"Batch {batch.batch_number} disposed of: {text}", LOSS, ON_HOLD, value)
    await _record(db, user, batch, "dispose", quantity, before, text, "batch.dispose", f"Batch {batch.batch_number} disposed of: {text}")


async def decide_disposal(db: AsyncSession, user: Any, batch_id: uuid.UUID, *, approve: bool, note: str | None) -> dict:
    if not may_approve(user):
        raise ForbiddenError("Only a manager can approve or refuse a disposal.")
    batch = await _find(db, user, batch_id, lock=True)
    if batch.disposal_requested_at is None or _d(batch.qty_on_hold) <= 0:
        raise ConflictError("No disposal of this batch is waiting for approval.")
    asked = f"{DISPOSAL_METHODS.get(batch.disposal_method or '', 'Disposal')}: {batch.disposal_note}"
    if approve:
        await _dispose(db, user, batch, asked + (f" (approved: {note.strip()})" if note and note.strip() else ""))
    else:
        if not (note or "").strip():
            raise ValidationError("Say why the disposal is refused.", field_errors={"note": ["Say why the disposal is refused."]})
        await _record(db, user, batch, "dispose_refused", _d(batch.qty_on_hold), _state(batch), note.strip(), "batch.dispose_refused",
                      f"Disposal of batch {batch.batch_number} refused: {note.strip()}")
        batch.disposal_method = batch.disposal_note = batch.disposal_requested_at = batch.disposal_requested_by = None
    await db.commit()
    return await detail(db, user, batch.id)


async def date_changed(db: AsyncSession, batch: InventoryBatch, old: date | None, user: Any) -> None:
    """A corrected expiry date decides whether medicine may be sold, so the change is written down with who made it."""
    from app.modules.audit.service import record_audit
    from app.modules.manufacturing.service.batches import _event
    before = _state(batch)
    text = f"Expiry date changed from {old:%d %b %Y} to {batch.expiry_date:%d %b %Y}" if old and batch.expiry_date else "Expiry date changed"
    _event(db, batch, "date_change", ZERO, avail_before=before[0], hold_before=before[1], from_status=before[2], user_id=user.id if user else None, reason=text)
    await record_audit(db, tenant_id=batch.tenant_id, actor_user_id=user.id if user else None, actor_name=getattr(user, "full_name", None), action="batch.expiry_date",
                       entity_type="batch", entity_id=str(batch.id), summary=f"Batch {batch.batch_number}: {text}", changes={"from": str(old), "to": str(batch.expiry_date)})


async def suppliers(db: AsyncSession, user: Any) -> list[dict]:
    """The suppliers batches came from, for the filter."""
    tenant_id = await require(db, user)
    rows = (await db.execute(select(Supplier.id, Supplier.name).where(Supplier.id.in_(
        select(InventoryBatch.supplier_id).where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.is_lot.is_(True)))).order_by(Supplier.name))).all()
    return [{"id": i, "name": n} for i, n in rows]

