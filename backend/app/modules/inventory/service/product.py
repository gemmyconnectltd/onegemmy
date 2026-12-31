import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.core.period import DatePeriod
from app.core.stock_context import set_reason
from app.integrations.storage import storage
from app.modules.inventory.data.product_defaults import default_product_image
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.inventory.repository import BatchRepository, ProductRepository, VariantRepository
from app.modules.inventory.schemas import (
    LowStockLine,
    LowStockReport,
    ProductBulkCreate,
    ProductBulkResult,
    ProductCreate,
    ProductRead,
    ProductUpdate,
    RestockRequest,
    VariantListRead,
)
from app.modules.inventory.schemas.batch import LotInput
from app.modules.inventory.service import lots
from app.modules.tenants.models import User
from app.modules.tenants.repository import TenantRepository


def _is_uploaded_file(url: str) -> bool:
    """True for a real tenant-uploaded file under /uploads — false for a
    bundled default image (/static/...), which storage.delete() must never
    be pointed at."""
    return url.startswith("/uploads/")


async def _tenant_industry(db: AsyncSession, tenant_id: uuid.UUID) -> str | None:
    tenant = await TenantRepository(db).get(tenant_id)
    return tenant.industry if tenant else None


async def get_product(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> ProductRead:
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Product not found")
    return ProductRead.model_validate(obj)


VAT_FIELDS = ("vat_treatment", "tax_code", "vat_reason")


def may_classify_vat(actor: User | None) -> bool:
    """Product VAT treatment is a tax decision: owners, administrators and people holding tax:update may set it."""
    if actor is None or actor.is_superuser or (actor.role or "").lower() in ("owner", "admin"):
        return True
    return "tax:update" in (getattr(actor, "permissions_names", None) or [])


def _apply_vat_classification(obj: Product, payload: dict, actor: User | None) -> None:
    """Checks the permission and stamps who reviewed the classification and when, whenever VAT fields are set."""
    from datetime import UTC, datetime

    from app.core.exceptions import ForbiddenError

    touched = {k: payload[k] for k in VAT_FIELDS if k in payload}
    if not touched or all(getattr(obj, k, None) == v for k, v in touched.items()):
        return
    if not may_classify_vat(actor):
        raise ForbiddenError("Changing a product's VAT treatment needs the tax update permission. Ask an administrator.")
    if touched.get("vat_treatment") == "standard" and "vat_reason" not in touched:
        payload["vat_reason"] = None
    if payload.get("vat_treatment") or obj.vat_treatment:
        obj.vat_reviewed_at = datetime.now(UTC)
        obj.vat_reviewed_by = actor.id if actor else None


async def list_products(db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 20,
                        search: str | None = None, is_active: bool | None = None, period: DatePeriod | None = None, category_id: uuid.UUID | None = None,
                        vat: str | None = None, available_in: uuid.UUID | None = None, more=None) -> list[ProductRead]:
    items = await ProductRepository(db).list_for_tenant(tenant_id, offset, limit, search, is_active, period, category_id, vat,
                                                        available_in, more)
    return [ProductRead.model_validate(i) for i in items]


async def get_product_by_barcode(db: AsyncSession, tenant_id: uuid.UUID, barcode: str) -> ProductRead | VariantListRead:
    """Resolve a scanned barcode to a product or variant (variant wins when both match)."""
    variant = await VariantRepository(db).get_by_barcode_for_tenant(tenant_id, barcode)
    if variant is not None:
        read = VariantListRead.model_validate(variant)
        read.product_name = variant.product.name if variant.product else None
        read.product_sku = variant.product.sku if variant.product else None
        return read
    product = await ProductRepository(db).get_by_barcode(tenant_id, barcode)
    if product is not None:
        return ProductRead.model_validate(product)
    from app.modules.inventory.models.packaging import ProductPackaging
    pack = (await db.execute(select(ProductPackaging).where(ProductPackaging.tenant_id == tenant_id, ProductPackaging.barcode == barcode.strip(),
                                                             ProductPackaging.is_active.is_(True)))).unique().scalar_one_or_none()
    if pack is not None:
        product = await ProductRepository(db).get_by_id_for_tenant(tenant_id, pack.product_id)
        if product is not None and product.is_active:
            read = ProductRead.model_validate(product)
            read.scanned_package_id = pack.id  # a package's own barcode: the till adds one of that package
            return read
    raise NotFoundError("No product found for this barcode")


async def count_products(db: AsyncSession, tenant_id: uuid.UUID, search: str | None = None, is_active: bool | None = None, period: DatePeriod | None = None, category_id: uuid.UUID | None = None,
                         vat: str | None = None, available_in: uuid.UUID | None = None, more=None) -> int:
    return await ProductRepository(db).count_for_tenant(tenant_id, search, is_active, period, category_id, vat, available_in, more)


async def _last_sku_number(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """The highest number among this business's generated SKUs (PRD-00001, PRD-00002, …); long hash SKUs from before are ignored."""
    from sqlalchemy import Integer, cast, func, select
    number = func.substring(Product.sku, r"^PRD-(\d{1,9})$")
    return (await db.execute(select(func.max(cast(number, Integer))).where(Product.tenant_id == tenant_id))).scalar_one() or 0


def _product_with_sku(tenant_id: uuid.UUID, payload: dict[str, object], number: int) -> Product:
    """A product with the SKU it was given, or the next short sequential one (PRD-00042) when it had none."""
    if not payload.get("sku"):
        payload["sku"] = f"PRD-{number:05d}"
    return Product(id=uuid.uuid4(), tenant_id=tenant_id, **payload)


NO_TYPED_STOCK = ("A manufacturing business can't type stock in. Stock comes in through production and quality release, goods received, "
                  "or an approved stock adjustment (reason, evidence and a second person's approval).")


async def refuse_typed_stock(db: AsyncSession, tenant_id: uuid.UUID, quantity) -> None:
    """For a manufacturer, stock never appears from a form: no opening stock on a new product, no direct restock or adjustment."""
    from app.core.sod import is_manufacturer
    if quantity is not None and Decimal(str(quantity)) != 0 and await is_manufacturer(db, tenant_id):
        raise ValidationError(NO_TYPED_STOCK)


FG_NOT_TRACKED = ("Finished goods of a manufacturing business can't be received or restocked as sellable stock. Produce them on a work order, "
                  "or switch on batch tracking in the product's SKU profile so received units wait for quality inspection.")
ADJUST_THROUGH_APPROVAL = ("A manufacturing business adjusts stock through an approval request (reason, evidence and a second person's "
                           "approval), not directly.")


async def stock_in_route(db: AsyncSession, tenant_id: uuid.UUID, product: Product, variant_id: uuid.UUID | None, mode: str) -> str:
    """How stock arriving by hand (warehouse Receive, product Restock) may enter, enforced for every caller:
    'stock' — straight into sellable stock; 'inspect' — a batch-tracked finished good: into a batch pending inspection.
    Raises when it may not enter at all (an untracked finished good of a manufacturer, or a direct adjustment by one)."""
    from app.core.sod import is_manufacturer
    from app.modules.manufacturing.service.at_sale import at_sale_ids
    from app.modules.manufacturing.service.batches import is_tracked
    if variant_id is None and product.id in await at_sale_ids(db, tenant_id, [product.id]):
        raise ValidationError(f"'{product.name}' is made when sold: it has no stock of its own (selling it uses its recipe's materials). "
                              "Receive or adjust the materials instead.")
    if variant_id is None and await is_tracked(db, tenant_id, product.id):
        if mode == "adjust":
            raise ValidationError(ADJUST_THROUGH_APPROVAL)
        return "inspect"
    if not await is_manufacturer(db, tenant_id):
        return "stock"
    if mode == "adjust":
        raise ValidationError(ADJUST_THROUGH_APPROVAL)
    if (product.item_type or "finished_good") == "finished_good":
        raise ValidationError(FG_NOT_TRACKED)
    return "stock"


async def reclassify_item_type(db: AsyncSession, product: Product, old_type: str | None, actor: User | None) -> None:
    """Moving an item between raw/packaging and the other stock types moves its stock value between the two inventory accounts, as a new
    journal (nothing posted is edited)."""
    from app.modules.accounting.service.transaction import inventory_account, post_journal
    before, after = inventory_account(old_type), inventory_account(product.item_type)
    value = (Decimal(str(product.stock or 0)) * Decimal(str(product.cost or 0))).quantize(Decimal("0.01"))
    if before == after or value <= 0:
        return
    await post_journal(db, product.tenant_id, actor.id if actor else None, type="adjustment",
                       description=f"{product.name}: stock reclassified ({old_type} → {product.item_type})",
                       client_reference=f"reclass:{uuid.uuid4().hex}",
                       lines=[(after[0], after[1], "debit", value, after[1]), (before[0], before[1], "credit", value, before[1])])


PACKAGING_FIELDS = ("conversion_factor", "unit_id", "purchase_unit_id", "sale_unit_id", "tracks_serials", "wholesale_price", "wholesale_min_qty")


async def check_packaging(db: AsyncSession, tenant_id: uuid.UUID, values: dict) -> None:
    """Units & packaging, the same rules for a new product, an import and an edit (`values` is the product as it will be saved).

    One stock balance, in the base unit (`unit_id`). A package (`purchase_unit_id`, e.g. Box) holds `conversion_factor` base units
    (e.g. 60 pieces): purchase orders receive packages and add packages × factor to stock. When the factor is above 1 the wholesale
    price and minimum are per package (the minimum is then a whole number of packages). The selling unit is the base unit or the
    package. Serial-tracked products are counted one by one, so they keep a factor of 1."""
    from app.modules.inventory.models.unit import Unit
    factor = Decimal(str(values.get("conversion_factor") if values.get("conversion_factor") is not None else 1))
    if factor <= 0:
        raise ValidationError("Units per package must be greater than zero")
    if factor != factor.quantize(Decimal("0.001")):
        raise ValidationError("Units per package can have at most 3 decimal places")
    base, pack, sale = values.get("unit_id"), values.get("purchase_unit_id"), values.get("sale_unit_id")
    wanted = {u for u in (base, pack, sale) if u}
    if wanted:
        found = set((await db.execute(select(Unit.id).where(Unit.tenant_id == tenant_id, Unit.id.in_(wanted)))).scalars().all())
        if wanted - found:
            raise ValidationError("A unit was not found in this business")
    if factor != 1:
        if values.get("tracks_serials"):
            raise ValidationError("A serial-numbered product is counted one by one: its units per package must be 1")
        if not pack:
            raise ValidationError("Choose the package unit (e.g. Box) that holds these units")
        if base and pack == base:
            raise ValidationError("The package unit must differ from the base unit")
    if sale and sale not in {base, pack}:
        raise ValidationError("The selling unit must be the base unit or the package unit")
    price, minimum = values.get("wholesale_price"), values.get("wholesale_min_qty")
    if price is not None and Decimal(str(price)) < 0:
        raise ValidationError("The wholesale price can't be negative")
    if price is not None and Decimal(str(price)) != Decimal(str(price)).quantize(Decimal("0.01")):
        raise ValidationError("The wholesale price can have at most 2 decimal places")
    if minimum is not None:
        minimum = Decimal(str(minimum))
        if minimum <= 0:
            raise ValidationError("The wholesale minimum must be greater than zero")
        if factor != 1 and minimum != minimum.to_integral_value():
            raise ValidationError("With a package size, the wholesale minimum is a whole number of packages")


async def create_product(db: AsyncSession, tenant_id: uuid.UUID, data: ProductCreate, actor: User | None = None) -> ProductRead:
    from app.modules.tenants import service

    await refuse_typed_stock(db, tenant_id, data.stock)
    await service.enforce_limit(db, tenant_id, "max_products", await count_products(db, tenant_id), noun="product")
    payload = data.model_dump(exclude={"batches"})
    await check_packaging(db, tenant_id, payload)
    payload["tracks_expiry"] = await lots.default_tracks_expiry(db, tenant_id, payload)
    if not payload.get("image_url"):
        payload["image_url"] = default_product_image(await _tenant_industry(db, tenant_id))
    obj = _product_with_sku(tenant_id, payload, await _last_sku_number(db, tenant_id) + 1)
    _apply_vat_classification(obj, {k: v for k, v in payload.items() if k in VAT_FIELDS and v is not None}, actor)
    obj = await ProductRepository(db).save(obj)
    if Decimal(str(obj.conversion_factor or 1)) != 1:
        from app.modules.inventory.service.packaging import sync_from_product_form
        await sync_from_product_form(db, tenant_id, actor, obj)  # the form's package becomes the product's first package
    if data.stock:
        await lots.receive_lots(db, tenant_id, obj, data.batches, data.stock, source="opening", reason="Opening stock", unit_cost=data.cost,
                                supplier_id=obj.supplier_id, user_id=actor.id if actor else None, reference_type="product", reference_id=obj.id)
    await record_product_change(db, obj, "product.created", {}, data.model_dump(exclude={"batches"}), actor)
    await db.commit()
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, obj.id)
    return ProductRead.model_validate(obj)


async def bulk_create_products(db: AsyncSession, tenant_id: uuid.UUID, data: ProductBulkCreate, actor: User | None = None) -> ProductBulkResult:
    repo = ProductRepository(db)
    batch_repo = BatchRepository(db)
    from app.modules.tenants import service as tenant_service

    # The plan's product limit applies to imports exactly as to adding one product: the whole batch must fit.
    if data.items:
        await tenant_service.enforce_limit(db, tenant_id, "max_products", await count_products(db, tenant_id) + len(data.items) - 1, noun="product")
    if any(getattr(item, "stock", 0) for item in data.items):
        await refuse_typed_stock(db, tenant_id, 1)
    default_image = default_product_image(await _tenant_industry(db, tenant_id))
    created = 0
    errors: list[str] = []
    ids: list[uuid.UUID | None] = []
    next_sku = await _last_sku_number(db, tenant_id) + 1
    by_lot = await lots.lots_on(db, tenant_id)
    for item in data.items:
        try:
            async with db.begin_nested():
                payload = item.model_dump(exclude={"batch_number", "expiry_date", "manufactured_date", "batches"})
                await check_packaging(db, tenant_id, payload)
                payload["tracks_expiry"] = await lots.default_tracks_expiry(db, tenant_id, payload, by_lot)
                if not payload.get("image_url"):
                    payload["image_url"] = default_image
                generated = not payload.get("sku")
                obj = _product_with_sku(tenant_id, payload, next_sku)
                obj = await repo.save(obj)
                next_sku += 1 if generated else 0
                await record_product_change(db, obj, "product.created", {}, payload, actor)

                if item.batch_number and obj.tracks_expiry:
                    # Opening stock of a pharmacy: an expired box still on the shelf is recorded as it is.
                    if item.expiry_date is None:
                        raise ValidationError(f"Enter the expiry date of batch {item.batch_number}.")
                    if item.stock > 0:
                        entry = LotInput(batch_number=item.batch_number, expiry_date=item.expiry_date, manufactured_date=item.manufactured_date,
                                         quantity=Decimal(str(item.stock)))
                        await lots.receive_lots(db, tenant_id, obj, [entry], entry.quantity, source="import", reason="Opening stock (import)",
                                                allow_expired=True, unit_cost=item.cost, supplier_id=obj.supplier_id, user_id=actor.id if actor else None)
                elif item.batch_number:
                    if await batch_repo.get_by_batch_number(tenant_id, item.batch_number):
                        raise ValidationError(f"Batch number '{item.batch_number}' already exists")
                    batch = InventoryBatch(
                        tenant_id=tenant_id,
                        product_id=obj.id,
                        batch_number=item.batch_number,
                        quantity=item.stock,
                        quantity_remaining=item.stock,
                        unit_cost=item.cost,
                        manufactured_date=item.manufactured_date,
                        expiry_date=item.expiry_date,
                    )
                    await batch_repo.save(batch)

            created += 1
            ids.append(obj.id)
        except (SQLAlchemyError, ValidationError) as e:
            errors.append(f"{item.name or item.sku}: {e!s}")
            ids.append(None)
    if created > 0:
        await db.commit()
    return ProductBulkResult(created=created, failed=len(errors), errors=errors, ids=ids)


async def update_product(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: ProductUpdate, can_approve: bool = True, actor: User | None = None) -> ProductRead:
    await ProductRepository(db).lock_stock(tenant_id, {id}, set())
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Product not found")
    updates = data.model_dump(exclude_unset=True)
    if "conversion_factor" in updates and updates["conversion_factor"] is None:
        updates.pop("conversion_factor")  # "not given", never "no package size"
    if any(k in updates for k in PACKAGING_FIELDS):
        await check_packaging(db, tenant_id, {k: updates.get(k, getattr(obj, k)) for k in PACKAGING_FIELDS})
    if "tracks_expiry" in updates or updates.get("tracks_serials"):
        if updates.get("tracks_expiry", obj.tracks_expiry) is None:
            updates.pop("tracks_expiry")
        else:
            chosen = updates.get("tracks_expiry", obj.tracks_expiry)
            updates["tracks_expiry"] = bool(chosen) and await lots.default_tracks_expiry(
                db, tenant_id, {"tracks_expiry": True, "tracks_serials": updates.get("tracks_serials", obj.tracks_serials)})
    await _guard_branch_fields(db, tenant_id, obj, updates, actor)
    from app.modules.approvals.service import exempt_fields, guard_direct_change
    guard_direct_change({"price": obj.price, "promo_price": obj.promo_price, "stock": obj.stock}, updates, can_approve,
                        {"price": "the selling price", "promo_price": "the promotional price", "stock": "the stock quantity"},
                        await exempt_fields(db, tenant_id))
    if "image_url" in updates and not updates["image_url"]:
        updates["image_url"] = default_product_image(await _tenant_industry(db, tenant_id))
    if "sku" in updates and not updates["sku"]:
        updates["sku"] = obj.sku or f"PRD-{await _last_sku_number(db, tenant_id) + 1:05d}"
    _apply_vat_classification(obj, updates, actor)
    if "stock" in updates and updates["stock"] is not None and Decimal(str(updates["stock"])) != Decimal(str(obj.stock or 0)):
        await refuse_typed_stock(db, tenant_id, Decimal(str(updates["stock"])) - Decimal(str(obj.stock or 0)))
    if updates.get("item_type") is None:
        updates.pop("item_type", None)
    before = {field: getattr(obj, field) for field in updates}
    for field, value in updates.items():
        setattr(obj, field, value)
    if before.get("tracks_expiry") and not obj.tracks_expiry:
        await lots.stop_tracking(db, tenant_id, obj, actor.id if actor else None)
    elif updates.get("stock") is not None:
        await lots.stock_went_down(db, tenant_id, obj, None, Decimal(str(before["stock"] or 0)) - Decimal(str(obj.stock)), user_id=actor.id if actor else None,
                                   reason="Stock changed on the product", reference_type="product", reference_id=obj.id)
    if "item_type" in updates and before["item_type"] != obj.item_type:
        await reclassify_item_type(db, obj, before["item_type"], actor)
    obj = await ProductRepository(db).save(obj)
    if "conversion_factor" in updates or "purchase_unit_id" in updates:
        from app.modules.inventory.service.packaging import sync_from_product_form
        await sync_from_product_form(db, tenant_id, actor, obj)
    await record_product_change(db, obj, "product.updated", before, updates, actor)
    await db.commit()
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, id)
    return ProductRead.model_validate(obj)


async def delete_product(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> None:
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Product not found")
    if obj.image_url and _is_uploaded_file(obj.image_url):
        await storage.delete(obj.image_url)
    await ProductRepository(db).delete(obj)
    await db.commit()


async def upload_product_image(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, filename: str, content: bytes, actor: User | None = None) -> ProductRead:
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Product not found")
    before = {"image_url": obj.image_url}
    if obj.image_url and _is_uploaded_file(obj.image_url):
        await storage.delete(obj.image_url)
    url = await storage.save("products", filename, content)
    obj.image_url = url
    obj = await ProductRepository(db).save(obj)
    await record_product_change(db, obj, "product.updated", before, {"image_url": obj.image_url}, actor)
    await db.commit()
    return ProductRead.model_validate(obj)


async def delete_product_image(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, actor: User | None = None) -> ProductRead:
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Product not found")
    before = {"image_url": obj.image_url}
    if obj.image_url and _is_uploaded_file(obj.image_url):
        await storage.delete(obj.image_url)
    obj.image_url = default_product_image(await _tenant_industry(db, tenant_id))
    obj = await ProductRepository(db).save(obj)
    await record_product_change(db, obj, "product.updated", before, {"image_url": obj.image_url}, actor)
    await db.commit()
    return ProductRead.model_validate(obj)


async def post_stock_value_change(
    db: AsyncSession, tenant_id: uuid.UUID, actor: User | None, name: str, quantity_change: Decimal, unit_cost, reason: str | None,
    item_type: str | None = None, opening_balance: bool = False, warehouse_id: uuid.UUID | None = None,
) -> None:
    """A manual stock count or restock changes what the business owns, so the ledger moves with the quantity:
    stock found debits Inventory, stock lost credits it, against Inventory Adjustment (a count) or Opening Balance Equity (a restock
    without a purchase order), at the item's cost."""
    from app.modules.accounting.service.transaction import create_stock_adjustment_transaction
    from app.modules.inventory.service.branch_stock import warehouse_branch
    value = (quantity_change * Decimal(str(unit_cost or 0))).quantize(Decimal("0.01"))
    await create_stock_adjustment_transaction(
        db, tenant_id, actor.id if actor else None, value,
        f"Stock {'increase' if quantity_change > 0 else 'decrease'}: {name}" + (f" ({reason})" if reason else ""),
        f"stk:{uuid.uuid4().hex}", branch_id=await warehouse_branch(db, tenant_id, warehouse_id), item_type=item_type,
        opening_balance=opening_balance)


async def stock_target(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, key: tuple[uuid.UUID, uuid.UUID | None],
                       mode: str, qty: float, total, warehouse_id: uuid.UUID | None = None, actor: User | None = None,
                       ) -> tuple[Decimal, Decimal, Decimal, uuid.UUID | None]:
    """Adjust and restock act on one branch's own stock: (before, after, new company total, warehouse to book into).

    Branches are isolated. With warehouses, a quantity always lives in a warehouse of a branch: the change lands in the warehouse
    chosen (one of the branch's own), or in the branch's main one, and only that branch's figure changes; the company total moves by
    the same amount. On "All branches" a warehouse must be chosen. Without warehouses the business keeps one company-wide figure,
    which only people with company-wide access may change."""
    from app.core.branches import has_branch_restriction
    from app.core.exceptions import ForbiddenError
    from app.modules.inventory.models.warehouse import Warehouse
    from app.modules.inventory.service.branch_stock import (
        restricted_branches,
        selling_warehouse,
        stock_in,
        warehouses_for_branches,
    )
    from app.modules.inventory.service.stock_ledger import has_warehouses
    qty, total = Decimal(str(qty)), Decimal(str(total or 0))
    if not await has_warehouses(db, tenant_id):
        if actor is not None and has_branch_restriction(actor):
            raise ForbiddenError("This business keeps one company-wide stock figure, so only someone with company-wide access can change it. "
                                 "Switch on warehouses to give every branch its own stock.")
        after = qty if mode == "adjust" else total + qty
        return total, after, after, None
    if warehouse_id is not None:
        place = (await db.execute(select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.tenant_id == tenant_id))).unique().scalar_one_or_none()
        if place is None or not place.is_active:
            raise ValidationError("Choose an active warehouse")
        mine = restricted_branches(actor) if actor is not None else None
        if place.branch_id is None:
            # The shared warehouse a branch sells from (it has none of its own) is that branch's stock to restock or count.
            serving = await warehouses_for_branches(db, tenant_id, [branch_id] if branch_id is not None else (mine or [])) or set()
            if (branch_id is not None or mine is not None) and place.id not in serving:
                raise ForbiddenError("That shared warehouse doesn't serve your branch. Choose your branch's own warehouse.")
        elif (branch_id is not None and place.branch_id != branch_id) or (mine is not None and place.branch_id not in set(mine)):
            raise ForbiddenError("That warehouse belongs to another branch. You can only change your own branch's stock.")
        before = (await stock_in(db, tenant_id, {place.id})).get(key, Decimal(0))
        after = qty if mode == "adjust" else before + qty
        return before, after, total + after - before, place.id
    if branch_id is None:
        raise ValidationError("Stock is kept per branch. Choose the branch and warehouse to change.")
    places = await warehouses_for_branches(db, tenant_id, [branch_id]) or set()
    place = await selling_warehouse(db, tenant_id, branch_id)
    before = (await stock_in(db, tenant_id, places)).get(key, Decimal(0))
    after = qty if mode == "adjust" else before + qty
    return before, after, total + after - before, place


async def _where(db: AsyncSession, warehouse_id: uuid.UUID | None) -> dict:
    """The warehouse and branch a stock change was made in, for the audit trail and the branch's own product history."""
    if warehouse_id is None:
        return {}
    from app.modules.inventory.models.warehouse import Warehouse
    branch = (await db.execute(select(Warehouse.branch_id).where(Warehouse.id == warehouse_id))).scalar_one_or_none()
    return {"warehouse_id": str(warehouse_id), **({"branch_id": str(branch)} if branch else {})}


async def _guard_branch_fields(db: AsyncSession, tenant_id: uuid.UUID, obj, updates: dict, actor: User | None) -> None:
    """Saving the product form never moves stock between branches. With warehouses each branch holds its own quantity, so the
    form's stock is not a company figure: changing it goes through Adjust stock, for one branch. People limited to some branches
    set their own branch's reorder level, not the minimum every branch uses."""
    from app.core.branches import has_branch_restriction
    from app.core.exceptions import ForbiddenError
    from app.modules.inventory.service.stock_ledger import has_warehouses
    if "stock" in updates and await has_warehouses(db, tenant_id):
        if updates["stock"] is not None and Decimal(str(updates["stock"])) != Decimal(str(obj.stock or 0)):
            raise ValidationError("Stock is kept per branch and warehouse. Use Adjust stock to change a branch's quantity.")
        updates.pop("stock")
    if actor is not None and has_branch_restriction(actor) and "min_stock" in updates:
        if updates["min_stock"] is not None and Decimal(str(updates["min_stock"])) != Decimal(str(obj.min_stock or 0)):
            raise ForbiddenError("The minimum here applies to every branch. Set your own branch's reorder level instead.")
        updates.pop("min_stock")


async def restock_product(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: RestockRequest, actor: User | None = None,
                          branch_id: uuid.UUID | None = None) -> ProductRead:
    await ProductRepository(db).lock_stock(tenant_id, {id}, set())
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Product not found")
    held, after, total, place = await stock_target(db, tenant_id, branch_id, (obj.id, None), data.mode, data.qty, obj.stock, data.warehouse_id, actor)
    if after != held and await stock_in_route(db, tenant_id, obj, None, data.mode) == "inspect":
        from app.modules.manufacturing.service.batches import receive_for_inspection
        batch = await receive_for_inspection(db, tenant_id, obj, after - held, actor.id if actor else None, source="restock",
                                             contra=("3050", "Opening Balance Equity"), reason=data.reason or "Restocked by hand",
                                             reference=f"rstk:{uuid.uuid4().hex}", branch_id=branch_id)
        await record_product_change(db, obj, "product.restocked", {"stock": held}, {"stock": held}, actor, reason=data.reason, notes=data.notes,
                                    pending_batch=batch.batch_number, pending_quantity=str(after - held), **(await _where(db, place)))
        await db.commit()
        return ProductRead.model_validate(await ProductRepository(db).get_by_id_for_tenant(tenant_id, id))
    if data.mode == "restock" and after > held:
        await lots.receive_lots(db, tenant_id, obj, data.batches, after - held, source="restock", reason=data.reason or "Restocked by hand",
                                unit_cost=obj.cost, branch_id=branch_id, warehouse_id=place, supplier_id=obj.supplier_id,
                                user_id=actor.id if actor else None, reference_type="product", reference_id=obj.id)
    set_reason("adjustment" if data.mode == "adjust" else "receipt", reference_type="product", reference_id=obj.id, warehouse_id=place,
               note=data.reason)
    obj.stock = total
    obj = await ProductRepository(db).save(obj)
    await lots.stock_went_down(db, tenant_id, obj, None, held - after, user_id=actor.id if actor else None, reason=data.reason or "Stock adjusted",
                               branch_id=branch_id, warehouse_id=place, expired_first="expired" in (data.reason or "").lower(),
                               reference_type="product", reference_id=obj.id)
    await post_stock_value_change(db, tenant_id, actor, obj.name, after - held, obj.cost, data.reason, obj.item_type,
                                  opening_balance=data.mode != "adjust", warehouse_id=place)
    await record_product_change(db, obj, "product.adjusted" if data.mode == "adjust" else "product.restocked", {"stock": held}, {"stock": after}, actor,
                                reason=data.reason, notes=data.notes, **(await _where(db, place)))
    await db.commit()
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, id)
    return ProductRead.model_validate(obj)


async def opening_stock(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, entries: list, actor: User | None = None) -> ProductRead:
    """A new product's opening stock, per branch, counted in any of its units: "3 Carton" in Kigali is 18 Piece in Kigali only.
    Stock is always kept in the base unit; each entry is booked like a restock, with the movement note "Opening stock"."""
    from app.modules.inventory.service import packaging as pk
    from app.modules.inventory.service.branch_stock import restricted_branches
    from app.modules.tenants.models import Branch
    obj = await ProductRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Product not found")
    planned = []
    for entry in entries:
        branch = await db.get(Branch, entry.branch_id)
        if branch is None or branch.tenant_id != tenant_id:
            raise ValidationError("Choose a branch of this business")
        mine = restricted_branches(actor) if actor is not None else None
        if mine is not None and branch.id not in mine:
            from app.core.exceptions import ForbiddenError
            raise ForbiddenError(f"You can't add stock in {branch.name}")
        size = Decimal(1)
        if entry.packaging_id is not None:
            size = Decimal(str((await pk.resolve(db, tenant_id, obj.id, entry.packaging_id, purpose="stock")).units_per_package))
        planned.append((branch.id, Decimal(str(entry.quantity)) * size,
                        [b.model_copy(update={"quantity": b.quantity * size}) for b in entry.batches]))
    result = ProductRead.model_validate(obj)
    for branch_id, base, batches in planned:
        if base > 0:
            result = await restock_product(db, tenant_id, id, RestockRequest(qty=float(base), mode="restock", reason="Opening stock", batches=batches),
                                           actor=actor, branch_id=branch_id)
    return result


def _suggested(min_stock: float, stock: float) -> float:
    """Reorder in multiples of the conversion factor, capped at restoring min_stock+1x factor."""
    if stock >= min_stock:
        return 0.0
    return round(min_stock - stock, 3)


async def low_stock_report(db: AsyncSession, tenant_id: uuid.UUID, stock_by_item: dict | None = None, levels: dict | None = None) -> LowStockReport:
    """Products and variants at/below their reorder point, with suggested order qty. `stock_by_item` ({(product, variant): qty}) judges
    them by the warehouses one person sees instead of the business total."""
    if stock_by_item is not None:
        return _low_stock_from(await ProductRepository(db).valuation_products(tenant_id), stock_by_item, levels)
    product_repo = ProductRepository(db)
    variant_repo = VariantRepository(db)
    products = await product_repo.list_low_stock(tenant_id, 0, 500)
    variants = await variant_repo.list_low_stock_for_tenant(tenant_id, 0, 500)

    lines: list[LowStockLine] = []
    for p in products:
        if p.has_variants:
            continue
        lines.append(LowStockLine(
            id=p.id, kind="product", product_id=p.id, name=p.name, sku=p.sku,
            barcode=p.barcode, stock=float(p.stock), min_stock=float(p.min_stock),
            suggested_qty=_suggested(float(p.min_stock), float(p.stock)),
        ))
    for v in variants:
        product = v.product
        label = f"{product.name} · {', '.join(f'{k}: {val}' for k, val in (v.attributes or {}).items())}" if product else "Variant"
        lines.append(LowStockLine(
            id=v.id, kind="variant", product_id=v.product_id, variant_id=v.id,
            name=label, sku=v.sku or (product.sku if product else None),
            barcode=v.barcode, stock=float(v.stock), min_stock=float(v.min_stock),
            suggested_qty=_suggested(float(v.min_stock), float(v.stock)),
        ))

    lines.sort(key=lambda l: l.name)
    total = await product_repo.count_low_stock(tenant_id) + await variant_repo.count_low_stock_for_tenant(tenant_id)
    return LowStockReport(items=lines[:500], total=total)


def _low_stock_from(products, stock_by_item: dict, levels: dict | None = None) -> LowStockReport:
    """`levels` ({(product, variant): level}) is one branch's own reorder levels; without one the product's applies."""
    lines: list[LowStockLine] = []
    for p in products:
        rows = [(v, v.id, v.min_stock, v.sku or p.sku, v.barcode) for v in p.variants if v.is_active] if p.has_variants else [(None, None, p.min_stock, p.sku, p.barcode)]
        for v, vid, minimum, sku, barcode in rows:
            own = (levels or {}).get((p.id, vid))
            have, floor = float(stock_by_item.get((p.id, vid), 0)), float(own if own is not None else (minimum or 0))
            if have > floor:
                continue
            name = f"{p.name} · {', '.join(f'{k}: {val}' for k, val in (v.attributes or {}).items())}" if v is not None else p.name
            lines.append(LowStockLine(id=vid or p.id, kind="variant" if v is not None else "product", product_id=p.id, variant_id=vid, name=name, sku=sku,
                                      barcode=barcode, stock=have, min_stock=floor, suggested_qty=_suggested(floor, have)))
    lines.sort(key=lambda l: l.name)
    return LowStockReport(items=lines[:500], total=len(lines))


async def record_product_change(db: AsyncSession, product: Product, action: str,
                                before: dict[str, object], after: dict[str, object], actor: User | None = None, **metadata: object) -> None:
    """Append audit values atomically; this function never posts stock."""
    from fastapi.encoders import jsonable_encoder

    from app.modules.audit.service import record_audit
    def same(key: str) -> bool:
        old, new = before.get(key), after[key]
        if old is not None and new is not None and key in {"price", "cost", "stock", "min_stock", "promo_price", "conversion_factor"}:
            return Decimal(str(old)) == Decimal(str(new))
        return old == new
    changed = {key for key in after if not same(key)}
    if not changed and action != "product.created":
        return
    groups = [("product.price", changed & {"price", "cost", "promo_price"}),
              (action, changed - {"price", "cost", "promo_price"})]
    if action == "product.created":
        groups = [(action, changed)]
    for event, keys in groups:
        if not keys and action != "product.created":
            continue
        if "stock" in keys and event == "product.updated":
            event = "product.adjusted"
        await record_audit(db, tenant_id=product.tenant_id,
            actor_user_id=getattr(actor, "id", None) or metadata.get("actor_id"),
            actor_name=getattr(actor, "full_name", None) or metadata.get("actor_name"),
            action=event, entity_type="product", entity_id=str(product.id),
            summary=f"{event.replace('product.', '').capitalize()}: {product.name}",
            changes=jsonable_encoder({"before": {k: before[k] for k in keys if k in before},
                                      "after": {k: after[k] for k in keys}, **metadata}, custom_encoder={Decimal: str}))


async def classify_vat(db: AsyncSession, tenant_id: uuid.UUID, data, actor: User | None) -> dict:
    """Bulk VAT classification from Product Management. Only this business's products are touched; each change is audited."""
    from app.core.exceptions import ForbiddenError

    if not may_classify_vat(actor):
        raise ForbiddenError("Changing a product's VAT treatment needs the tax update permission. Ask an administrator.")
    rows = (await db.execute(select(Product).where(Product.tenant_id == tenant_id, Product.id.in_(set(data.product_ids))))).scalars().all()
    payload = {"vat_treatment": data.vat_treatment, "tax_code": data.tax_code,
               "vat_reason": data.vat_reason if data.vat_treatment != "standard" else (data.vat_reason or None)}
    changed = 0
    for obj in rows:
        before = {k: getattr(obj, k) for k in VAT_FIELDS}
        if before == payload:
            continue
        _apply_vat_classification(obj, dict(payload), actor)
        for k, v in payload.items():
            setattr(obj, k, v)
        await record_product_change(db, obj, "product.vat_classified", before, payload, actor)
        changed += 1
    await db.commit()
    return {"updated": changed, "matched": len(rows), "not_found": len(set(data.product_ids)) - len(rows)}


async def vat_review_counts(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """How many products sit in each VAT treatment, including the ones not reviewed yet."""
    from sqlalchemy import func

    rows = (await db.execute(select(Product.vat_treatment, func.count()).where(Product.tenant_id == tenant_id).group_by(Product.vat_treatment))).all()
    return {(k or "not_reviewed"): n for k, n in rows}
