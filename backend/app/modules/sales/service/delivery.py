"""Delivery and proof of delivery (see models.delivery). Every rule is enforced here, whatever the caller."""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.sales.models.delivery import EXCEPTION_TYPES, Delivery, DeliveryLine

ALL_DELIVERIES = "deliveries:approve"  # dispatchers and managers see every delivery; a driver only the ones assigned to them


def sees_all(user) -> bool:
    from app.core.sod import is_owner
    return is_owner(user) or ALL_DELIVERIES in (getattr(user, "permissions_names", None) or [])


async def _get(db: AsyncSession, user, delivery_id: uuid.UUID, lock: bool = False) -> Delivery:
    stmt = select(Delivery).where(Delivery.id == delivery_id, Delivery.tenant_id == user.tenant_id).execution_options(populate_existing=True)
    if lock:
        stmt = stmt.with_for_update(of=Delivery)
    delivery = (await db.execute(stmt)).unique().scalar_one_or_none()
    if delivery is None or (not sees_all(user) and delivery.driver_id != user.id):
        raise NotFoundError("Delivery not found")
    return delivery


async def list_deliveries(db: AsyncSession, user, *, status: str | None, branches: list[uuid.UUID] | None, offset: int, limit: int) -> tuple[list[Delivery], int]:
    where = [Delivery.tenant_id == user.tenant_id]
    if not sees_all(user):
        where.append(Delivery.driver_id == user.id)
    if status:
        where.append(Delivery.status == status)
    if branches is not None:
        where.append(Delivery.branch_id.in_(branches))
    total = (await db.execute(select(func.count()).select_from(Delivery).where(*where))).scalar_one()
    rows = (await db.execute(select(Delivery).where(*where).order_by(Delivery.created_at.desc()).offset(offset).limit(limit))).unique().scalars().all()
    return list(rows), total


async def _next_number(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    top = (await db.execute(select(func.max(cast(func.substring(Delivery.delivery_number, 5), Integer))).where(Delivery.tenant_id == tenant_id))).scalar_one()
    return f"DLV-{(top or 0) + 1:05d}"


async def create_delivery(db: AsyncSession, user, order_id: uuid.UUID, *, vehicle: str | None = None, driver_id: uuid.UUID | None = None,
                          route: str | None = None, notes: str | None = None) -> Delivery:
    """Plan the delivery of a completed sale: the stock is already out (reserved for this customer) and each line carries the batches the
    sale drew on."""
    from app.modules.inventory.models.batch import InventoryBatch
    from app.modules.manufacturing.models.quality import BatchAllocation
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    from app.modules.sales.service.containers import returnable_asset
    order = await db.get(Order, order_id)
    if order is None or order.tenant_id != user.tenant_id:
        raise NotFoundError("Order not found")
    if order.status != "Completed":
        raise ValidationError("Deliver a completed sale: completing it takes the stock out for this customer")
    if (await db.execute(select(Delivery.id).where(Delivery.order_id == order.id, Delivery.status.not_in(("cancelled",))).limit(1))).first():
        raise ConflictError("This sale already has a delivery")
    delivery = Delivery(tenant_id=user.tenant_id, delivery_number=await _next_number(db, user.tenant_id), branch_id=order.branch_id, order_id=order.id,
                        customer_id=order.customer_id, vehicle=vehicle, driver_id=driver_id, route=route, notes=notes, created_by=user.id)
    db.add(delivery)
    await db.flush()
    for item in (await db.execute(select(OrderItem).where(OrderItem.order_id == order.id))).scalars().all():
        returnable = await returnable_asset(db, user.tenant_id, item.product_id) is not None
        containers = int(item.quantity) if returnable else 0
        allocations = (await db.execute(select(BatchAllocation, InventoryBatch.batch_number).join(InventoryBatch, InventoryBatch.id == BatchAllocation.batch_id)
                                        .where(BatchAllocation.order_item_id == item.id, BatchAllocation.kind == "sale"))).all()
        if allocations:
            for allocation, number in allocations:
                qty = Decimal(str(allocation.quantity)) - Decimal(str(allocation.reversed_qty))
                db.add(DeliveryLine(delivery_id=delivery.id, order_item_id=item.id, product_id=item.product_id, product_name=item.product_name,
                                    batch_id=allocation.batch_id, batch_number=number, quantity=qty,
                                    containers=int(qty) if returnable else 0))
        else:
            db.add(DeliveryLine(delivery_id=delivery.id, order_item_id=item.id, product_id=item.product_id, product_name=item.product_name,
                                quantity=item.quantity, containers=containers))
    await db.flush()
    return await _get(db, user, delivery.id)


async def load(db: AsyncSession, user, delivery_id: uuid.UUID) -> Delivery:
    delivery = await _get(db, user, delivery_id, lock=True)
    if delivery.status != "planned":
        raise ConflictError(f"A {delivery.status} delivery can't be loaded")
    delivery.status, delivery.loaded_at = "loaded", datetime.now(UTC)
    return delivery


async def dispatch(db: AsyncSession, user, delivery_id: uuid.UUID, *, vehicle: str | None, driver_id: uuid.UUID | None, route: str | None,
                   delivery_note: str | None) -> Delivery:
    delivery = await _get(db, user, delivery_id, lock=True)
    if delivery.status != "loaded":
        raise ConflictError("Load the delivery before dispatching it")
    delivery.vehicle, delivery.driver_id = vehicle or delivery.vehicle, driver_id or delivery.driver_id
    delivery.route, delivery.delivery_note = route or delivery.route, delivery_note or delivery.delivery_note
    if not (delivery.vehicle and delivery.driver_id and delivery.delivery_note):
        raise ValidationError("A dispatch needs the vehicle, the driver and the delivery note number")
    delivery.status, delivery.dispatched_at = "dispatched", datetime.now(UTC)
    return delivery


async def record_delivery(db: AsyncSession, user, delivery_id: uuid.UUID, *, delivered: dict[uuid.UUID, Decimal], received_by: str | None,
                          signature_url: str | None, photo_url: str | None, exception_type: str | None = None,
                          exception_reason: str | None = None, empties_collected: int = 0, payment_collected: Decimal | float = 0) -> Delivery:
    """At the customer: quantities delivered and the proof (who received it, signature or photo). Anything short of what was loaded is an
    exception with its type and reason, which someone else must authorise before the delivery can be closed. Empties collected go to the
    container ledger, waiting for inspection."""
    from app.modules.sales.models.order import Order
    from app.modules.sales.service import containers
    delivery = await _get(db, user, delivery_id, lock=True)
    if delivery.status != "dispatched":
        raise ConflictError("Only a dispatched delivery can be delivered")
    short = False
    for line in delivery.lines:
        qty = Decimal(str(delivered.get(line.id, line.quantity)))
        if qty < 0 or qty > Decimal(str(line.quantity)):
            raise ValidationError(f"Delivered quantity of {line.product_name} must be between 0 and {float(line.quantity):g}")
        line.delivered_qty = qty
        short = short or qty < Decimal(str(line.quantity))
    if exception_type is not None and exception_type not in EXCEPTION_TYPES:
        raise ValidationError("An exception is short, refused, damaged or failed")
    if short and exception_type is None:
        raise ValidationError("Less was delivered than loaded: record the exception (short, refused, damaged or failed) and its reason")
    if exception_type is not None and not (exception_reason or "").strip():
        raise ValidationError("Give the reason for the delivery exception")
    if exception_type is None and not (received_by and (signature_url or photo_url)):
        raise ValidationError("Proof of delivery needs who received it and a signature or photo")
    delivery.pod_received_by, delivery.pod_signature_url, delivery.pod_photo_url = received_by, signature_url, photo_url
    delivery.exception_type, delivery.exception_reason = exception_type, (exception_reason or "").strip() or None
    delivery.exception_by = user.id if exception_type else None
    delivery.status, delivery.delivered_at = ("exception" if exception_type else "delivered"), datetime.now(UTC)
    delivery.empties_collected, delivery.payment_collected = int(empties_collected or 0), Decimal(str(payment_collected or 0))
    order = await db.get(Order, delivery.order_id)
    if empties_collected:
        await containers.record_entry(db, user.tenant_id, user.id, kind="empty_returned", customer_id=delivery.customer_id,
                                      asset_type=await _asset_type(db, user.tenant_id, delivery), quantity=int(empties_collected),
                                      branch_id=order.branch_id if order else None, reason=f"Collected on {delivery.delivery_number}")
    return delivery


async def _asset_type(db: AsyncSession, tenant_id: uuid.UUID, delivery: Delivery) -> str:
    from app.modules.sales.service.containers import returnable_asset
    for line in delivery.lines:
        if (asset := await returnable_asset(db, tenant_id, line.product_id)) is not None:
            return asset
    raise ValidationError("This delivery carries no returnable containers")


async def authorise_exception(db: AsyncSession, user, delivery_id: uuid.UUID) -> Delivery:
    """A short, refused, damaged or failed delivery is authorised by someone with deliveries:approve, never the person who reported it."""
    from app.core.sod import is_owner
    delivery = await _get(db, user, delivery_id, lock=True)
    if delivery.status != "exception":
        raise ConflictError("Only a delivery with an exception needs authorising")
    if not sees_all(user):
        raise ForbiddenError("Permission required: deliveries:approve")
    if delivery.exception_by == user.id and not is_owner(user):
        raise ForbiddenError("Segregation of duties: the person who reported the exception can't authorise it")
    delivery.exception_approved_by = user.id
    return delivery


async def close(db: AsyncSession, user, delivery_id: uuid.UUID) -> Delivery:
    """Close a delivery: only with proof of delivery or an authorised exception. The containers that reached the customer go to their
    container ledger."""
    from app.modules.sales.models.order import Order
    from app.modules.sales.service import containers
    delivery = await _get(db, user, delivery_id, lock=True)
    if delivery.status == "delivered":
        if not (delivery.pod_received_by and (delivery.pod_signature_url or delivery.pod_photo_url)):
            raise ValidationError("A delivery can't be closed without proof of delivery")
    elif delivery.status == "exception":
        if delivery.exception_approved_by is None:
            raise ValidationError("The delivery exception must be authorised before the delivery is closed")
    else:
        raise ConflictError(f"A {delivery.status} delivery can't be closed")
    order = await db.get(Order, delivery.order_id)
    delivered: dict[uuid.UUID, Decimal] = {}
    for line in delivery.lines:
        if line.order_item_id and line.containers:
            delivered[line.order_item_id] = delivered.get(line.order_item_id, Decimal(0)) + Decimal(str(line.delivered_qty or 0))
    if delivered:
        await containers.record_sale(db, user.tenant_id, order, user.id, delivery_id=delivery.id, quantities=delivered)
    delivery.status, delivery.closed_at = "closed", datetime.now(UTC)
    return delivery


async def cancel(db: AsyncSession, user, delivery_id: uuid.UUID, reason: str) -> Delivery:
    delivery = await _get(db, user, delivery_id, lock=True)
    if delivery.status not in ("planned", "loaded"):
        raise ConflictError("Only a delivery not yet dispatched can be cancelled; record an exception instead")
    if not (reason or "").strip():
        raise ValidationError("Say why the delivery is cancelled")
    delivery.status, delivery.notes = "cancelled", f"{delivery.notes or ''}\nCancelled: {reason.strip()}".strip()
    return delivery
