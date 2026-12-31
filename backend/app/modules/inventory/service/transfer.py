import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.core.period import DatePeriod
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.transfer import StockTransfer, StockTransferItem
from app.modules.inventory.models.variant import ProductVariant
from app.modules.inventory.repository import TransferRepository
from app.modules.inventory.schemas import (
    StockTransferCreate,
    StockTransferRead,
    StockTransferUpdate,
)


async def _transfer_to_read(obj: StockTransfer) -> StockTransferRead:
    read = StockTransferRead.model_validate(obj)
    read.from_branch_name = obj.from_branch.name if obj.from_branch else None
    read.to_branch_name = obj.to_branch.name if obj.to_branch else None
    read.from_warehouse_name = obj.from_warehouse.name if obj.from_warehouse else None
    read.to_warehouse_name = obj.to_warehouse.name if obj.to_warehouse else None
    read.created_by_name = obj.creator.full_name if obj.creator else None
    return read


async def list_transfers(
    db: AsyncSession, tenant_id: uuid.UUID, status: str | None = None, offset: int = 0, limit: int = 20, period: DatePeriod | None = None,
    branches: list[uuid.UUID] | None = None,
) -> list[StockTransferRead]:
    items = await TransferRepository(db).list_for_tenant(tenant_id, status, offset, limit, period, branches)
    return [await _transfer_to_read(t) for t in items]


async def count_transfers(db: AsyncSession, tenant_id: uuid.UUID, status: str | None = None, period: DatePeriod | None = None, branches: list[uuid.UUID] | None = None) -> int:
    return await TransferRepository(db).count_for_tenant(tenant_id, status, period, branches)


async def get_transfer(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> StockTransferRead:
    obj = await TransferRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Transfer not found")
    return await _transfer_to_read(obj)


async def create_transfer(
    db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, data: StockTransferCreate
) -> StockTransferRead:
    by_warehouse = bool(data.from_warehouse_id or data.to_warehouse_id)
    if by_warehouse:
        await _check_warehouses(db, tenant_id, data)
    # No branch means the main store, so "main store to main store" is the same place just like a branch to itself.
    elif data.from_branch_id == data.to_branch_id:
        raise ValidationError("Source and destination must be different places")
    if not data.items:
        raise ValidationError("A transfer needs at least one item")
    if by_warehouse:
        await _check_source_stock(db, tenant_id, data)
        from app.modules.inventory.models.warehouse import Warehouse
        # The branch fields follow the warehouses, so branch lists, reports and older screens see the transfer too.
        data.from_branch_id = (await db.get(Warehouse, data.from_warehouse_id)).branch_id
        data.to_branch_id = (await db.get(Warehouse, data.to_warehouse_id)).branch_id
    repo = TransferRepository(db)
    transfer = StockTransfer(
        tenant_id=tenant_id,
        transfer_number=await repo.next_transfer_number(tenant_id),
        from_branch_id=data.from_branch_id,
        to_branch_id=data.to_branch_id,
        from_warehouse_id=data.from_warehouse_id,
        to_warehouse_id=data.to_warehouse_id,
        status="pending",
        notes=data.notes,
        created_by=user_id,
    )
    transfer = await repo.save(transfer)

    for item_data in data.items:
        await _validate_transfer_item(db, tenant_id, item_data.product_id, item_data.variant_id)
        db.add(StockTransferItem(
            transfer_id=transfer.id,
            product_id=item_data.product_id,
            variant_id=item_data.variant_id,
            product_name=item_data.product_name,
            sku=item_data.sku,
            variant_attributes=item_data.variant_attributes,
            quantity=item_data.quantity,
        ))

    from app.modules.notifications.engine import publish
    await publish(db, tenant_id, "transfer.requested", title=f"Stock transfer {transfer.transfer_number} requested",
                  body=f"{len(data.items)} {'item' if len(data.items) == 1 else 'items'} to move between branches", dedupe=f"transfer:{transfer.id}:requested",
                  link=f"/inventory/transfers?transfer={transfer.id}", branch_ids=[transfer.from_branch_id, transfer.to_branch_id],
                  reference=transfer.transfer_number, actor=user_id)
    await db.commit()
    return await _transfer_to_read(await repo.get_by_id_for_tenant(tenant_id, transfer.id))


async def _check_warehouses(db: AsyncSession, tenant_id: uuid.UUID, data: StockTransferCreate) -> None:
    from app.modules.inventory.models.warehouse import Warehouse
    if not (data.from_warehouse_id and data.to_warehouse_id):
        raise ValidationError("Choose both the warehouse the stock leaves and the one it goes to")
    if data.from_warehouse_id == data.to_warehouse_id:
        raise ValidationError("Source and destination must be different warehouses")
    for wid in (data.from_warehouse_id, data.to_warehouse_id):
        w = await db.get(Warehouse, wid)
        if w is None or w.tenant_id != tenant_id or not w.is_active:
            raise ValidationError("Choose active warehouses of this business")


async def _check_source_stock(db: AsyncSession, tenant_id: uuid.UUID, data: StockTransferCreate) -> None:
    """A transfer can't ask for more than its source warehouse holds. Checked again at dispatch, as stock can change in between."""
    from decimal import Decimal

    from app.modules.inventory.service.branch_stock import stock_in
    have = await stock_in(db, tenant_id, {data.from_warehouse_id})
    wanted: dict[tuple, Decimal] = {}
    for item in data.items:
        key = (item.product_id, item.variant_id)
        wanted[key] = wanted.get(key, Decimal(0)) + Decimal(str(item.quantity))
        if wanted[key] > have.get(key, Decimal(0)):
            raise ValidationError(f"Not enough '{item.product_name}' in the source warehouse (on hand {float(have.get(key, 0)):g}, requested {float(wanted[key]):g})")


async def _ledger(db: AsyncSession, tenant_id: uuid.UUID, obj: StockTransfer, user_id: uuid.UUID | None, *, dispatch: bool, receive: bool, undo: bool = False) -> None:
    """Moves a warehouse transfer's quantities in the stock ledger. The business total never changes; in between, the stock is on the way."""
    from app.modules.inventory.service import lots
    from app.modules.inventory.service.stock_ledger import move_between
    about = {"transfer_id": obj.id, "number": obj.transfer_number, "user_id": user_id}
    items = [(i.product_id, i.variant_id, i.product_name, i.quantity) for i in obj.items if i.product_id]
    if undo:  # cancelled in transit: the stock goes back where it came from
        await move_between(db, tenant_id, items, source=None, destination=obj.from_warehouse_id, reference_type="transfer", reference_id=obj.id,
                           reference_number=f"{obj.transfer_number} (cancelled)", user_id=user_id)
        await lots.undo(db, tenant_id, kind="transfer_out", reference_type="transfer", reference_id=obj.id, as_kind="transfer_undone", user_id=user_id,
                        reason=f"Transfer {obj.transfer_number} cancelled")
        return
    if dispatch:
        await move_between(db, tenant_id, items, source=obj.from_warehouse_id, destination=None, reference_type="transfer", reference_id=obj.id,
                           reference_number=obj.transfer_number, user_id=user_id)
        await lots.dispatch(db, tenant_id, [(p, v, Decimal(str(q))) for p, v, _, q in items], from_warehouse=obj.from_warehouse_id,
                            to_warehouse=obj.to_warehouse_id, **about)
        obj.dispatched_at = datetime.now(UTC)
    if receive:
        arrived = [(p, v, n, i.received_qty if i.received_qty is not None else q) for (p, v, n, q), i in zip(items, [i for i in obj.items if i.product_id], strict=True)]
        await move_between(db, tenant_id, [a for a in arrived if Decimal(str(a[3])) > 0], source=None, destination=obj.to_warehouse_id,
                           reference_type="transfer", reference_id=obj.id, reference_number=obj.transfer_number, user_id=user_id)
        await lots.arrive(db, tenant_id, [(p, v, Decimal(str(q))) for p, v, _, q in arrived], to_warehouse=obj.to_warehouse_id, **about)


async def _validate_transfer_item(db: AsyncSession, tenant_id: uuid.UUID, product_id, variant_id) -> None:
    if variant_id:
        variant = await db.get(ProductVariant, variant_id)
        if variant is None:
            raise ValidationError(f"Variant '{variant_id}' not found")
        product = await db.get(Product, variant.product_id)
        if product is None or product.tenant_id != tenant_id:
            raise ValidationError("Variant not found in this tenant")
    elif product_id:
        product = await db.get(Product, product_id)
        if product is None or product.tenant_id != tenant_id:
            raise ValidationError(f"Product '{product_id}' not found in this tenant")


async def update_transfer(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, user_id: uuid.UUID, data: StockTransferUpdate
) -> StockTransferRead:
    # One change at a time: a second click (or a second person) waits, then sees the new status, so stock never moves twice.
    await db.execute(select(StockTransfer.id).where(StockTransfer.id == id, StockTransfer.tenant_id == tenant_id).with_for_update())
    obj = await TransferRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Transfer not found")
    if obj.status in ("completed", "cancelled"):
        raise ValidationError("A completed or cancelled transfer cannot be updated")
    if data.status is not None:
        if data.status not in ("pending", "in_transit", "completed", "cancelled"):
            raise ValidationError("Invalid transfer status")
        if data.status == "completed":
            _set_received(obj, data)
        elif data.received:
            raise ValidationError("Received quantities are recorded when the transfer is received")
        by_warehouse = bool(obj.from_warehouse_id and obj.to_warehouse_id)
        if by_warehouse and data.status != obj.status:
            if data.status == "in_transit" and obj.status == "pending":
                await _ledger(db, tenant_id, obj, user_id, dispatch=True, receive=False)
            elif data.status == "completed":
                await _ledger(db, tenant_id, obj, user_id, dispatch=obj.status == "pending", receive=True)
            elif data.status == "cancelled" and obj.status == "in_transit":
                await _ledger(db, tenant_id, obj, user_id, dispatch=False, receive=False, undo=True)
            elif data.status == "pending":
                raise ValidationError("A transfer cannot go back to pending once it has moved")
        if data.status == "completed" and obj.status != "completed":
            await _apply_stock_movement(db, tenant_id, obj)
            await _reconcile_received(db, tenant_id, obj, user_id, data, by_warehouse)
            from app.modules.approvals.models import ApprovalRequest
            from app.modules.approvals.service import mark_executed
            approved = (await db.execute(select(ApprovalRequest).where(ApprovalRequest.tenant_id == tenant_id, ApprovalRequest.kind == "stock_transfer",
                                                                       ApprovalRequest.subject_id == obj.id, ApprovalRequest.status == "approved"))).scalars().first()
            await mark_executed(db, tenant_id, approved, obj.transfer_number)
        obj.status = data.status
        obj.completed_at = datetime.now(UTC) if data.status == "completed" else None
        if data.status != "pending":
            from app.modules.notifications.engine import publish
            word = {"in_transit": "dispatched", "completed": "received", "cancelled": "cancelled"}[data.status]
            await publish(db, tenant_id, "transfer.updated", title=f"Stock transfer {obj.transfer_number} {word}", body=f"The transfer was {word}.",
                          dedupe=f"transfer:{obj.id}:{data.status}", link=f"/inventory/transfers?transfer={obj.id}",
                          branch_ids=[obj.from_branch_id, obj.to_branch_id], reference=obj.transfer_number, actor=user_id,
                          severity="warning" if data.status == "cancelled" else None)
    if data.notes is not None:
        obj.notes = data.notes
    obj = await TransferRepository(db).save(obj)
    await db.commit()
    return await _transfer_to_read(await TransferRepository(db).get_by_id_for_tenant(tenant_id, id))


def _set_received(obj: StockTransfer, data: StockTransferUpdate) -> None:
    """Sent vs received: every line's received quantity (all of it when not given). Any difference needs a reason."""
    given = {line.item_id: line.received_qty for line in (data.received or [])}
    if set(given) - {i.id for i in obj.items}:
        raise ValidationError("A received line doesn't belong to this transfer")
    short = False
    for item in obj.items:
        qty = Decimal(str(given.get(item.id, item.quantity)))
        if qty < 0 or qty > Decimal(str(item.quantity)):
            raise ValidationError(f"Received quantity of '{item.product_name}' must be between 0 and {float(item.quantity):g}")
        item.received_qty = qty
        if qty < Decimal(str(item.quantity)):
            short = True
            item.discrepancy_reason = (data.discrepancy_reason or "").strip()[:500] or None
    if short and not (data.discrepancy_reason or "").strip():
        raise ValidationError("Less arrived than was sent: give the reason for the difference")


async def _reconcile_received(db: AsyncSession, tenant_id: uuid.UUID, obj: StockTransfer, user_id, data: StockTransferUpdate, by_warehouse: bool) -> None:
    """What was sent but never arrived leaves the books: the business's stock goes down by the shortfall (it was in transit, in no
    warehouse) and its value is written off, once per transfer, with the documented reason."""
    from app.core.stock_context import set_reason
    from app.modules.accounting.service.transaction import create_stock_adjustment_transaction
    loss = Decimal(0)
    for item in obj.items:
        missing = Decimal(str(item.quantity)) - Decimal(str(item.received_qty if item.received_qty is not None else item.quantity))
        if missing <= 0 or item.product_id is None:
            continue
        target = await db.get(ProductVariant, item.variant_id) if item.variant_id else await db.get(Product, item.product_id)
        product = await db.get(Product, item.product_id)
        await db.flush()
        set_reason("transit_loss" if by_warehouse else "adjustment", reference_type="transfer", reference_id=obj.id,
                   reference_number=obj.transfer_number, note=f"Not received: {item.discrepancy_reason}"[:200])
        target.stock = Decimal(str(target.stock)) - missing
        await db.flush()
        loss += missing * Decimal(str((getattr(target, "cost", None) or product.cost) or 0))
    if loss > 0:
        await create_stock_adjustment_transaction(db, tenant_id, user_id, -loss.quantize(Decimal("0.01")),
                                                  f"Transfer {obj.transfer_number}: not received ({data.discrepancy_reason})"[:500], f"trf-loss:{obj.id}")


async def delete_transfer(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> None:
    obj = await TransferRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Transfer not found")
    if obj.status in ("in_transit", "completed"):
        raise ValidationError("Only pending transfers can be deleted")
    await TransferRepository(db).delete(obj)
    await db.commit()


async def _apply_stock_movement(
    db: AsyncSession, tenant_id: uuid.UUID, transfer: StockTransfer
) -> None:
    """Check a transfer can be completed. Stock is a single quantity on the product/variant, so a transfer between places changes
    where stock is, not how much there is: the only rule is that the business holds enough of each item to move it.
    """
    # Validate all items have enough stock first
    for item in transfer.items:
        if item.variant_id:
            variant = await db.get(ProductVariant, item.variant_id)
            if variant and float(variant.stock) < float(item.quantity):
                raise ValidationError(
                    f"Not enough stock for '{item.product_name}' "
                    f"(available: {float(variant.stock)}, requested: {float(item.quantity)})"
                )
        elif item.product_id:
            product = await db.get(Product, item.product_id)
            if product and product.tenant_id == tenant_id and float(product.stock) < float(item.quantity):
                raise ValidationError(
                    f"Not enough stock for '{item.product_name}' "
                    f"(available: {float(product.stock)}, requested: {float(item.quantity)})"
                )
    # Nothing is subtracted: stock is one quantity for the whole business, so moving it between branches (or to and from the
    # main store) leaves the total unchanged. Completing a transfer used to take the quantity off that total and put it nowhere.
