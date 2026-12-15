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
    db: AsyncSession, tenant_id: uuid.UUID, bom_id: uuid.UUID, items: list[BomItemCreate], product_id: uuid.UUID | None = None
) -> list[BillOfMaterialItem]:
    from app.modules.inventory.models.packaging import ProductPackaging
    created: list[BillOfMaterialItem] = []
    seen: set[uuid.UUID] = set()
    for item_data in items:
        if item_data.component_product_id is not None:
            if item_data.component_product_id in seen:
                raise ValidationError(
                    "A component can only be listed once. Combine the quantities into a single row."
                )
            seen.add(item_data.component_product_id)
            if product_id is not None and item_data.component_product_id == product_id:
                raise ValidationError("A recipe can't use the product it makes as one of its own components")
        name = await _resolve_product(
            db, tenant_id, item_data.component_product_id, item_data.component_product_name
        )
        if item_data.component_product_id is None and name is None:
            raise ValidationError("Each component must reference a product or provide a name")
        if item_data.packaging_id is not None:
            package = await db.get(ProductPackaging, item_data.packaging_id)
            if package is None or package.tenant_id != tenant_id or package.product_id != item_data.component_product_id:
                raise ValidationError(f"The package chosen for '{name}' is not one of its packages")
        if item_data.is_alternative and not (item_data.alternative_group or "").strip():
            raise ValidationError(f"Say which component '{name}' can replace: give it the same alternative group")
        created.append(
            BillOfMaterialItem(
                bom_id=bom_id,
                component_product_id=item_data.component_product_id,
                component_product_name=name,
                quantity_required=item_data.quantity_required,
                unit_of_measure=item_data.unit_of_measure,
                unit_cost=item_data.unit_cost,
                wastage_percent=item_data.wastage_percent,
                is_optional=item_data.is_optional,
                is_alternative=item_data.is_alternative,
                alternative_group=(item_data.alternative_group or "").strip() or None,
                packaging_id=item_data.packaging_id,
                notes=item_data.notes,
            )
        )
    return created


async def _set_routing(db: AsyncSession, tenant_id: uuid.UUID, bom: BillOfMaterial, operations, outputs) -> None:
    """Production stages and by-/co-products of the recipe (businesses with production stages switched on)."""
    from app.modules.manufacturing.models.execution import BomOperation, BomOutput, WorkCentre
    from app.modules.manufacturing.service.settings import require
    if not operations and not outputs and not bom.operations and not bom.outputs:
        return
    await require(db, tenant_id, "routing")
    if operations is not None:
        bom.operations.clear()
        await db.flush()
        for seq, op in enumerate(operations, start=1):
            if op.work_centre_id is not None:
                centre = await db.get(WorkCentre, op.work_centre_id)
                if centre is None or centre.tenant_id != tenant_id:
                    raise ValidationError("A stage's work centre is not in this business")
            bom.operations.append(BomOperation(bom_id=bom.id, sequence=seq, name=op.name.strip(), work_centre_id=op.work_centre_id,
                                               minutes_per_unit=op.minutes_per_unit, setup_minutes=op.setup_minutes))
    if outputs is not None:
        bom.outputs.clear()
        await db.flush()
        shares = sum((o.cost_share_percent or 0) for o in outputs if o.kind == "co_product")
        if shares >= 100:
            raise ValidationError("Co-products' cost shares must leave a share for the main product (together under 100%)")
        for o in outputs:
            if o.product_id == bom.product_id:
                raise ValidationError("The main product can't also be a by-product of its own recipe")
            if o.kind == "co_product" and not o.cost_share_percent:
                raise ValidationError("Give each co-product its share of the cost")
            name = await _resolve_product(db, tenant_id, o.product_id, None)
            bom.outputs.append(BomOutput(bom_id=bom.id, product_id=o.product_id, product_name=name, kind=o.kind, quantity=o.quantity,
                                         cost_share_percent=o.cost_share_percent if o.kind == "co_product" else None))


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
        output_quantity=data.output_quantity,
        yield_percent=data.yield_percent,
        instructions=data.instructions,
        quality_specs=data.quality_specs,
    )
    bom = await repo.save(bom)
    for item in await _build_items(db, tenant_id, bom.id, data.items, data.product_id):
        db.add(item)
    if data.operations or data.outputs:
        await db.flush()
        bom = await repo.get_by_id_for_tenant(tenant_id, bom.id)
        await _set_routing(db, tenant_id, bom, data.operations, data.outputs)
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
    operations = data.operations
    outputs = data.outputs
    for key in ("items", "operations", "outputs"):
        payload.pop(key, None)

    if payload.get("status") == "Approved":
        raise ValidationError("Use the approve action to approve a BOM")
    if obj.status == "Approved":
        editable = set(payload) - {"status"}
        if editable or items is not None or operations is not None or outputs is not None:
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
        for item in await _build_items(db, tenant_id, id, items, obj.product_id):
            db.add(item)
    if operations is not None or outputs is not None:
        await _set_routing(db, tenant_id, obj, operations, outputs)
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
    if obj.product_id is not None:  # refuse a recipe that, through its sub-assemblies, would need its own product
        from app.modules.manufacturing.service.bom_engine import explode
        await explode(db, tenant_id, obj, 1)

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


async def copy_bom(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, *, product_id: uuid.UUID | None = None, name: str | None = None,
                   actor_id: uuid.UUID | None = None) -> BomRead:
    """A new Draft copied from a recipe: its next version (same product) or a duplicate for another product. The original, and every
    work order that used it, stays exactly as it is."""
    from app.modules.manufacturing.models.execution import BomOperation, BomOutput
    repo = BomRepository(db)
    src = await repo.get_by_id_for_tenant(tenant_id, id)
    if src is None:
        raise NotFoundError("Bill of materials not found")
    target = product_id or src.product_id
    product_name = await _resolve_product(db, tenant_id, target, src.product_name)
    version = (await repo.max_version(tenant_id, target) + 1) if target is not None else 1
    copy = BillOfMaterial(tenant_id=tenant_id, name=(name or src.name).strip(), version=version, status="Draft", effective_from=None, effective_to=None,
                          product_id=target, product_name=product_name, notes=src.notes, created_by=actor_id, output_quantity=src.output_quantity,
                          yield_percent=src.yield_percent, instructions=src.instructions, quality_specs=src.quality_specs)
    copy = await repo.save(copy)
    for i in src.items:
        if target is not None and i.component_product_id == target:
            raise ValidationError("The new product is one of this recipe's components; a recipe can't use what it makes")
        db.add(BillOfMaterialItem(bom_id=copy.id, component_product_id=i.component_product_id, component_product_name=i.component_product_name,
                                  quantity_required=i.quantity_required, unit_of_measure=i.unit_of_measure, unit_cost=i.unit_cost,
                                  wastage_percent=i.wastage_percent, is_optional=i.is_optional, is_alternative=i.is_alternative,
                                  alternative_group=i.alternative_group, packaging_id=i.packaging_id, notes=i.notes))
    for op in src.operations:
        db.add(BomOperation(bom_id=copy.id, sequence=op.sequence, name=op.name, work_centre_id=op.work_centre_id,
                            minutes_per_unit=op.minutes_per_unit, setup_minutes=op.setup_minutes))
    for out in src.outputs:
        db.add(BomOutput(bom_id=copy.id, product_id=out.product_id, product_name=out.product_name, kind=out.kind, quantity=out.quantity,
                         cost_share_percent=out.cost_share_percent))
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=tenant_id, actor_user_id=actor_id, actor_name=None, action="bom.copy", entity_type="bom", entity_id=str(copy.id),
                       summary=f"{copy.name} v{copy.version} copied from {src.name} v{src.version}")
    await db.commit()
    return _read(await repo.get_by_id_for_tenant(tenant_id, copy.id))


async def archive_bom(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, active: bool, actor_id: uuid.UUID | None = None) -> BomRead:
    """Deactivate (archive) an approved recipe so new work orders can't use it, or reactivate an archived one (it becomes the product's
    approved version again, archiving the one in use). Work orders that used it keep their snapshot."""
    repo = BomRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Bill of materials not found")
    if active:
        if obj.status != "Archived":
            raise ConflictError("Only an archived recipe can be reactivated")
        if obj.product_id is not None:
            for sibling in await repo.list_for_tenant(tenant_id, 0, 100, product_id=obj.product_id, status="Approved"):
                sibling.status = "Archived"
        obj.status = "Approved"
    else:
        if obj.status != "Approved":
            raise ConflictError("Only an approved recipe can be deactivated")
        obj.status = "Archived"
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=tenant_id, actor_user_id=actor_id, actor_name=None, action="bom.activate" if active else "bom.archive",
                       entity_type="bom", entity_id=str(obj.id), summary=f"{obj.name} v{obj.version} {'reactivated' if active else 'deactivated'}")
    await db.commit()
    return _read(await repo.get_by_id_for_tenant(tenant_id, id))
