import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.period import DatePeriod
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.repository.batch import BatchRepository
from app.modules.inventory.schemas.batch import BatchCreate, BatchRead, BatchUpdate, LotInput


def _to_read(obj: InventoryBatch) -> BatchRead:
    r = BatchRead.model_validate(obj)
    r.product_name = obj.product.name if obj.product else None
    r.supplier_name = obj.supplier.name if obj.supplier else None
    if obj.expiry_date:
        r.days_to_expiry = (obj.expiry_date - date.today()).days
    return r


async def _with_use(db: AsyncSession, tenant_id: uuid.UUID, reads: list[BatchRead]) -> list[BatchRead]:
    from sqlalchemy import select, union

    from app.modules.manufacturing.models.quality import BatchAllocation, BatchEvent, QualityCheck
    ids = [r.id for r in reads]
    if ids:
        used = set((await db.execute(union(*(select(m.batch_id).where(m.tenant_id == tenant_id, m.batch_id.in_(ids))
                                             for m in (BatchEvent, BatchAllocation, QualityCheck))))).scalars().all())
        for r in reads:
            r.in_use = r.id in used
    return reads


async def list_batches(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID | None,
                       expiring_in_days: int | None, offset: int, limit: int, period: DatePeriod | None = None) -> list[BatchRead]:
    items = await BatchRepository(db).list_for_tenant(tenant_id, product_id, expiring_in_days, offset, limit, period)
    return await _with_use(db, tenant_id, [_to_read(i) for i in items])


async def count_batches(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID | None,
                        expiring_in_days: int | None, period: DatePeriod | None = None) -> int:
    return await BatchRepository(db).count_for_tenant(tenant_id, product_id, expiring_in_days, period)


async def get_batch(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> BatchRead:
    obj = await BatchRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Batch not found")
    return (await _with_use(db, tenant_id, [_to_read(obj)]))[0]


async def create_batch(db: AsyncSession, tenant_id: uuid.UUID, data: BatchCreate, actor=None, branch_id: uuid.UUID | None = None) -> BatchRead:
    from decimal import Decimal

    from sqlalchemy import select

    from app.modules.inventory.models.product import Product
    from app.modules.inventory.service import lots
    from app.modules.manufacturing.service.batches import is_tracked, receive_for_inspection
    repo = BatchRepository(db)
    medicine = (await db.execute(select(Product).where(Product.id == data.product_id, Product.tenant_id == tenant_id))).unique().scalar_one_or_none()
    if medicine is not None and await lots.needs_lot(db, tenant_id, medicine):
        if data.expiry_date is None:
            raise ValidationError("Enter the expiry date.", field_errors={"expiry_date": ["Enter the expiry date."]})
        if not data.batch_number.strip() or not data.quantity > 0:
            raise ValidationError("Enter the batch number and a quantity above zero.")
        lot = LotInput(batch_number=data.batch_number, expiry_date=data.expiry_date, manufactured_date=data.manufactured_date,
                       quantity=Decimal(str(round(data.quantity, 3))))
        batch = await lots.record_existing(db, tenant_id, medicine, lot, variant_id=data.variant_id, branch_id=branch_id,
                                           unit_cost=data.unit_cost or medicine.cost, supplier_id=data.supplier_id, user_id=actor.id if actor else None)
        batch.notes = data.notes or batch.notes
        await db.commit()
        return await get_batch(db, tenant_id, batch.id)
    existing = await repo.get_by_batch_number(tenant_id, data.batch_number)
    if existing:
        raise ConflictError(f"Batch number '{data.batch_number}' already exists")
    product = (await db.execute(select(Product).where(Product.id == data.product_id, Product.tenant_id == tenant_id))).unique().scalar_one_or_none()
    if product is None:
        raise ValidationError("Choose a product of this business")
    if data.variant_id is None and await is_tracked(db, tenant_id, product.id):
        # A finished-good batch added by hand is stock arriving: it waits for quality inspection like production output.
        batch = await receive_for_inspection(db, tenant_id, product, Decimal(str(data.quantity)), actor.id if actor else None, source="manual",
                                             contra=("3050", "Opening Balance Equity"), reason=data.notes or "Batch added by hand",
                                             reference=f"mbatch:{data.batch_number}", unit_cost=Decimal(str(data.unit_cost or product.cost or 0)),
                                             batch_number=data.batch_number, expiry_date=data.expiry_date, manufactured_date=data.manufactured_date,
                                             supplier_id=data.supplier_id, purchase_order_id=data.purchase_order_id)
        await db.commit()
        return await get_batch(db, tenant_id, batch.id)
    obj = InventoryBatch(
        tenant_id=tenant_id,
        product_id=data.product_id,
        variant_id=data.variant_id,
        purchase_order_id=data.purchase_order_id,
        batch_number=data.batch_number,
        quantity=data.quantity,
        quantity_remaining=data.quantity,
        unit_cost=data.unit_cost,
        manufactured_date=data.manufactured_date,
        expiry_date=data.expiry_date,
        supplier_id=data.supplier_id,
        notes=data.notes,
    )
    obj = await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, obj.id)
    return _to_read(obj)


async def update_batch(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: BatchUpdate, actor=None) -> BatchRead:
    repo = BatchRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Batch not found")
    from app.modules.manufacturing.service.batches import is_tracked
    if "quantity_remaining" in data.model_dump(exclude_unset=True) and await is_tracked(db, tenant_id, obj.product_id):
        raise ValidationError("A finished-good batch's quantity changes only through sales, quality decisions and approved adjustments")
    if obj.is_lot and "quantity_remaining" in data.model_dump(exclude_unset=True):
        raise ValidationError("A medicine batch's quantity changes only when its stock is received, sold or adjusted")
    if obj.is_lot and "expiry_date" in data.model_dump(exclude_unset=True) and data.expiry_date is None:
        raise ValidationError("Enter the expiry date.", field_errors={"expiry_date": ["Enter the expiry date."]})
    old_date = obj.expiry_date
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(obj, field, value)
    if obj.is_lot and obj.expiry_date != old_date:
        from app.modules.inventory.service.lot_control import date_changed
        await date_changed(db, obj, old_date, actor)
    obj = await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    return _to_read(obj)


async def delete_batch(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> None:
    from app.modules.manufacturing.service.batches import batch_in_use
    obj = await BatchRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Batch not found")
    if await batch_in_use(db, tenant_id, id):
        raise ConflictError("This batch has movements, sales or quality records, so it can't be deleted. Void it with a reason instead.")
    await BatchRepository(db).delete(obj)
    await db.commit()


async def void_batch(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, actor, reason: str) -> BatchRead:
    from app.modules.manufacturing.service import batches
    await batches.void_batch(db, tenant_id, id, actor, reason)
    await db.commit()
    return await get_batch(db, tenant_id, id)
