import uuid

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

_RETURNABLE_MODELS = {"returnable", "company_owned", "franchise_owned", "customer_owned"}


def _read(obj: ManufacturingSkuProfile) -> SkuProfileRead:
    data = SkuProfileRead.model_validate(obj)
    if obj.product is not None:
        data.product_name = obj.product.name
        data.sku = obj.product.sku
    return data


async def _product(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    product = await db.get(Product, product_id)
    if product is None or product.tenant_id != tenant_id:
        raise ValidationError("Product not found in this company")
    return product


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
    return [_read(r) for r in rows]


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
    return _read(obj)


async def create_sku_profile(
    db: AsyncSession, tenant_id: uuid.UUID, data: SkuProfileCreate
) -> SkuProfileRead:
    repo = SkuProfileRepository(db)
    await _product(db, tenant_id, data.product_id)
    if await repo.get_by_product_for_tenant(tenant_id, data.product_id) is not None:
        raise ConflictError("This product already has a manufacturing profile")
    _validate_container(data.container_model, data.is_returnable)
    await _validate_bom(db, tenant_id, data.default_bom_id, data.product_id)

    obj = ManufacturingSkuProfile(tenant_id=tenant_id, **data.model_dump())
    await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, obj.id)
    return _read(obj)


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

    for field, value in payload.items():
        setattr(obj, field, value)
    await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    return _read(obj)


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
