"""Material reservations: what approved work orders hold, and (for a business with "Hold reserved materials" on) the guard that stops
anything else taking it.

Approval reserves each material once (one active row per order and material, enforced by a unique index). A reservation ends when the
order consumes it (completion or issue), is cancelled or closed, is released by a supervisor with a reason, or passes its expiry.

The binding guard sits on the database flush, which every stock change goes through (POS and invoice sales, adjustments, counts, returns
to suppliers...), so no path can skip it: a stock-out that would leave a material below what work orders hold is refused. The work
order's own consumption ("production") is exempt. Transfers don't change the business total, so they are checked where they take stock
out of a warehouse (`check_transfer`): a transfer can't take what work orders of that warehouse's branch hold.

Businesses without the switch keep the old behaviour exactly: reservations only count between work orders, at approval.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import event, func, inspect, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core import stock_context
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.production_order import ProductionOrder
from app.modules.manufacturing.models.quality import MaterialReservation
from app.modules.tenants.models import Tenant

ZERO = Decimal(0)
EXEMPT = frozenset({"production"})  # the work order's own material issue / consumption


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _n(value) -> str:
    return f"{float(value or 0):g}"


def _live(now: datetime):
    return (MaterialReservation.status == "active", or_(MaterialReservation.expires_at.is_(None), MaterialReservation.expires_at > now))


def _binding_sync(session: Session, tenant_id: uuid.UUID, cache: dict) -> bool:
    if tenant_id not in cache:
        features = session.execute(select(Tenant.features).where(Tenant.id == tenant_id)).scalar_one_or_none() or {}
        cache[tenant_id] = bool(((features or {}).get("manufacturing_settings") or {}).get("reservations_binding"))
    return cache[tenant_id]


def guard(session: Session, flush_context, instances) -> None:
    """Refuse a stock-out that would eat into reserved materials (businesses with binding reservations only)."""
    reason = stock_context.current_reason.get()
    if reason is not None and reason.movement_type in EXEMPT:
        return
    cache: dict = {}
    now = datetime.now(UTC)
    for obj in list(session.dirty):
        if not isinstance(obj, Product):
            continue
        hist = inspect(obj).attrs.stock.history
        if not hist.has_changes() or not hist.deleted:
            continue
        before, after = _d(hist.deleted[0]), _d(hist.added[0])
        if after >= before or not _binding_sync(session, obj.tenant_id, cache):
            continue
        held = _d(session.execute(select(func.coalesce(func.sum(MaterialReservation.quantity), 0)).where(
            MaterialReservation.tenant_id == obj.tenant_id, MaterialReservation.product_id == obj.id, *_live(now))).scalar_one())
        if held > 0 and after < held:
            free = max(before - held, ZERO)
            raise ValidationError(f"'{obj.name}' is reserved for work orders: {_n(held)} held, {_n(free)} free to use, {_n(before - after)} asked for. "
                                  "Release the reservation (Manufacturing › Reservations) or wait for the work order.")


_installed = False


def install() -> None:
    """Runs before the stock ledger hook (insert=True), which clears the movement reason this guard reads."""
    global _installed
    if not _installed:
        event.listen(Session, "before_flush", guard, insert=True)
        _installed = True


async def binding(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    from app.modules.manufacturing.service.settings import is_on
    return await is_on(db, tenant_id, "reservations_binding")


async def check_transfer(db: AsyncSession, tenant_id: uuid.UUID, warehouse_id: uuid.UUID, wanted: dict[uuid.UUID, Decimal], names: dict[uuid.UUID, str]) -> None:
    """A transfer may not take what work orders using the source warehouse hold there."""
    if not wanted or not await binding(db, tenant_id):
        return
    from app.modules.inventory.service.stock_ledger import balances
    from app.modules.manufacturing.service.stock_place import order_warehouse
    rows = (await db.execute(select(MaterialReservation.product_id, MaterialReservation.quantity, ProductionOrder.branch_id,
                                    ProductionOrder.production_warehouse_id)
                             .join(ProductionOrder, ProductionOrder.id == MaterialReservation.production_order_id)
                             .where(MaterialReservation.tenant_id == tenant_id, MaterialReservation.product_id.in_(set(wanted)),
                                    *_live(datetime.now(UTC))))).all()
    place: dict[uuid.UUID | None, uuid.UUID | None] = {}
    held: dict[uuid.UUID, Decimal] = {}
    for product_id, quantity, order_branch, chosen in rows:
        if chosen is not None:  # the order uses a warehouse chosen for it
            if chosen == warehouse_id:
                held[product_id] = held.get(product_id, ZERO) + _d(quantity)
            continue
        if order_branch not in place:
            try:
                place[order_branch] = await order_warehouse(db, tenant_id, order_branch)
            except ValidationError:
                place[order_branch] = None
        if place[order_branch] == warehouse_id:
            held[product_id] = held.get(product_id, ZERO) + _d(quantity)
    have = await balances(db, tenant_id, warehouse_id)
    for product_id, quantity in wanted.items():
        h = held.get(product_id, ZERO)
        on_hand = have.get((warehouse_id, product_id, None), ZERO)
        if h > 0 and on_hand - quantity < h:
            raise ValidationError(f"'{names.get(product_id, 'A material')}' is reserved for work orders in this warehouse: {_n(h)} held, "
                                  f"{_n(max(on_hand - h, ZERO))} free to transfer, {_n(quantity)} asked for.")


# ── Reading and managing reservations ────────────────────────────────────────

async def expire_due(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """Mark reservations past their expiry as released (they already stopped counting the moment they expired)."""
    now = datetime.now(UTC)
    due = (await db.execute(select(MaterialReservation).where(MaterialReservation.tenant_id == tenant_id, MaterialReservation.status == "active",
                                                              MaterialReservation.expires_at.is_not(None), MaterialReservation.expires_at <= now)
                            .with_for_update(skip_locked=True))).scalars().all()
    for r in due:
        r.status, r.released_at = "released", now
    return len(due)


async def summary(db: AsyncSession, tenant_id: uuid.UUID, *, branch_id: uuid.UUID | None = None, product_id: uuid.UUID | None = None,
                  offset: int = 0, limit: int = 50) -> dict:
    """Per material: on hand, held by work orders, free; and the active reservations behind it."""
    await expire_due(db, tenant_id)
    now = datetime.now(UTC)
    stmt = (select(MaterialReservation, ProductionOrder.order_number, ProductionOrder.branch_id, ProductionOrder.status, Product.name, Product.stock)
            .join(ProductionOrder, ProductionOrder.id == MaterialReservation.production_order_id)
            .join(Product, Product.id == MaterialReservation.product_id)
            .where(MaterialReservation.tenant_id == tenant_id, *_live(now)))
    if branch_id is not None:
        stmt = stmt.where(ProductionOrder.branch_id == branch_id)
    if product_id is not None:
        stmt = stmt.where(MaterialReservation.product_id == product_id)
    rows = (await db.execute(stmt.order_by(Product.name, MaterialReservation.created_at))).all()
    materials: dict[uuid.UUID, dict] = {}
    for r, number, branch, status, name, stock in rows:
        m = materials.setdefault(r.product_id, {"product_id": r.product_id, "name": name, "on_hand": _d(stock), "reserved": ZERO, "reservations": []})
        m["reserved"] += _d(r.quantity)
        m["reservations"].append({"id": r.id, "production_order_id": r.production_order_id, "order_number": number, "order_status": status,
                                  "branch_id": branch, "quantity": _d(r.quantity), "created_at": r.created_at, "expires_at": r.expires_at})
    items = sorted(materials.values(), key=lambda m: m["name"] or "")
    for m in items:
        m["free"] = m["on_hand"] - m["reserved"]
        m["short"] = m["free"] < 0
    return {"items": items[offset:offset + limit], "total": len(items), "binding": await binding(db, tenant_id)}


async def _order_reservations(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> tuple[ProductionOrder, list[MaterialReservation]]:
    order = (await db.execute(select(ProductionOrder).where(ProductionOrder.id == order_id, ProductionOrder.tenant_id == tenant_id)
                              .with_for_update(of=ProductionOrder))).unique().scalar_one_or_none()
    if order is None:
        raise NotFoundError("Production order not found")
    rows = (await db.execute(select(MaterialReservation).where(MaterialReservation.production_order_id == order_id,
                                                               MaterialReservation.status == "active").with_for_update())).scalars().all()
    return order, list(rows)


async def release_order(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, actor, reason: str) -> int:
    """A supervisor frees an approved order's materials (the order stays approved; it will need them again to complete)."""
    if not (reason or "").strip():
        raise ValidationError("Say why the reserved materials are released")
    order, rows = await _order_reservations(db, tenant_id, order_id)
    if not rows:
        raise ConflictError("This work order holds no materials")
    now = datetime.now(UTC)
    for r in rows:
        r.status, r.released_at = "released", now
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=tenant_id, actor_user_id=actor.id, actor_name=None, action="work_order.release_reservations",
                       entity_type="production_order", entity_id=str(order.id), summary=f"{order.order_number}: reserved materials released: {reason.strip()}",
                       changes={str(r.product_id): str(r.quantity) for r in rows})
    return len(rows)


async def set_expiry(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, expires_at: datetime | None, actor) -> int:
    """When an order's reservations lapse on their own (None: they last until the order ends)."""
    if expires_at is not None and expires_at <= datetime.now(UTC):
        raise ValidationError("Choose an expiry in the future")
    order, rows = await _order_reservations(db, tenant_id, order_id)
    if not rows:
        raise ConflictError("This work order holds no materials")
    for r in rows:
        r.expires_at = expires_at
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=tenant_id, actor_user_id=actor.id, actor_name=None, action="work_order.reservation_expiry",
                       entity_type="production_order", entity_id=str(order.id),
                       summary=f"{order.order_number}: reservations {'expire ' + expires_at.isoformat() if expires_at else 'no longer expire'}")
    return len(rows)


async def draw_down(db: AsyncSession, order_id: uuid.UUID, product_id: uuid.UUID, quantity: Decimal) -> None:
    """Material issued to the order leaves its reservation (it is no longer free stock to protect)."""
    row = (await db.execute(select(MaterialReservation).where(MaterialReservation.production_order_id == order_id, MaterialReservation.product_id == product_id,
                                                              MaterialReservation.status == "active").with_for_update())).scalar_one_or_none()
    if row is None:
        return
    left = _d(row.quantity) - _d(quantity)
    if left <= 0:
        row.quantity, row.status, row.released_at = ZERO, "consumed", datetime.now(UTC)
    else:
        row.quantity = left
