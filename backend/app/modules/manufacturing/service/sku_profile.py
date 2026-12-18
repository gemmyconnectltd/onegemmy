import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.bom import BillOfMaterial
from app.modules.manufacturing.models.sku_profile import CONTAINER_MODELS, ManufacturingSkuProfile
from app.modules.manufacturing.repository import SkuProfileRepository
from app.modules.manufacturing.schemas import (
    SkuProfileCreate,
    SkuProfileRead,
    SkuProfileUpdate,
)

# The business's container lent out: it must come back. A customer-owned container is the customer's (a refill, or a
# container sold outright), so it is never counted as owed back unless the business explicitly marks it returnable.
_RETURNABLE_MODELS = {"returnable", "company_owned", "franchise_owned"}


def _read(obj: ManufacturingSkuProfile) -> SkuProfileRead:
    data = SkuProfileRead.model_validate(obj)
    if obj.product is not None:
        data.product_name = obj.product.name
        data.sku = obj.product.sku
    return data


async def _read_all(db: AsyncSession, rows) -> list[SkuProfileRead]:
    """Profiles with their refill product's name, whether they have an approved recipe, and whether a linked refill still needs one."""
    ids = {r.refill_product_id for r in rows if r.refill_product_id}
    names = dict((await db.execute(select(Product.id, Product.name).where(Product.id.in_(ids)))).all()) if ids else {}
    products = [r.product_id for r in rows]
    approved = set((await db.execute(select(BillOfMaterial.product_id).where(BillOfMaterial.product_id.in_(products),
                                                                             BillOfMaterial.status == "Approved"))).scalars().all()) if products else set()
    linked = set((await db.execute(select(ManufacturingSkuProfile.refill_product_id).where(
        ManufacturingSkuProfile.refill_product_id.in_(products)))).scalars().all()) if products else set()
    out = []
    for r in rows:
        data = _read(r)
        data.refill_product_name = names.get(r.refill_product_id)
        data.has_approved_recipe = r.product_id in approved
        data.needs_recipe = r.product_id in linked and r.product_id not in approved
        out.append(data)
    return out


async def _validate_make_mode(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, make_mode: str, batch_tracking: bool) -> None:
    """Made when sold needs an approved recipe whose materials can be used at the sale, and has no batches of its own."""
    if make_mode != "at_sale":
        return
    if batch_tracking:
        raise ValidationError("A product made when sold has no stock or batches of its own: untick batch tracking")
    from app.modules.manufacturing.service.at_sale import check_recipe
    product = await db.get(Product, product_id)
    await check_recipe(db, tenant_id, product_id, product.name if product else "")


async def _product(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    product = await db.get(Product, product_id)
    if product is None or product.tenant_id != tenant_id:
        raise ValidationError("Product not found in this company")
    return product


async def _validate_refill(db: AsyncSession, tenant_id: uuid.UUID, refill_id: uuid.UUID | None, product_id: uuid.UUID) -> None:
    """The refill is another sellable product of this business, sold into the customer's own container: never the product itself,
    never a container lent out (nothing is owed back on a refill) and never itself a product with a refill."""
    if refill_id is None:
        return
    from app.modules.inventory.schemas.product import SALEABLE_ITEM_TYPES
    if refill_id == product_id:
        raise ValidationError("Choose a different product as the refill")
    refill = await db.get(Product, refill_id)
    if refill is None or refill.tenant_id != tenant_id or not refill.is_active:
        raise ValidationError("Refill product not found in this company")
    if (refill.item_type or "finished_good") not in SALEABLE_ITEM_TYPES:
        raise ValidationError(f"'{refill.name}' is a {refill.item_type.replace('_', ' ')} item and can't be sold, so it can't be the refill")
    profile = await SkuProfileRepository(db).get_by_product_for_tenant(tenant_id, refill_id)
    if profile is not None and (profile.is_returnable or profile.container_model in _RETURNABLE_MODELS):
        raise ValidationError(f"'{refill.name}' goes out in a returnable container; a refill goes into the customer's own container")
    if profile is not None and profile.refill_product_id is not None:
        raise ValidationError(f"'{refill.name}' has its own refill, so it can't be a refill")


async def _validate_bom(
    db: AsyncSession, tenant_id: uuid.UUID, bom_id: uuid.UUID | None, product_id: uuid.UUID
) -> None:
    if bom_id is None:
        return
    bom = await db.get(BillOfMaterial, bom_id)
    if bom is None or bom.tenant_id != tenant_id:
        raise ValidationError("Default BOM not found in this company")
    if bom.product_id is not None and bom.product_id != product_id:
        raise ValidationError("Default BOM belongs to a different product")


def _validate_container(container_model: str, is_returnable: bool) -> None:
    if container_model not in CONTAINER_MODELS:
        raise ValidationError("Unknown container model")
    if container_model in _RETURNABLE_MODELS and not is_returnable:
        raise ValidationError(
            f"A {container_model.replace('_', ' ')} container must be marked returnable"
        )
    if container_model == "non_returnable" and is_returnable:
        raise ValidationError("A non-returnable container cannot be marked returnable")


async def list_sku_profiles(
    db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
    is_active: bool | None = None,
) -> list[SkuProfileRead]:
    rows = await SkuProfileRepository(db).list_for_tenant(tenant_id, offset, limit, is_active)
    return await _read_all(db, rows)


async def count_sku_profiles(
    db: AsyncSession, tenant_id: uuid.UUID, is_active: bool | None = None
) -> int:
    return await SkuProfileRepository(db).count_for_tenant(tenant_id, is_active)


async def get_sku_profile(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID
) -> SkuProfileRead:
    obj = await SkuProfileRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("SKU profile not found")
    return (await _read_all(db, [obj]))[0]


async def _seed_water_categories(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """A business setting up its first SKU profile is a producer: give it the bottling categories it doesn't have yet."""
    from app.modules.inventory.data.category_templates import WATER_DEFAULT_CATEGORIES
    from app.modules.inventory.models.category import Category
    have = {n.lower() for n in (await db.execute(select(Category.name).where(Category.tenant_id == tenant_id))).scalars().all()}
    db.add_all([Category(tenant_id=tenant_id, name=name) for name in WATER_DEFAULT_CATEGORIES if name.lower() not in have])


async def _legacy_batch(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> None:
    """Stock a product already had when it became batch-tracked stays sellable: it becomes one released legacy batch."""
    from datetime import UTC, datetime
    from decimal import Decimal

    from app.modules.inventory.models.batch import InventoryBatch
    from app.modules.inventory.models.product import Product
    from app.modules.manufacturing.models.quality import BatchEvent
    from app.modules.manufacturing.service.batches import next_batch_number
    product = await db.get(Product, product_id)
    stock = Decimal(str(product.stock or 0)) if product is not None else Decimal(0)
    if stock <= 0 or product.has_variants:
        return
    today = datetime.now(UTC).date()
    batch = InventoryBatch(tenant_id=tenant_id, product_id=product.id, quantity=stock, quantity_remaining=stock, unit_cost=product.cost or 0,
                           status="released", source="legacy", manufactured_date=today,
                           batch_number=await next_batch_number(db, tenant_id, f"LEGACY-{product.sku or 'ITEM'}", today),
                           notes="Stock on hand when batch tracking started")
    db.add(batch)
    await db.flush()
    db.add(BatchEvent(tenant_id=tenant_id, batch_id=batch.id, kind="legacy", to_status="released", quantity=stock, available_before=0,
                      available_after=stock, hold_before=0, hold_after=0, reason="Existing stock carried into batch tracking"))


async def create_sku_profile(
    db: AsyncSession, tenant_id: uuid.UUID, data: SkuProfileCreate
) -> SkuProfileRead:
    repo = SkuProfileRepository(db)
    await _product(db, tenant_id, data.product_id)
    if await repo.get_by_product_for_tenant(tenant_id, data.product_id) is not None:
        raise ConflictError("This product already has a manufacturing profile")
    _validate_container(data.container_model, data.is_returnable)
    await _validate_bom(db, tenant_id, data.default_bom_id, data.product_id)
    await _validate_refill(db, tenant_id, data.refill_product_id, data.product_id)
    await _validate_make_mode(db, tenant_id, data.product_id, data.make_mode, data.batch_tracking)

    first = (await db.execute(select(ManufacturingSkuProfile.id).where(ManufacturingSkuProfile.tenant_id == tenant_id).limit(1))).first() is None
    obj = ManufacturingSkuProfile(tenant_id=tenant_id, **data.model_dump())
    await repo.save(obj)
    if first:
        await _seed_water_categories(db, tenant_id)
    if obj.batch_tracking:
        await _legacy_batch(db, tenant_id, data.product_id)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, obj.id)
    return (await _read_all(db, [obj]))[0]


async def update_sku_profile(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: SkuProfileUpdate
) -> SkuProfileRead:
    repo = SkuProfileRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("SKU profile not found")

    payload = data.model_dump(exclude_unset=True)
    container_model = payload.get("container_model", obj.container_model)
    is_returnable = payload.get("is_returnable", obj.is_returnable)
    _validate_container(container_model, is_returnable)
    if "default_bom_id" in payload:
        await _validate_bom(db, tenant_id, payload["default_bom_id"], obj.product_id)
    if payload.get("refill_product_id"):
        await _validate_refill(db, tenant_id, payload["refill_product_id"], obj.product_id)
    await _validate_make_mode(db, tenant_id, obj.product_id, payload.get("make_mode", obj.make_mode), payload.get("batch_tracking", obj.batch_tracking))

    for field, value in payload.items():
        setattr(obj, field, value)
    await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    return (await _read_all(db, [obj]))[0]


async def delete_sku_profile(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID
) -> None:
    repo = SkuProfileRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("SKU profile not found")
    await repo.delete(obj)
    await db.commit()


async def approved_bom_for(
    db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID
) -> BillOfMaterial | None:
    from app.modules.manufacturing.repository import BomRepository

    return await BomRepository(db).approved_for_product(tenant_id, product_id)


__all__ = [
    "approved_bom_for",
    "count_sku_profiles",
    "create_sku_profile",
    "delete_sku_profile",
    "get_sku_profile",
    "list_sku_profiles",
    "update_sku_profile",
]
