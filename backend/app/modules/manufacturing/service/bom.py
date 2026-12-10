import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem
from app.modules.manufacturing.repository import BomRepository
from app.modules.manufacturing.schemas import BomCreate, BomItemCreate, BomRead, BomUpdate


def _read(obj: BillOfMaterial) -> BomRead:
    return BomRead.model_validate(obj)


async def list_boms(
    db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
    product_id: uuid.UUID | None = None, status: str | None = None,
) -> list[BomRead]:
    items = await BomRepository(db).list_for_tenant(tenant_id, offset, limit, product_id, status)
    return [_read(i) for i in items]


async def count_boms(
    db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID | None = None,
    status: str | None = None,
) -> int:
    return await BomRepository(db).count_for_tenant(tenant_id, product_id, status)


async def get_bom(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> BomRead:
    obj = await BomRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Bill of materials not found")
    return _read(obj)


async def _resolve_product(
    db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID | None,
    fallback_name: str | None,
) -> str | None:
    if product_id is None:
        return fallback_name
    product = await db.get(Product, product_id)
    if product is None or product.tenant_id != tenant_id:
        raise ValidationError(f"Product '{product_id}' not found in this tenant")
    return product.name


async def _build_items(
    db: AsyncSession, tenant_id: uuid.UUID, bom_id: uuid.UUID, items: list[BomItemCreate]
) -> list[BillOfMaterialItem]:
    created: list[BillOfMaterialItem] = []
    seen: set[uuid.UUID] = set()
    for item_data in items:
        if item_data.component_product_id is not None:
            if item_data.component_product_id in seen:
                raise ValidationError(
                    "A component can only be listed once. Combine the quantities into a single row."
                )
            seen.add(item_data.component_product_id)
        name = await _resolve_product(
            db, tenant_id, item_data.component_product_id, item_data.component_product_name
        )
        if item_data.component_product_id is None and name is None:
            raise ValidationError("Each component must reference a product or provide a name")
        created.append(
            BillOfMaterialItem(
                bom_id=bom_id,
                component_product_id=item_data.component_product_id,
                component_product_name=name,
                quantity_required=item_data.quantity_required,
                unit_of_measure=item_data.unit_of_measure,
                unit_cost=item_data.unit_cost,
            )
        )
    return created


async def create_bom(db: AsyncSession, tenant_id: uuid.UUID, data: BomCreate, actor_id: uuid.UUID | None = None) -> BomRead:
    if data.status != "Draft":
        raise ValidationError("Create a BOM as Draft, then approve it")
    if data.effective_from and data.effective_to and data.effective_to < data.effective_from:
        raise ValidationError("The effective-to date cannot be before the effective-from date")

    repo = BomRepository(db)
    product_name = await _resolve_product(db, tenant_id, data.product_id, data.product_name)
    version = data.version
    if version is None:
        version = (
            await repo.max_version(tenant_id, data.product_id) + 1
            if data.product_id is not None
            else 1
        )

    bom = BillOfMaterial(
        tenant_id=tenant_id,
        name=data.name,
        version=version,
        status="Draft",
        effective_from=data.effective_from,
        effective_to=data.effective_to,
        product_id=data.product_id,
        product_name=product_name,
        notes=data.notes,
        created_by=actor_id,
    )
    bom = await repo.save(bom)
    for item in await _build_items(db, tenant_id, bom.id, data.items):
        db.add(item)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, bom.id)
    return _read(obj)


async def update_bom(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: BomUpdate
) -> BomRead:
    repo = BomRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Bill of materials not found")

    payload = data.model_dump(exclude_unset=True)
    items = data.items
    payload.pop("items", None)

    if payload.get("status") == "Approved":
        raise ValidationError("Use the approve action to approve a BOM")
    if obj.status == "Approved":
        editable = set(payload) - {"status"}
        if editable or items is not None:
            raise ConflictError("An approved BOM is immutable; create a new version instead")

    if "product_id" in payload or "product_name" in payload:
        product_id = payload.get("product_id", obj.product_id)
        fallback = payload.get("product_name", obj.product_name)
        payload["product_name"] = await _resolve_product(db, tenant_id, product_id, fallback)
    effective_from = payload.get("effective_from", obj.effective_from)
    effective_to = payload.get("effective_to", obj.effective_to)
    if effective_from and effective_to and effective_to < effective_from:
        raise ValidationError("The effective-to date cannot be before the effective-from date")

    for field, value in payload.items():
        setattr(obj, field, value)
    if items is not None:
        obj.items.clear()
        await db.flush()
        for item in await _build_items(db, tenant_id, id, items):
            db.add(item)
    await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    return _read(obj)


async def approve_bom(
    db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, actor_id: uuid.UUID | None, actor_is_owner: bool = False
) -> BomRead:
    from app.core.sod import enforce
    repo = BomRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Bill of materials not found")
    await enforce(db, tenant_id, "bom_approval", creator_id=obj.created_by, actor_id=actor_id, actor_is_owner=actor_is_owner,
                  entity_type="bom", entity_id=str(obj.id))
    if obj.status == "Approved":
        raise ConflictError("This BOM is already approved")
    if not obj.items:
        raise ValidationError("A BOM needs at least one component before it can be approved")

    if obj.product_id is not None:
        siblings = await repo.list_for_tenant(tenant_id, 0, 100, product_id=obj.product_id, status="Approved")
        for sibling in siblings:
            if sibling.id != obj.id:
                sibling.status = "Archived"
                db.add(sibling)

    obj.status = "Approved"
    obj.approved_by = actor_id
    obj.approved_at = datetime.now(UTC)
    await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    return _read(obj)


async def delete_bom(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> None:
    obj = await BomRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Bill of materials not found")
    if obj.status == "Approved":
        raise ConflictError("Approved BOMs cannot be deleted; archive it or create a new version")
    await BomRepository(db).delete(obj)
    await db.commit()
