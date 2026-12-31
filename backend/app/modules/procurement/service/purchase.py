import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.currency import to_base_amount
from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.core.stock_context import set_reason
from app.modules.accounting.repository.reporting import ReportingRepository
from app.modules.audit.service import record_audit
from app.modules.currency.service import document_rate, get_base_currency, resolve_document_currency
from app.modules.procurement.models.purchase_item import PurchaseItem
from app.modules.procurement.models.purchase_order import PurchaseOrder
from app.modules.procurement.repository import PurchaseOrderRepository
from app.modules.procurement.repository.pricing import PurchasePricingRepository
from app.modules.procurement.schemas import (
    PurchaseCreate,
    PurchaseRead,
    PurchaseUpdate,
)
from app.modules.procurement.service.supplier_bill import create_bill_for_purchase


def _set_base_amounts(purchase: PurchaseOrder, base_currency: str) -> None:
    """(Re)derive the purchase's base_* amounts from its own amounts and its frozen rate."""
    code = purchase.currency_code or base_currency
    rate = document_rate(purchase)
    purchase.base_subtotal = to_base_amount(purchase.subtotal, code, base_currency, rate)
    purchase.base_discount = to_base_amount(purchase.discount, code, base_currency, rate)
    purchase.base_tax = to_base_amount(purchase.tax, code, base_currency, rate)
    purchase.base_total = to_base_amount(purchase.total, code, base_currency, rate)


async def list_purchases(db: AsyncSession, tenant_id: uuid.UUID, status: str | None = None, offset: int = 0, limit: int = 50, **filters) -> list[PurchaseRead]:
    items = await PurchaseOrderRepository(db).list_for_tenant(tenant_id, status, offset, limit, **filters)
    states = await PurchaseOrderRepository(db).financial_states(tenant_id, [i.id for i in items]) if items else {}
    return [_purchase_read(i, states.get(i.id)) for i in items]


async def count_purchases(db: AsyncSession, tenant_id: uuid.UUID, status: str | None = None, **filters) -> int:
    return await PurchaseOrderRepository(db).count_for_tenant(tenant_id, status, **filters)


async def get_purchase(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> PurchaseRead:
    obj = await PurchaseOrderRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Purchase not found")
    state = await PurchaseOrderRepository(db).financial_states(tenant_id, [id])
    read = _purchase_read(obj, state.get(id))
    await _mark_batched(db, tenant_id, read)
    return read


async def _mark_batched(db: AsyncSession, tenant_id: uuid.UUID, read: PurchaseRead) -> None:
    """Which lines are received with a batch number and expiry date (a pharmacy's medicine)."""
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.models.variant import ProductVariant
    from app.modules.inventory.service import lots
    if not await lots.lots_on(db, tenant_id):
        return
    variants = [i.variant_id for i in read.items if i.variant_id]
    parents = dict((await db.execute(select(ProductVariant.id, ProductVariant.product_id).where(ProductVariant.id.in_(variants)))).tuples().all()) if variants else {}
    owner = {i.id: parents.get(i.variant_id) if i.variant_id else i.product_id for i in read.items if not i.is_service}
    products = (await db.execute(select(Product).where(Product.tenant_id == tenant_id, Product.id.in_([p for p in owner.values() if p])))).unique().scalars().all()
    needed = {p.id for p in products if await lots.needs_lot(db, tenant_id, p)}
    for item in read.items:
        item.needs_batch = owner.get(item.id) in needed


async def _resolve_receiving_branch_id(
    db: AsyncSession, tenant_id: uuid.UUID, active_branch_id: uuid.UUID | None, client_branch_id: uuid.UUID | None,
) -> uuid.UUID | None:
    """Same resolution order as sales' order branch_id (see
    sales/service/order._resolve_order_branch_id): the server-derived
    active branch always wins, a client-supplied one is only used after
    being confirmed to belong to this tenant, and the tenant's main branch
    is the final fallback so a PO always ends up attributed somewhere."""
    from app.modules.tenants.repository import BranchRepository

    repo = BranchRepository(db)
    if active_branch_id is not None:
        return active_branch_id
    if client_branch_id is not None:
        branch = await repo.get_by_id_for_tenant(tenant_id, client_branch_id)
        if branch is not None:
            return branch.id
    main = await repo.get_main_for_tenant(tenant_id)
    return main.id if main else None


async def _require_pricing(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, items) -> None:
    if not any(item.update_catalog_cost or item.selling_price is not None for item in items):
        return
    actor = await PurchasePricingRepository(db).actor(tenant_id, user_id)
    if actor is None or not actor.is_active or (not actor.is_superuser and "pricing:update" not in actor.permissions_names):
        raise ForbiddenError("Pricing update permission is required to change catalog cost or selling price")


def recoverable_vat(item) -> bool:
    """Whether a purchase line's input VAT is reclaimed (split out of inventory/expense into Input VAT Recoverable).
    Lines priced before line-level input VAT (tax_amount NULL) keep their old treatment: VAT stays in the cost."""
    return bool(item.tax_amount) and item.vat_recoverable is not False and bool(item.tax_rate)


async def _build_items(db: AsyncSession, tenant_id: uuid.UUID, purchase: PurchaseOrder, items) -> None:
    """Validate each item resolves to a tenant-owned product/variant and persist snapshots."""
    products, variants = await PurchasePricingRepository(db).catalog(tenant_id, items)
    accounts = await PurchasePricingRepository(db).expense_accounts(tenant_id, items)
    vat_enabled = await PurchasePricingRepository(db).vat_enabled(tenant_id)
    for item_data in items:
        variant = None
        product = None
        variant_attributes = item_data.variant_attributes
        product_name = item_data.product_name
        sku = item_data.sku

        if item_data.is_service and item_data.expense_account_id not in accounts:
            raise ValidationError("Choose an active expense account in this company for each service")
        if not item_data.is_service and not item_data.variant_id and not item_data.product_id:
            raise ValidationError(f"Item '{item_data.product_name}' must reference a product or variant")

        if item_data.variant_id:
            variant = variants.get(item_data.variant_id)
            if variant is None:
                raise ValidationError(f"Variant '{item_data.variant_id}' not found")
            product = products.get(variant.product_id)
            if product is None or product.tenant_id != tenant_id:
                raise ValidationError(f"Variant '{item_data.variant_id}' not found in this tenant")
            product_name = product.name
            sku = variant.sku or product.sku
            variant_attributes = variant.attributes
        elif item_data.product_id:
            product = products.get(item_data.product_id)
            if product is None or product.tenant_id != tenant_id:
                raise ValidationError(f"Product '{item_data.product_id}' not found in this tenant")
            if product.has_variants:
                raise ValidationError(f"Product '{product.name}' has variants — pick a specific variant")

        factor, unit_name, packaging_id = await _purchase_unit(db, tenant_id, product, variant, item_data)
        line_total = (item_data.unit_cost * item_data.quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        # Input VAT from the supplier's invoice: costs include VAT, so it is the VAT inside the line. A business that is
        # not VAT-registered, or a zero-rated / exempt / out-of-scope supply, carries none.
        treatment = item_data.tax_treatment or ("standard" if item_data.tax_rate else None)
        rate = Decimal(item_data.tax_rate) if vat_enabled and treatment in (None, "standard") else Decimal(0)
        input_vat = (line_total * rate / (100 + rate)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if rate else Decimal(0)
        item = PurchaseItem(
            purchase_order_id=purchase.id,
            product_id=variant.product_id if variant else item_data.product_id,
            variant_id=variant.id if variant else item_data.variant_id,
            product_name=product_name,
            sku=sku,
            variant_attributes=variant_attributes,
            unit_cost=item_data.unit_cost,
            quantity=item_data.quantity,
            line_total=line_total,
            is_service=item_data.is_service,
            expense_account_id=item_data.expense_account_id,
            tax_rate=rate,
            tax_treatment=treatment if vat_enabled else None,
            tax_amount=input_vat if vat_enabled else None,
            vat_recoverable=item_data.vat_recoverable if vat_enabled and input_vat else None,
            stock_factor=factor,
            packaging_id=packaging_id,
            unit_name=unit_name,
            update_catalog_cost=item_data.update_catalog_cost,
            selling_price=item_data.selling_price,
        )
        purchase.items.append(item)
        db.add(item)


async def _purchase_unit(db: AsyncSession, tenant_id: uuid.UUID, product, variant, item_data) -> tuple[Decimal | None, str | None, uuid.UUID | None]:
    """What a purchase line is bought in: (base units per purchase unit, its name, the package). Frozen on the line, so receiving,
    returning and costing it later always use the size it was ordered in (3 Cartons of 6 = 18 pieces, even if the carton changes)."""
    if product is None:
        return None, None, None
    base = product.unit.name if getattr(product, "unit", None) else None
    from app.modules.inventory.models.packaging import ProductPackaging
    from app.modules.inventory.service import packaging as pk
    if getattr(item_data, "packaging_id", None):
        if variant is not None:
            raise ValidationError(f"'{product.name}': packages are bought for products without variants")
        pack = await pk.resolve(db, tenant_id, product.id, item_data.packaging_id, purpose="purchase")
        return Decimal(str(pack.units_per_package)), pack.name, pack.id
    factor = Decimal(str(product.conversion_factor or 1))
    if getattr(item_data, "base_unit", False) or factor == 1:
        return Decimal(1), base, None
    default = (await db.execute(select(ProductPackaging).where(ProductPackaging.product_id == product.id, ProductPackaging.is_active.is_(True),
                                                                ProductPackaging.is_purchase_default.is_(True)))).unique().scalar_one_or_none()
    if default is not None and Decimal(str(default.units_per_package)) == factor:
        return factor, default.name, default.id
    return factor, product.purchase_unit.name if getattr(product, "purchase_unit", None) else None, None


async def _apply_receive(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, purchase: PurchaseOrder, due_date: date | None = None, quantities: dict | None = None, receipt=None,
                         batches: dict | None = None) -> None:
    """Stock in all items, raise the supplier bill, and post the accounting
    entry. Caller commits."""
    await _require_purchase_actor(db, tenant_id, user_id, "update", purchase.branch_id)
    await _require_pricing(db, tenant_id, user_id, purchase.items)
    products, variants = await PurchasePricingRepository(db).catalog(tenant_id, purchase.items)
    accounts = await PurchasePricingRepository(db).expense_accounts(tenant_id, purchase.items)
    if any(item.is_service and item.expense_account_id not in accounts for item in purchase.items):
        raise ValidationError("A service expense account is no longer active in this company")
    from app.modules.inventory.service import lots
    changes = []
    seen = {}
    for item in purchase.items:
        quantity = quantities.get(item.id, Decimal(0)) if quantities is not None else Decimal(item.quantity) - Decimal(item.received_quantity)
        if quantity <= 0:
            continue
        if item.is_service:
            item.received_quantity = Decimal(item.received_quantity) + quantity
            continue
        variant = variants.get(item.variant_id) if item.variant_id else None
        product = products.get(variant.product_id if variant else item.product_id)
        if product is None or (item.variant_id and variant is None):
            raise ValidationError("A purchase product or variant is no longer available")
        target = variant or product
        factor = Decimal(item.stock_factor) if item.stock_factor is not None else Decimal(str(product.conversion_factor))
        if factor <= 0:
            raise ValidationError("Product conversion factor must be positive")
        unit_cost = Decimal(str(item.unit_cost))
        if recoverable_vat(item):  # reclaimable VAT is not part of what the goods cost the business
            unit_cost -= unit_cost * Decimal(item.tax_rate) / (100 + Decimal(item.tax_rate))
        new_cost = (unit_cost * document_rate(purchase) / factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if item.update_catalog_cost and new_cost > Decimal("9999999999.99"):
            raise ValidationError("Converted catalog cost exceeds the supported amount")
        instruction = (new_cost if item.update_catalog_cost else None, item.selling_price)
        if target.id in seen and seen[target.id] != instruction and any(value is not None for value in instruction):
            raise ValidationError("Combine duplicate product lines before changing catalog prices")
        seen[target.id] = instruction
        old_cost, old_price = str(target.cost), str(target.price)
        from app.modules.manufacturing.service.batches import is_tracked, receive_for_inspection
        if variant is None and await is_tracked(db, tenant_id, product.id):
            # Bought-in finished goods wait for inspection like production output: a pending batch, not sellable stock. The bill still
            # debits Inventory; this moves that value on to Finished Goods on Hold until release.
            await receive_for_inspection(db, tenant_id, product, quantity * factor, user_id, source="purchase", contra=("1200", "Inventory"),
                                         reason=f"Received on purchase {purchase.reference}", reference=f"porcv:{item.id}:{item.received_quantity}",
                                         branch_id=purchase.branch_id, unit_cost=new_cost, supplier_id=purchase.supplier_id,
                                         purchase_order_id=purchase.id)
        else:
            field, entered = (batches or {}).get(item.id, ("batches", []))
            await lots.receive_lots(db, tenant_id, product, entered, quantity, variant_id=variant.id if variant else None, factor=factor, unit_cost=new_cost,
                                    source="purchase", reason=f"Received on {purchase.reference}" + (f" · {receipt.reference}" if receipt is not None else ""),
                                    branch_id=purchase.branch_id, supplier_id=purchase.supplier_id, purchase_order_id=purchase.id, user_id=user_id,
                                    reference_type="goods_receipt" if receipt is not None else "purchase",
                                    reference_id=receipt.id if receipt is not None else purchase.id, field=field)
            set_reason("receipt", reference_type="purchase", reference_id=getattr(item, "purchase_order_id", None))
            target.stock = Decimal(str(target.stock)) + quantity * factor
        item.received_quantity = Decimal(item.received_quantity) + quantity
        if item.update_catalog_cost:
            target.cost = new_cost
        if item.selling_price is not None:
            target.price = item.selling_price
        if item.update_catalog_cost or item.selling_price is not None:
            changes.append({"product_id": str(product.id), "variant_id": str(variant.id) if variant else None, "previous_cost": old_cost, "new_cost": str(target.cost), "previous_price": old_price, "new_price": str(target.price)})
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user_id, action="purchase.receive", entity_type="purchase", entity_id=str(purchase.id), summary=f"Received purchase {purchase.reference}", changes={"price_changes": changes})

    # Receipt is when the liability and ledger entry are created, so this is where the purchase's
    # currency, rate and base value become final.
    _set_base_amounts(purchase, await get_base_currency(db, tenant_id))
    purchase.status = "Received" if all(Decimal(i.received_quantity) == Decimal(i.quantity) for i in purchase.items) else "PartiallyReceived"
    purchase.received_at = datetime.now(UTC)
    # Receiving goods creates a liability to the supplier (a bill), not an
    # assumption that they were paid in cash on the spot — see
    # procurement/service/supplier_bill.py for the Accounts Payable posting
    # and the separate supplier-payment flow that settles it.
    await create_bill_for_purchase(db, tenant_id, user_id, purchase, due_date, receipt=receipt)


async def create_purchase(
    db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, data: PurchaseCreate,
    active_branch_id: uuid.UUID | None = None,
) -> PurchaseRead:
    repo = PurchaseOrderRepository(db)
    if data.supplier_id and not await PurchasePricingRepository(db).supplier(tenant_id, data.supplier_id):
        raise ValidationError("Supplier not found in this company")
    await ReportingRepository(db).lock_tenant(tenant_id)
    if data.client_reference:
        prior = await repo.by_client(tenant_id, data.client_reference)
        if prior:
            # Replays must not silently substitute a different purchasing document.
            if prior.request_fingerprint != hashlib.sha256(data.model_dump_json().encode()).hexdigest():
                from app.core.exceptions import ConflictError
                raise ConflictError("Purchase reference was already used with different details")
            return PurchaseRead.model_validate(prior)
    await _require_pricing(db, tenant_id, user_id, data.items)
    reference = await repo.next_reference(tenant_id)

    subtotal = sum(((i.unit_cost * i.quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for i in data.items), Decimal(0))
    total = round(subtotal - Decimal(str(data.discount)) + Decimal(str(data.tax)), 2)
    branch_id = await _resolve_receiving_branch_id(db, tenant_id, active_branch_id, data.branch_id)
    await _require_purchase_actor(db, tenant_id, user_id, "create", branch_id)
    currency_code, fx_rate, base_ccy = await resolve_document_currency(
        db, tenant_id, data.currency_code, data.exchange_rate,
    )

    purchase = PurchaseOrder(
        tenant_id=tenant_id,
        reference=reference,
        supplier_id=data.supplier_id,
        branch_id=branch_id,
        created_by=user_id,
        status=data.status,
        subtotal=subtotal,
        discount=data.discount,
        tax=data.tax,
        total=total,
        notes=data.notes,
        expected_date=data.expected_date,
        order_date=data.order_date or datetime.now(UTC).date(),
        payment_terms_days=data.payment_terms_days,
        supplier_reference=data.supplier_reference,
        delivery_instructions=data.delivery_instructions,
        client_reference=data.client_reference,
        request_fingerprint=hashlib.sha256(data.model_dump_json().encode()).hexdigest(),
        currency_code=currency_code,
        exchange_rate=fx_rate,
    )
    _set_base_amounts(purchase, base_ccy)
    purchase = await repo.save(purchase)
    await _build_items(db, tenant_id, purchase, data.items)

    await record_audit(db, tenant_id=tenant_id, actor_user_id=user_id, action="purchase.create",
                       entity_type="purchase", entity_id=str(purchase.id), summary=f"Created {reference}")

    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, purchase.id)
    return PurchaseRead.model_validate(obj)


async def receive_purchase(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, user_id: uuid.UUID, due_date: date | None = None) -> PurchaseRead:
    await ReportingRepository(db).lock_tenant(tenant_id)
    repo = PurchaseOrderRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Purchase not found")
    if obj.status not in ("Draft", "Approved", "Sent", "PartiallyReceived"):
        raise ValidationError(f"Cannot receive a purchase with status '{obj.status}'")

    # One press receives everything without asking anything, so it can't be used for medicine that needs its batch and expiry date.
    preview = _purchase_read(obj)
    await _mark_batched(db, tenant_id, preview)
    medicine = next((i.product_name for i in preview.items if i.needs_batch and i.quantity > i.received_quantity), None)
    if medicine:
        first = "submit and approve it, then " if obj.status == "Draft" else ""
        raise ValidationError(f"{medicine} is received with its batch number and expiry date. Open {obj.reference} under Purchases, {first}choose Receive to enter them.")
    from app.modules.procurement.schemas.purchase import ReceiptCreate, ReceiptLineInput
    return await confirm_receipt(db, tenant_id, id, user_id, ReceiptCreate(
        client_reference=f"legacy-{id}", due_date=due_date,
        lines=[ReceiptLineInput(purchase_item_id=i.id, quantity=Decimal(i.quantity) - Decimal(i.received_quantity))
               for i in obj.items if Decimal(i.quantity) > Decimal(i.received_quantity)]))


async def update_purchase(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: PurchaseUpdate, user_id: uuid.UUID | None = None) -> PurchaseRead:
    await ReportingRepository(db).lock_tenant(tenant_id)
    repo = PurchaseOrderRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Purchase not found")
    if obj.status != "Draft":
        raise ValidationError("Only draft purchases can be edited")
    if user_id:
        await _require_purchase_actor(db, tenant_id, user_id, "update", obj.branch_id)
    if data.supplier_id and not await PurchasePricingRepository(db).supplier(tenant_id, data.supplier_id):
        raise ValidationError("Supplier not found in this company")
    update_fields = data.model_dump(exclude_unset=True)
    new_items = update_fields.pop("items", None)
    if new_items is not None:
        if not data.items:
            raise ValidationError("A purchase must contain at least one item")
        # Validate permissions before replacing draft lines; catalog changes still wait for receipt.
        actor_id = user_id
        if any(item.update_catalog_cost or item.selling_price is not None for item in data.items):
            if actor_id is None:
                raise ForbiddenError("Pricing actor is required")
            await _require_pricing(db, tenant_id, actor_id, data.items)
        obj.items.clear()
        await db.flush()
        await _build_items(db, tenant_id, obj, data.items)
        obj.subtotal = sum(((item.unit_cost * item.quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for item in data.items), Decimal(0))

    new_currency = update_fields.pop("currency_code", None)
    new_rate = update_fields.pop("exchange_rate", None)
    if new_currency is not None or new_rate is not None:
        obj.currency_code, obj.exchange_rate, _ = await resolve_document_currency(
            db, tenant_id, new_currency or obj.currency_code, new_rate,
        )
    if "branch_id" in update_fields and update_fields["branch_id"] is not None:
        from app.modules.tenants.repository import BranchRepository

        branch = await BranchRepository(db).get_by_id_for_tenant(tenant_id, update_fields["branch_id"])
        if branch is None:
            raise ValidationError("That branch does not belong to your company")
    for field, value in update_fields.items():
        setattr(obj, field, value)
    obj.total = (Decimal(str(obj.subtotal)) - Decimal(str(obj.discount)) + Decimal(str(obj.tax))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if obj.total < 0 or obj.total > Decimal("999999999999.99"):
        raise ValidationError("Purchase total is outside the supported amount")
    if obj.order_date and obj.expected_date and obj.expected_date < obj.order_date:
        raise ValidationError("Expected delivery cannot precede the order date")
    _set_base_amounts(obj, await get_base_currency(db, tenant_id))
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user_id, action="purchase.update",
                       entity_type="purchase", entity_id=str(obj.id), summary=f"Edited {obj.reference}")
    await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    return PurchaseRead.model_validate(obj)


async def cancel_purchase(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, user_id: uuid.UUID | None = None) -> PurchaseRead:
    await ReportingRepository(db).lock_tenant(tenant_id)
    repo = PurchaseOrderRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Purchase not found")
    if obj.status not in ("Draft", "PendingApproval", "Approved", "Sent") or any(Decimal(i.received_quantity) > 0 for i in obj.items):
        raise ValidationError(f"Cannot cancel a purchase with status '{obj.status}'")
    if user_id:
        await _require_purchase_actor(db, tenant_id, user_id, "update", obj.branch_id)
    obj.status = "Cancelled"
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user_id, action="purchase.cancel",
        entity_type="purchase", entity_id=str(id), summary=f"Cancelled {obj.reference}")
    await repo.save(obj)
    await db.commit()
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    return PurchaseRead.model_validate(obj)


async def delete_purchase(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> None:
    await ReportingRepository(db).lock_tenant(tenant_id)
    repo = PurchaseOrderRepository(db)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Purchase not found")
    if obj.status != "Draft":
        raise ValidationError("Only draft purchases can be deleted")
    from app.modules.procurement.repository.attachment import PurchaseAttachmentRepository
    if await PurchaseAttachmentRepository(db).count_order(tenant_id, id):
        raise ValidationError("Cancel drafts with attachments to preserve their document history")
    await repo.delete(obj)
    await db.commit()


async def _confirm_receipt(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID,
                          user_id: uuid.UUID, data) -> PurchaseRead:
    """Serialize receipt validation, stock, bill, journal and audit in one transaction."""
    from app.core.exceptions import ConflictError
    from app.modules.procurement.models import GoodsReceipt, GoodsReceiptLine
    from app.modules.procurement.repository.receipt import ReceiptRepository

    await ReportingRepository(db).lock_tenant(tenant_id)
    repo = PurchaseOrderRepository(db)
    purchase = await repo.get_by_id_for_tenant(tenant_id, id)
    if purchase is None:
        raise NotFoundError("Purchase not found")
    await _require_purchase_actor(db, tenant_id, user_id, "update", purchase.branch_id)
    await _require_pricing(db, tenant_id, user_id, purchase.items)
    receipts = ReceiptRepository(db)
    prior = await receipts.by_client(tenant_id, data.client_reference)
    quantities = {line.purchase_item_id: line.quantity for line in data.lines}
    if len(quantities) != len(data.lines):
        raise ValidationError("Combine duplicate receipt lines")
    if prior:
        if prior.purchase_order_id != id or prior.request_fingerprint != hashlib.sha256(data.model_dump_json().encode()).hexdigest():
            raise ConflictError("Receipt reference was already used with different details")
        return PurchaseRead.model_validate(purchase)
    if purchase.status not in ("Draft", "Approved", "Sent", "PartiallyReceived"):
        raise ValidationError("This purchase cannot receive goods in its current state")
    if purchase.client_reference and purchase.status == "Draft":
        raise ValidationError("Submit and approve this purchase before receiving goods")
    items = {i.id: i for i in purchase.items}
    for item_id, quantity in quantities.items():
        item = items.get(item_id)
        if item is None or quantity > Decimal(item.quantity) - Decimal(item.received_quantity):
            raise ValidationError("Received quantity exceeds the remaining order quantity")
    complete = all(Decimal(i.received_quantity) + quantities.get(i.id, Decimal(0)) == Decimal(i.quantity) for i in purchase.items)
    prior_amount = Decimal(await receipts.received_amount(tenant_id, id))
    if complete:
        amount = Decimal(purchase.total) - prior_amount
    else:
        delivered = sum((Decimal(i.line_total) * (Decimal(i.received_quantity) + quantities.get(i.id, Decimal(0))) / Decimal(i.quantity) for i in purchase.items), Decimal(0))
        if Decimal(purchase.subtotal) == 0:
            if Decimal(purchase.total) != 0:
                raise ValidationError("Zero-value item orders cannot allocate additional charges to partial receipts")
            amount = Decimal(0)
        else:
            amount = (Decimal(purchase.total) * delivered / Decimal(purchase.subtotal)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) - prior_amount
    if amount < 0:
        raise ValidationError("Receipt value is inconsistent with prior receipts")
    receipt = GoodsReceipt(tenant_id=tenant_id, reference=f"GR-{uuid.uuid4().hex[:16].upper()}",
        client_reference=data.client_reference,
        request_fingerprint=hashlib.sha256(data.model_dump_json().encode()).hexdigest(), purchase_order_id=id, branch_id=purchase.branch_id,
        received_by=user_id, amount=amount, lines=[GoodsReceiptLine(purchase_item_id=k, quantity=v) for k, v in quantities.items()])
    db.add(receipt)
    await db.flush()
    due_date = data.due_date
    if due_date is None and purchase.payment_terms_days is not None:
        due_date = datetime.now(UTC).date() + timedelta(days=purchase.payment_terms_days)
    await _apply_receive(db, tenant_id, user_id, purchase, due_date, quantities, receipt,
                         {line.purchase_item_id: (f"lines.{i}.batches", line.batches) for i, line in enumerate(data.lines)})
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user_id, action="goods_receipt.confirm",
                       entity_type="purchase", entity_id=str(id), summary=f"Confirmed {receipt.reference}",
                       changes={"receipt_id": str(receipt.id), "branch_id": str(purchase.branch_id),
                                "quantities": {str(k): str(v) for k, v in quantities.items()}})
    await db.flush()
    return await get_purchase(db, tenant_id, id)


async def transition_purchase(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID,
                              user_id: uuid.UUID, action: str) -> PurchaseRead:
    await ReportingRepository(db).lock_tenant(tenant_id)
    obj = await PurchaseOrderRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Purchase not found")
    transitions = {"submit": ({"Draft"}, "PendingApproval"),
                   "approve": ({"PendingApproval"}, "Approved"),
                   "send": ({"Approved"}, "Sent"), "close": ({"Received"}, "Closed")}
    await _require_purchase_actor(db, tenant_id, user_id, "approve" if action == "approve" else "update", obj.branch_id)
    permitted, target = transitions[action]
    if obj.status == target:
        return PurchaseRead.model_validate(obj)
    if obj.status not in permitted:
        raise ValidationError(f"Cannot {action} a purchase with status {obj.status}")
    if action == "submit" and not obj.supplier_id:
        raise ValidationError("Select a supplier before submitting")
    if action == "close":
        from app.modules.procurement.repository.workspace import PurchasingWorkspaceRepository
        if await PurchasingWorkspaceRepository(db).unpaid_for_order(tenant_id, id):
            raise ValidationError("Settle supplier bills before closing this purchase")
    obj.status = target
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user_id, action=f"purchase.{action}",
                       entity_type="purchase", entity_id=str(id), summary=f"{obj.reference}: {target}")
    await db.commit()
    return await get_purchase(db, tenant_id, id)


async def _require_purchase_actor(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID,
                                  action: str, branch_id: uuid.UUID | None) -> None:
    from app.core.branches import branch_allowed
    actor = await PurchasePricingRepository(db).actor(tenant_id, user_id)
    if actor is None or not actor.is_active or not branch_allowed(actor, branch_id):
        raise ForbiddenError("Purchase is outside the actor's assigned business or branch")
    if not actor.is_superuser and f"purchase_orders:{action}" not in actor.permissions_names:
        raise ForbiddenError(f"Permission required: purchase_orders:{action}")


async def confirm_receipt(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID,
                          user_id: uuid.UUID, data) -> PurchaseRead:
    # Failed validation/posting must not leave a replayable receipt or pending stock changes,
    # even for service callers that catch an AppError and continue using the session.
    async with db.begin_nested():
        result = await _confirm_receipt(db, tenant_id, id, user_id, data)
    await db.commit()
    return result


def _purchase_read(obj: PurchaseOrder, state=None) -> PurchaseRead:
    read = PurchaseRead.model_validate(obj)
    count, billed, paid = state or (0, Decimal(0), Decimal(0))
    read.billing_status = "NotBilled" if count == 0 else "FullyBilled" if billed >= obj.total else "PartiallyBilled"
    read.payment_status = "Paid" if count and paid >= billed else "PartiallyPaid" if paid > 0 else "Unpaid"
    return read
