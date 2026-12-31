import itertools
import uuid
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.core.stock_context import set_reason
from app.integrations.storage import storage
from app.modules.inventory.models.variant import ProductVariant
from app.modules.inventory.repository import ProductRepository, VariantRepository
from app.modules.inventory.schemas import (
    GenerateVariantsRequest,
    GenerateVariantsResult,
    VariantCreate,
    VariantListRead,
    VariantRead,
    VariantUpdate,
)
from app.modules.tenants.models import User


async def _get_product_or_404(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID):
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, product_id)
    if obj is None:
        raise NotFoundError("Product not found")
    return obj


async def list_variants(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> list[VariantRead]:
    await _get_product_or_404(db, tenant_id, product_id)
    items = await VariantRepository(db).list_for_product(product_id)
    return [VariantRead.model_validate(i) for i in items]


async def list_all_variants(db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 20) -> list[VariantListRead]:
    items = await VariantRepository(db).list_for_tenant(tenant_id, offset, limit)
    result = []
    for item in items:
        data = VariantRead.model_validate(item).model_dump()
        data["product_name"] = item.product.name if item.product else None
        data["product_sku"] = item.product.sku if item.product else None
        result.append(VariantListRead(**data))
    return result


async def count_all_variants(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    return await VariantRepository(db).count_for_tenant(tenant_id)


async def get_variant(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, id: uuid.UUID) -> VariantRead:
    await _get_product_or_404(db, tenant_id, product_id)
    obj = await VariantRepository(db).get_by_id_for_product(product_id, id)
    if obj is None:
        raise NotFoundError("Variant not found")
    return VariantRead.model_validate(obj)


async def create_variant(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, data: VariantCreate, actor: User | None = None) -> VariantRead:
    product = await _get_product_or_404(db, tenant_id, product_id)
    if not product.has_variants:
        # auto-enable has_variants on first variant
        product.has_variants = True
        await ProductRepository(db).save(product)
    if data.vat_treatment is not None and actor is not None:
        from app.core.exceptions import ForbiddenError
        from app.modules.inventory.service.product import may_classify_vat
        if not may_classify_vat(actor):
            raise ForbiddenError("Setting a variant's VAT treatment needs the tax update permission. Ask an administrator.")
    from app.modules.inventory.service import lots
    if data.stock and await lots.needs_lot(db, tenant_id, product):
        message = "Save the variant with 0 in stock, then restock it with its batch number and expiry date."
        raise ValidationError(message, field_errors={"stock": [message]})
    obj = ProductVariant(product_id=product_id, **data.model_dump())
    obj = await VariantRepository(db).save(obj)
    await db.commit()
    obj = await VariantRepository(db).get_by_id_for_product(product_id, obj.id)
    return VariantRead.model_validate(obj)


async def update_variant(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, id: uuid.UUID, data: VariantUpdate, can_approve: bool = True, actor: User | None = None) -> VariantRead:
    await ProductRepository(db).lock_stock(tenant_id, {product_id}, {id})
    product = await _get_product_or_404(db, tenant_id, product_id)
    repo = VariantRepository(db)
    obj = await repo.get_by_id_for_product(product_id, id)
    if obj is None:
        raise NotFoundError("Variant not found")
    updates = data.model_dump(exclude_unset=True)
    from app.modules.inventory.service.product import _guard_branch_fields
    await _guard_branch_fields(db, tenant_id, obj, updates, actor)  # the variant form never moves stock between branches either
    if "vat_treatment" in updates and updates["vat_treatment"] != obj.vat_treatment:
        from app.core.exceptions import ForbiddenError
        from app.modules.inventory.service.product import may_classify_vat
        if not may_classify_vat(actor):
            raise ForbiddenError("Changing a variant's VAT treatment needs the tax update permission. Ask an administrator.")
    from app.modules.approvals.service import exempt_fields, guard_direct_change
    guard_direct_change({"price": obj.price, "promo_price": obj.promo_price, "stock": obj.stock}, updates, can_approve,
                        {"price": "the selling price", "promo_price": "the promotional price", "stock": "the stock quantity"},
                        await exempt_fields(db, tenant_id))
    before = {field: getattr(obj, field) for field in updates}
    for field, value in updates.items():
        setattr(obj, field, value)
    await repo.save(obj)
    if updates.get("stock") is not None:
        from app.modules.inventory.service import lots
        await lots.stock_went_down(db, tenant_id, product, obj.id, Decimal(str(before["stock"] or 0)) - Decimal(str(obj.stock)),
                                   user_id=actor.id if actor else None, reason="Stock changed on the variant", reference_type="variant", reference_id=obj.id)
    from app.modules.inventory.service.product import record_product_change
    await record_product_change(db, product, "product.updated", before, updates, actor, variant_id=str(id))
    await db.commit()
    obj = await repo.get_by_id_for_product(product_id, id)
    return VariantRead.model_validate(obj)


async def restock_variant(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, id: uuid.UUID, qty: float, mode: str, batches: list | None = None, actor: User | None = None, reason: str | None = None, notes: str | None = None,
                          branch_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None) -> VariantRead:
    await ProductRepository(db).lock_stock(tenant_id, {product_id}, {id})
    product = await _get_product_or_404(db, tenant_id, product_id)
    repo = VariantRepository(db)
    obj = await repo.get_by_id_for_product(product_id, id)
    if obj is None:
        raise NotFoundError("Variant not found")
    from app.modules.inventory.service.product import (
        _where,
        post_stock_value_change,
        record_product_change,
        stock_target,
    )
    held, after, total, place = await stock_target(db, tenant_id, branch_id, (product_id, obj.id), mode, qty, obj.stock, warehouse_id, actor)
    from app.modules.inventory.service.product import stock_in_route
    if after != held:
        await stock_in_route(db, tenant_id, product, obj.id, mode)
    from app.modules.inventory.service import lots
    if mode != "adjust" and after > held:
        await lots.receive_lots(db, tenant_id, product, batches, after - held, variant_id=obj.id, source="restock", reason=reason or "Restocked by hand",
                                unit_cost=obj.cost or product.cost, branch_id=branch_id, warehouse_id=place, supplier_id=product.supplier_id,
                                user_id=actor.id if actor else None, reference_type="variant", reference_id=obj.id)
    set_reason("adjustment" if mode == "adjust" else "receipt", reference_type="variant", reference_id=obj.id, warehouse_id=place)
    obj.stock = total
    await repo.save(obj)
    await lots.stock_went_down(db, tenant_id, product, obj.id, held - after, user_id=actor.id if actor else None, reason=reason or "Stock adjusted",
                               branch_id=branch_id, warehouse_id=place, expired_first="expired" in (reason or "").lower(),
                               reference_type="variant", reference_id=obj.id)
    await post_stock_value_change(db, tenant_id, actor, f"{product.name} variant", after - held, obj.cost or product.cost, reason,
                                  product.item_type, opening_balance=mode != "adjust", warehouse_id=place)
    await record_product_change(db, product, "product.adjusted" if mode == "adjust" else "product.restocked", {"stock": held}, {"stock": after}, actor, variant_id=str(id),
                                reason=reason, notes=notes, **(await _where(db, place)))
    await db.commit()
    obj = await repo.get_by_id_for_product(product_id, id)
    return VariantRead.model_validate(obj)


async def upload_variant_image(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, id: uuid.UUID, filename: str, content: bytes) -> VariantRead:
    await _get_product_or_404(db, tenant_id, product_id)
    repo = VariantRepository(db)
    obj = await repo.get_by_id_for_product(product_id, id)
    if obj is None:
        raise NotFoundError("Variant not found")
    if obj.image_url:
        await storage.delete(obj.image_url)
    obj.image_url = await storage.save("variants", filename, content)
    await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_product(product_id, id)
    return VariantRead.model_validate(obj)


async def delete_variant(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, id: uuid.UUID) -> None:
    await _get_product_or_404(db, tenant_id, product_id)
    repo = VariantRepository(db)
    obj = await repo.get_by_id_for_product(product_id, id)
    if obj is None:
        raise NotFoundError("Variant not found")
    if obj.image_url:
        await storage.delete(obj.image_url)
    await repo.delete(obj)
    # if no variants left, turn off has_variants
    remaining = await repo.count_for_product(product_id)
    if remaining == 0:
        product = await ProductRepository(db).get_by_id_for_tenant(tenant_id, product_id)
        if product:
            product.has_variants = False
            await ProductRepository(db).save(product)
    await db.commit()


async def generate_variants(
    db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, data: GenerateVariantsRequest
) -> GenerateVariantsResult:
    """Generate the cartesian product of attribute options as variants (size/color matrix)."""
    product = await _get_product_or_404(db, tenant_id, product_id)
    if not data.attributes:
        raise ValidationError("Provide at least one attribute matrix (e.g. Size, Color)")
    deltas = data.price_deltas or {}

    existing = await VariantRepository(db).list_for_product(product_id)
    existing_combos = {frozenset(v.attributes.items()) for v in existing}

    keys = list(data.attributes.keys())
    created: list[uuid.UUID] = []
    skipped = 0
    product.has_variants = True
    await ProductRepository(db).save(product)

    for combo in itertools.product(*[data.attributes[k] for k in keys]):
        attributes = dict(zip(keys, combo))
        if frozenset(attributes.items()) in existing_combos:
            skipped += 1
            continue
        delta = sum(deltas.get(f"{k}:{v}", 0.0) for k, v in attributes.items())
        variant = ProductVariant(
            product_id=product_id,
            attributes=attributes,
            price=round(data.base_price + delta, 2),
            cost=round(data.base_cost + delta, 2),
            stock=0,
            min_stock=0,
            is_active=True,
        )
        variant = await VariantRepository(db).save(variant)
        created.append(variant.id)

    await db.commit()
    return GenerateVariantsResult(created=len(created), skipped=skipped, variants=created)
