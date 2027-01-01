"""Batches of medicine: a pharmacy receives every product that tracks expiry with its batch number and expiry date.

Only for businesses in the Pharmacy industry (retail and wholesale), unless Pesaa switched Batch tracking off for them. A manufacturer's
own batches (quality inspection, release) are another flow: see manufacturing/service/batches.py.

A supplier's batch number is not unique in a business: the same batch comes in several deliveries and to several branches. One row is kept
per product, branch and batch number (`InventoryBatch.is_lot`); receiving it again adds to it. Quantities are in the product's base unit."""
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ValidationError
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.inventory.schemas.batch import LotInput
from app.modules.tenants.models import Branch, Tenant

INDUSTRY = "Pharmacy"
PART = "inventory.batches"


async def lots_on(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    """Whether this business receives medicine by batch: a pharmacy with Batch tracking not switched off by Pesaa."""
    industry = (await db.execute(select(Tenant.industry).where(Tenant.id == tenant_id))).scalar_one_or_none()
    if industry != INDUSTRY:
        return False
    from app.modules.tenants.service.feature import resolve_modules
    from app.modules.tenants.service.feature_items import part_states
    return (await part_states(db, tenant_id, await resolve_modules(db, tenant_id))).get(PART, "on") == "on"


async def needs_lot(db: AsyncSession, tenant_id: uuid.UUID, product: Product) -> bool:
    """Whether stock of this product comes in only with a batch number and expiry date."""
    if not product.tracks_expiry or not await lots_on(db, tenant_id):
        return False
    from app.modules.manufacturing.service.batches import is_tracked
    return not await is_tracked(db, tenant_id, product.id)


async def default_tracks_expiry(db: AsyncSession, tenant_id: uuid.UUID, values: dict, on: bool | None = None) -> bool:
    """What a product is saved with: as chosen, else on for a pharmacy's finished goods. Always off for other businesses.
    `on` is `lots_on`, when the caller already asked (an import of many rows)."""
    chosen = values.get("tracks_expiry")
    if chosen is False or not (await lots_on(db, tenant_id) if on is None else on):
        return False
    if values.get("tracks_serials"):
        if chosen:
            raise ValidationError(SERIALS, field_errors={"tracks_expiry": [SERIALS]})
        return False
    return True if chosen else (values.get("item_type") or "finished_good") == "finished_good"


SERIALS = "A serial-numbered product can't also track batches and expiry dates."


async def business_today(db: AsyncSession, tenant_id: uuid.UUID) -> date:
    name = (await db.execute(select(Tenant.timezone).where(Tenant.id == tenant_id))).scalar_one_or_none()
    try:
        return datetime.now(ZoneInfo(name or "UTC")).date()
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now(UTC).date()


@dataclass(frozen=True)
class Place:
    """Where stock and its batches are counted together. With warehouses that is a branch (its warehouses), or the shared warehouses no
    branch owns (`branch_id` None). Without warehouses the whole business is one place, and its batches are kept under the main branch."""
    by_branch: bool
    branch_id: uuid.UUID | None


async def place_of(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, warehouse_id: uuid.UUID | None = None) -> Place:
    """The place a stock change belongs to: the warehouse's when it is known, else that of the warehouse the branch sells from."""
    from app.modules.inventory.models.warehouse import Warehouse
    from app.modules.inventory.service.branch_stock import NoBranchWarehouse, selling_warehouse
    if warehouse_id is None:
        try:
            warehouse_id = await selling_warehouse(db, tenant_id, branch_id)
        except NoBranchWarehouse:
            return Place(True, branch_id)
    if warehouse_id is not None:
        return Place(True, (await db.execute(select(Warehouse.branch_id).where(Warehouse.id == warehouse_id))).scalar_one_or_none())
    return Place(False, (await db.execute(select(Branch.id).where(Branch.tenant_id == tenant_id, Branch.is_main.is_(True)).limit(1))).scalar_one_or_none())


def _at(place: Place) -> list:
    return [InventoryBatch.branch_id.is_not_distinct_from(place.branch_id)] if place.by_branch else []


async def on_hand(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, variant_id: uuid.UUID | None, place: Place) -> Decimal:
    """The stock in this place, with or without a batch (what is in quarantine is not stock)."""
    from app.modules.inventory.models.variant import ProductVariant
    from app.modules.inventory.models.warehouse import StockMovement, Warehouse
    await db.flush()
    if place.by_branch:
        here = select(Warehouse.id).where(Warehouse.tenant_id == tenant_id, Warehouse.branch_id.is_not_distinct_from(place.branch_id))
        stmt = select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
            StockMovement.tenant_id == tenant_id, StockMovement.product_id == product_id, StockMovement.variant_id.is_not_distinct_from(variant_id),
            StockMovement.warehouse_id.in_(here))
    else:
        source = ProductVariant if variant_id else Product
        stmt = select(source.stock).where(source.id == (variant_id or product_id))
    return Decimal(str((await db.execute(stmt)).scalar_one_or_none() or 0))


async def lots_at(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, variant_id: uuid.UUID | None, place: Place) -> list[InventoryBatch]:
    """The batches with stock in this place, locked, earliest expiry first."""
    return list((await db.execute(select(InventoryBatch).where(
        InventoryBatch.tenant_id == tenant_id, InventoryBatch.product_id == product_id, InventoryBatch.is_lot.is_(True), InventoryBatch.quantity_remaining > 0,
        InventoryBatch.variant_id.is_not_distinct_from(variant_id), *_at(place))
        .order_by(InventoryBatch.expiry_date.asc().nulls_last(), InventoryBatch.received_at, InventoryBatch.id)
        .with_for_update(of=InventoryBatch).execution_options(populate_existing=True))).unique().scalars().all())


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _n(value: Decimal) -> str:
    return f"{float(value):g}"


def check_lots(name: str, lots: Sequence[LotInput] | None, quantity: Decimal, today: date, *, field: str = "batches", allow_expired: bool = False) -> None:
    """The batches entered for one product: at least one, none expired or entered twice, adding up to the quantity received."""
    if not lots:
        message = f"Enter the batch number and expiry date of {name}."
        raise ValidationError(message, field_errors={field: [message]})
    problems: dict[str, list[str]] = {}
    seen: set[str] = set()
    for i, lot in enumerate(lots):
        if lot.batch_number.casefold() in seen:
            problems[f"{field}.{i}.batch_number"] = [f"Batch {lot.batch_number} of {name} is entered twice. Put its quantity on one line."]
        seen.add(lot.batch_number.casefold())
        if lot.expiry_date < today and not allow_expired:
            problems[f"{field}.{i}.expiry_date"] = [f"Batch {lot.batch_number} of {name} is already expired. Don't receive it; send it back to the supplier."]
        elif lot.manufactured_date and lot.manufactured_date > lot.expiry_date:
            problems[f"{field}.{i}.manufactured_date"] = [f"Batch {lot.batch_number} of {name} can't be made after it expires."]
    total, expected = sum((lot.quantity for lot in lots), Decimal(0)), Decimal(str(quantity))
    if not problems and round(total, 3) != round(expected, 3):
        problems[field] = [f"The batches of {name} add up to {_n(total)}, but {_n(expected)} is being received."]
    if problems:
        raise ValidationError(next(iter(problems.values()))[0], field_errors=problems)


async def receive_lots(db: AsyncSession, tenant_id: uuid.UUID, product: Product, lots: Sequence[LotInput] | None, quantity, *, source: str,
                       reason: str, allow_expired: bool = False, warehouse_id: uuid.UUID | None = None, variant_id: uuid.UUID | None = None, factor: Decimal = Decimal(1), unit_cost=0, branch_id: uuid.UUID | None = None,
                       supplier_id: uuid.UUID | None = None, purchase_order_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None,
                       reference_type: str | None = None, reference_id: uuid.UUID | None = None, field: str = "batches") -> list[InventoryBatch]:
    """Checks and books the batches of one product coming in, each on its own row (or added to the row this branch already has). Does
    nothing for a product that needs no batch. The caller moves the stock itself in the same transaction and commits.

    `quantity` and the batches are in the unit received, `factor` base units each; `unit_cost` is per base unit."""
    from app.modules.manufacturing.service.batches import _event
    if not await needs_lot(db, tenant_id, product):
        return []
    check_lots(product.name, lots, quantity, await business_today(db, tenant_id), field=field, allow_expired=allow_expired)
    branch_id = (await place_of(db, tenant_id, branch_id, warehouse_id)).branch_id
    cost = Decimal(str(unit_cost or 0))
    out = []
    for i, lot in enumerate(lots or []):
        quantity = lot.quantity * factor
        found = (await db.execute(select(InventoryBatch).where(
            InventoryBatch.tenant_id == tenant_id, InventoryBatch.product_id == product.id, InventoryBatch.is_lot.is_(True),
            InventoryBatch.variant_id.is_not_distinct_from(variant_id), InventoryBatch.branch_id.is_not_distinct_from(branch_id),
            func.lower(InventoryBatch.batch_number) == lot.batch_number.lower()).with_for_update(of=InventoryBatch))).unique().scalar_one_or_none()
        if found is not None:
            if found.expiry_date != lot.expiry_date:
                message = (f"Batch {found.batch_number} of {product.name} is already recorded with the expiry date "
                           f"{found.expiry_date:%d %b %Y}. Check the date on the box.")
                raise ConflictError(message, field_errors={f"{field}.{i}.expiry_date": [message]})
            if found.status == "rejected":  # an earlier delivery of it was disposed of
                found.status = "released"
            if found.status != "released":
                message = f"Batch {found.batch_number} of {product.name} is {found.status.replace('_', ' ')}, so no more of it can be received."
                raise ConflictError(message, field_errors={f"{field}.{i}.batch_number": [message]})
            batch, before = found, Decimal(str(found.quantity_remaining))
            batch.unit_cost = ((before * Decimal(str(batch.unit_cost)) + quantity * cost) / (before + quantity)).quantize(Decimal("0.0001"))
            batch.quantity = Decimal(str(batch.quantity)) + quantity
            batch.quantity_remaining = before + quantity
            batch.supplier_id = supplier_id or batch.supplier_id
            batch.purchase_order_id = purchase_order_id or batch.purchase_order_id
        else:
            before = Decimal(0)
            batch = InventoryBatch(id=uuid.uuid4(), tenant_id=tenant_id, product_id=product.id, variant_id=variant_id, branch_id=branch_id, is_lot=True,
                                   batch_number=lot.batch_number, expiry_date=lot.expiry_date, manufactured_date=lot.manufactured_date,
                                   quantity=quantity, quantity_remaining=quantity, qty_on_hold=0, qty_rejected=0, unit_cost=cost, status="released",
                                   source=source, supplier_id=supplier_id, purchase_order_id=purchase_order_id)
            db.add(batch)
        await db.flush()
        _event(db, batch, "receive", quantity, avail_before=before, hold_before=Decimal(0), from_status=None, user_id=user_id, reason=reason[:200],
               reference_type=reference_type, reference_id=reference_id)
        out.append(batch)
    return out


async def record_existing(db: AsyncSession, tenant_id: uuid.UUID, product: Product, lot: LotInput, *, variant_id: uuid.UUID | None = None,
                          branch_id: uuid.UUID | None = None, unit_cost=0, supplier_id: uuid.UUID | None = None,
                          user_id: uuid.UUID | None = None) -> InventoryBatch:
    """Gives a batch to stock that is already here without one (from before batches were recorded). The stock figure doesn't change."""
    from app.modules.inventory.repository import ProductRepository
    await ProductRepository(db).lock_stock(tenant_id, {product.id}, {variant_id} if variant_id else set())
    place = await place_of(db, tenant_id, branch_id)
    held = sum((_d(b.quantity_remaining) for b in await lots_at(db, tenant_id, product.id, variant_id, place)), Decimal(0))
    free = max(Decimal(0), await on_hand(db, tenant_id, product.id, variant_id, place) - held)
    if lot.quantity > free:
        message = (f"Only {_n(free)} of {product.name} in stock has no batch yet. To add new stock, receive it with its batch."
                   if free else f"All the stock of {product.name} already has a batch. To add new stock, receive it with its batch.")
        raise ValidationError(message, field_errors={"quantity": [message]})
    return (await receive_lots(db, tenant_id, product, [lot], lot.quantity, source="adjustment", reason="Batch recorded for stock already here",
                               allow_expired=True, variant_id=variant_id, branch_id=branch_id, unit_cost=unit_cost, supplier_id=supplier_id,
                               user_id=user_id))[0]


# ── Stock going out, coming back and moving ──────────────────────────────────

def expired(batch: InventoryBatch, today: date) -> bool:
    """Medicine can be sold up to and including the date printed on it."""
    return batch.expiry_date is not None and batch.expiry_date < today


def _move(db: AsyncSession, batch: InventoryBatch, change: Decimal, kind: str, *, user_id: uuid.UUID | None, reason: str,
          reference_type: str | None = None, reference_id: uuid.UUID | None = None) -> None:
    """One change of a batch's stock, with its line in the batch's movements."""
    from app.modules.manufacturing.service.batches import _event
    before, status = _d(batch.quantity_remaining), batch.status
    batch.quantity_remaining = before + change
    if change > 0 and status != "released":
        batch.status = "released"  # it holds stock again; what is in quarantine stays there
    _event(db, batch, kind, change, avail_before=before, hold_before=_d(batch.qty_on_hold), from_status=status, user_id=user_id, reason=reason[:500],
           reference_type=reference_type, reference_id=reference_id)


async def sell(db: AsyncSession, tenant_id: uuid.UUID, *, item, product: Product | None, variant_id: uuid.UUID | None, quantity, order,
               user_id: uuid.UUID | None, warehouse_id: uuid.UUID | None = None, batch_id: uuid.UUID | None = None, pending=0) -> None:
    """A sale line takes its medicine from the batch that expires first (or the one picked by hand), then from stock with no batch
    recorded. Expired batches are never sold: the sale is refused when only they are left. Called once the stock itself went down;
    `pending` is what later lines of the same sale took of the same product. The line keeps the product's own cost."""
    from app.modules.manufacturing.models.quality import BatchAllocation
    from app.modules.manufacturing.service.batches import is_tracked
    if product is None or not product.tracks_expiry or await is_tracked(db, tenant_id, product.id):
        return
    blocks = await lots_on(db, tenant_id)
    place = await place_of(db, tenant_id, order.branch_id, warehouse_id)
    rows = await lots_at(db, tenant_id, product.id, variant_id, place)
    today, want = await business_today(db, tenant_id), _d(quantity)
    past = [b for b in rows if expired(b, today)] if blocks else []
    good = [b for b in rows if b not in past]
    if batch_id is not None and blocks:
        picked = next((b for b in rows if b.id == batch_id), None)
        if picked is None:
            raise ValidationError(f"The chosen batch of {product.name} has no stock here to sell.")
        if picked in past:
            raise ValidationError(f"Batch {picked.batch_number} of {product.name} expired on {picked.expiry_date:%d %b %Y}, so it can't be sold.")
        if _d(picked.quantity_remaining) < want:
            raise ValidationError(f"Batch {picked.batch_number} of {product.name} has only {_n(picked.quantity_remaining)} left.")
        good = [picked]
    elif past:
        held = sum((_d(b.quantity_remaining) for b in rows), Decimal(0))
        no_batch = max(Decimal(0), await on_hand(db, tenant_id, product.id, variant_id, place) + want + _d(pending) - held)
        can_sell = sum((_d(b.quantity_remaining) for b in good), Decimal(0)) + no_batch
        if want > can_sell:
            first = past[0]
            rest = f"Only {_n(can_sell)} can be sold." if can_sell > 0 else "There is no other stock to sell."
            raise ValidationError(f"Batch {first.batch_number} of {product.name} expired on {first.expiry_date:%d %b %Y}, so it can't be sold. {rest}")
    for batch in good:
        take = min(want, _d(batch.quantity_remaining))
        if take <= 0:
            continue
        db.add(BatchAllocation(tenant_id=tenant_id, batch_id=batch.id, kind="sale", quantity=take, unit_cost=_d(batch.unit_cost), order_item_id=item.id,
                               order_id=order.id, customer_id=order.customer_id, manual=batch_id is not None))
        _move(db, batch, -take, "sale", user_id=user_id, reason=f"Sold on {order.order_number}", reference_type="order", reference_id=order.id)
        want -= take


async def take_back(db: AsyncSession, tenant_id: uuid.UUID, order_item_id: uuid.UUID | None, quantity, *, user_id: uuid.UUID | None, reason: str,
                    reference_type: str, reference_id: uuid.UUID | None) -> None:
    """Medicine a customer returned goes back to the batches it was sold from."""
    from app.modules.manufacturing.models.quality import BatchAllocation
    if order_item_id is None:
        return
    left = _d(quantity)
    for sold, batch in (await db.execute(select(BatchAllocation, InventoryBatch).join(InventoryBatch, InventoryBatch.id == BatchAllocation.batch_id).where(
            BatchAllocation.tenant_id == tenant_id, BatchAllocation.order_item_id == order_item_id, BatchAllocation.kind == "sale", InventoryBatch.is_lot.is_(True))
            .order_by(InventoryBatch.expiry_date.desc()).with_for_update(of=[BatchAllocation, InventoryBatch]))).unique().all():
        take = min(left, _d(sold.quantity) - _d(sold.reversed_qty))
        if take <= 0:
            continue
        sold.reversed_qty = _d(sold.reversed_qty) + take
        _move(db, batch, take, "return", user_id=user_id, reason=reason, reference_type=reference_type, reference_id=reference_id)
        left -= take


async def stock_went_down(db: AsyncSession, tenant_id: uuid.UUID, product: Product, variant_id: uuid.UUID | None, quantity, *, user_id: uuid.UUID | None,
                          reason: str, branch_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None, kind: str = "adjust",
                          expired_first: bool = False, purchase_order_id: uuid.UUID | None = None, reference_type: str | None = None,
                          reference_id: uuid.UUID | None = None) -> None:
    """Stock left other than by a sale (counted less, damaged, sent back to the supplier): the batches follow. Called once the stock
    itself went down by `quantity`. Batches the reason points at go first (the expired ones, or those of that purchase), then stock with
    no batch, then the batches that expire first, so the batches here never hold more than the stock does."""
    if not product.tracks_expiry or _d(quantity) <= 0:
        return
    place = await place_of(db, tenant_id, branch_id, warehouse_id)
    rows = await lots_at(db, tenant_id, product.id, variant_id, place)
    if not rows:
        return
    today, left = await business_today(db, tenant_id), _d(quantity)

    def take(batch: InventoryBatch, most: Decimal) -> Decimal:
        out = min(most, _d(batch.quantity_remaining))
        if out > 0:
            _move(db, batch, -out, kind, user_id=user_id, reason=reason, reference_type=reference_type, reference_id=reference_id)
        return max(out, Decimal(0))

    for batch in rows:
        if (expired_first and expired(batch, today)) or (purchase_order_id is not None and batch.purchase_order_id == purchase_order_id):
            left -= take(batch, left)
    over = sum((_d(b.quantity_remaining) for b in rows), Decimal(0)) - max(Decimal(0), await on_hand(db, tenant_id, product.id, variant_id, place))
    for batch in rows:
        if over <= 0:
            break
        over -= take(batch, over)


async def undo(db: AsyncSession, tenant_id: uuid.UUID, *, kind: str, reference_type: str, reference_id: uuid.UUID, as_kind: str, user_id: uuid.UUID | None,
               reason: str) -> None:
    """Puts back what one document took out of the batches (a supplier return or a transfer that was cancelled)."""
    from app.modules.manufacturing.models.quality import BatchEvent
    for event, batch in (await db.execute(select(BatchEvent, InventoryBatch).join(InventoryBatch, InventoryBatch.id == BatchEvent.batch_id).where(
            BatchEvent.tenant_id == tenant_id, BatchEvent.kind == kind, BatchEvent.reference_type == reference_type, BatchEvent.reference_id == reference_id,
            InventoryBatch.is_lot.is_(True)).with_for_update(of=InventoryBatch))).unique().all():
        _move(db, batch, abs(_d(event.quantity)), as_kind, user_id=user_id, reason=reason, reference_type=reference_type, reference_id=reference_id)


async def dispatch(db: AsyncSession, tenant_id: uuid.UUID, items: Sequence[tuple[uuid.UUID, uuid.UUID | None, Decimal]], *, from_warehouse: uuid.UUID,
                   to_warehouse: uuid.UUID, transfer_id: uuid.UUID, number: str, user_id: uuid.UUID | None) -> None:
    """A transfer to another branch takes its batches along: the ones that expire first, then stock with no batch, expired ones last.
    Called once the stock left the source warehouse. Between two warehouses of one branch nothing changes."""
    source, target = await place_of(db, tenant_id, None, from_warehouse), await place_of(db, tenant_id, None, to_warehouse)
    if source == target:
        return
    today = await business_today(db, tenant_id)
    for (product_id, variant_id), want in _summed(items).items():
        rows = await lots_at(db, tenant_id, product_id, variant_id, source)
        if not rows:
            continue
        held = sum((_d(b.quantity_remaining) for b in rows), Decimal(0))
        no_batch = max(Decimal(0), await on_hand(db, tenant_id, product_id, variant_id, source) + want - held)
        good, past = [b for b in rows if not expired(b, today)], [b for b in rows if expired(b, today)]
        for batch in [*good, None, *past]:
            if batch is None:
                want -= min(want, no_batch)
                continue
            take = min(want, _d(batch.quantity_remaining))
            if take > 0:
                _move(db, batch, -take, "transfer_out", user_id=user_id, reason=f"Sent on transfer {number}", reference_type="transfer", reference_id=transfer_id)
                want -= take


async def arrive(db: AsyncSession, tenant_id: uuid.UUID, items: Sequence[tuple[uuid.UUID, uuid.UUID | None, Decimal]], *, to_warehouse: uuid.UUID,
                 transfer_id: uuid.UUID, number: str, user_id: uuid.UUID | None) -> None:
    """The batches a transfer took out are added where it arrives (less what never arrived)."""
    from app.modules.manufacturing.models.quality import BatchEvent
    await db.flush()
    place = await place_of(db, tenant_id, None, to_warehouse)
    left = _summed(items)
    sent = (await db.execute(select(BatchEvent, InventoryBatch).join(InventoryBatch, InventoryBatch.id == BatchEvent.batch_id).where(
        BatchEvent.tenant_id == tenant_id, BatchEvent.kind == "transfer_out", BatchEvent.reference_type == "transfer", BatchEvent.reference_id == transfer_id)
        .order_by(InventoryBatch.expiry_date))).unique().all()
    for event, batch in sent:
        key = (batch.product_id, batch.variant_id)
        take = min(left.get(key, Decimal(0)), abs(_d(event.quantity)))
        if take <= 0:
            continue
        left[key] -= take
        await _add_at(db, batch, place.branch_id, take, "transfer_in", user_id=user_id, reason=f"Arrived on transfer {number}", reference_type="transfer",
                      reference_id=transfer_id)


def _summed(items: Sequence[tuple[uuid.UUID, uuid.UUID | None, Decimal]]) -> dict[tuple[uuid.UUID, uuid.UUID | None], Decimal]:
    out: dict[tuple[uuid.UUID, uuid.UUID | None], Decimal] = {}
    for product_id, variant_id, quantity in items:
        out[(product_id, variant_id)] = out.get((product_id, variant_id), Decimal(0)) + _d(quantity)
    return out


async def _add_at(db: AsyncSession, batch: InventoryBatch, branch_id: uuid.UUID | None, quantity: Decimal, kind: str, *, user_id: uuid.UUID | None,
                  reason: str, reference_type: str, reference_id: uuid.UUID | None) -> InventoryBatch:
    """Adds part of a batch to the same batch in another branch (its row there is made the first time)."""
    there = (await db.execute(select(InventoryBatch).where(
        InventoryBatch.tenant_id == batch.tenant_id, InventoryBatch.product_id == batch.product_id, InventoryBatch.is_lot.is_(True),
        InventoryBatch.variant_id.is_not_distinct_from(batch.variant_id), InventoryBatch.branch_id.is_not_distinct_from(branch_id),
        func.lower(InventoryBatch.batch_number) == batch.batch_number.lower()).with_for_update(of=InventoryBatch))).unique().scalar_one_or_none()
    if there is None:
        there = InventoryBatch(id=uuid.uuid4(), tenant_id=batch.tenant_id, product_id=batch.product_id, variant_id=batch.variant_id, branch_id=branch_id,
                               is_lot=True, batch_number=batch.batch_number, expiry_date=batch.expiry_date, manufactured_date=batch.manufactured_date,
                               quantity=0, quantity_remaining=0, qty_on_hold=0, qty_rejected=0, unit_cost=batch.unit_cost, status="released",
                               source=batch.source, supplier_id=batch.supplier_id, purchase_order_id=batch.purchase_order_id, parent_batch_id=batch.id)
        db.add(there)
        await db.flush()
    elif batch.expiry_date and (there.expiry_date is None or batch.expiry_date < there.expiry_date):
        there.expiry_date = batch.expiry_date  # two dates for one batch: the earlier one is the safe one
    there.quantity = _d(there.quantity) + quantity
    _move(db, there, quantity, kind, user_id=user_id, reason=reason, reference_type=reference_type, reference_id=reference_id)
    return there


async def move_all_to(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None) -> None:
    """Warehouses were just switched on and all the stock is in the first one: every batch is kept where that warehouse is."""
    rows = (await db.execute(select(InventoryBatch).where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.is_lot.is_(True),
                                                          InventoryBatch.branch_id.is_distinct_from(branch_id)))).unique().scalars().all()
    for batch in rows:
        twin = (await db.execute(select(InventoryBatch.id).where(
            InventoryBatch.tenant_id == tenant_id, InventoryBatch.product_id == batch.product_id, InventoryBatch.is_lot.is_(True),
            InventoryBatch.variant_id.is_not_distinct_from(batch.variant_id), InventoryBatch.branch_id.is_not_distinct_from(branch_id),
            func.lower(InventoryBatch.batch_number) == batch.batch_number.lower()))).scalar_one_or_none()
        if twin is None:
            batch.branch_id = branch_id
        elif _d(batch.quantity_remaining) > 0:
            quantity = _d(batch.quantity_remaining)
            _move(db, batch, -quantity, "transfer_out", user_id=None, reason="Warehouses switched on")
            await _add_at(db, batch, branch_id, quantity, "transfer_in", user_id=None, reason="Warehouses switched on", reference_type="warehouse", reference_id=None)
        await db.flush()


async def expired_stock(db: AsyncSession, tenant_id: uuid.UUID, place: Place, product_ids: Sequence[uuid.UUID]) -> dict[tuple[uuid.UUID, uuid.UUID | None], Decimal]:
    """{(product, variant): quantity past its expiry date} still in stock in this place: what the till must not offer."""
    if not product_ids or not await lots_on(db, tenant_id):
        return {}
    rows = (await db.execute(select(InventoryBatch.product_id, InventoryBatch.variant_id, func.sum(InventoryBatch.quantity_remaining)).join(
        Product, Product.id == InventoryBatch.product_id).where(
        InventoryBatch.tenant_id == tenant_id, InventoryBatch.is_lot.is_(True), InventoryBatch.quantity_remaining > 0, Product.tracks_expiry.is_(True),
        InventoryBatch.expiry_date < await business_today(db, tenant_id), InventoryBatch.product_id.in_(list(product_ids)), *_at(place))
        .group_by(InventoryBatch.product_id, InventoryBatch.variant_id))).all()
    return {(p, v): _d(q) for p, v, q in rows}


async def for_till(db: AsyncSession, user, product_ids: Sequence[uuid.UUID], branch_id: uuid.UUID | None) -> list[dict]:
    """The batches the till may sell of these products, in the order `sell` takes them, so the cashier takes the right box."""
    from app.modules.inventory.service.branch_stock import restricted_branches
    if user.tenant_id is None or not product_ids or not await lots_on(db, user.tenant_id):
        return []
    mine = restricted_branches(user)
    if mine is not None and branch_id not in mine:
        branch_id = user.branch_id
    place, today = await place_of(db, user.tenant_id, branch_id), await business_today(db, user.tenant_id)
    rows = (await db.execute(select(InventoryBatch.product_id, InventoryBatch.variant_id, InventoryBatch.batch_number, InventoryBatch.expiry_date, InventoryBatch.quantity_remaining)
        .join(Product, Product.id == InventoryBatch.product_id).where(
        InventoryBatch.tenant_id == user.tenant_id, InventoryBatch.is_lot.is_(True), InventoryBatch.quantity_remaining > 0, Product.tracks_expiry.is_(True),
        or_(InventoryBatch.expiry_date.is_(None), InventoryBatch.expiry_date >= today), InventoryBatch.product_id.in_(list(product_ids)), *_at(place))
        .order_by(InventoryBatch.expiry_date.asc().nulls_last(), InventoryBatch.received_at, InventoryBatch.id))).all()
    return [{"product_id": r.product_id, "variant_id": r.variant_id, "batch_number": r.batch_number, "expiry_date": r.expiry_date,
             "days_left": (r.expiry_date - today).days if r.expiry_date else None, "remaining": float(r.quantity_remaining)} for r in rows]


async def stop_tracking(db: AsyncSession, tenant_id: uuid.UUID, product: Product, user_id: uuid.UUID | None) -> None:
    """Batch and expiry was switched off for a product: its stock stays, no longer divided into batches. Refused while some is in
    quarantine, which must be decided first."""
    rows = (await db.execute(select(InventoryBatch).where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.product_id == product.id, InventoryBatch.is_lot.is_(True),
                                                          or_(InventoryBatch.quantity_remaining > 0, InventoryBatch.qty_on_hold > 0))
                             .with_for_update(of=InventoryBatch))).unique().scalars().all()
    if held := next((b for b in rows if _d(b.qty_on_hold) > 0), None):
        message = f"Batch {held.batch_number} of {product.name} is in quarantine. Return it to stock or dispose of it first."
        raise ConflictError(message, field_errors={"tracks_expiry": [message]})
    today = await business_today(db, tenant_id)
    if late := next((b for b in rows if expired(b, today)), None):
        message = f"Batch {late.batch_number} of {product.name} has expired and is still in stock. Quarantine it first."
        raise ConflictError(message, field_errors={"tracks_expiry": [message]})
    for batch in rows:
        _move(db, batch, -_d(batch.quantity_remaining), "untracked", user_id=user_id, reason="Batch and expiry switched off for this product")
