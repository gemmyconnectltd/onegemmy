"""Work orders: draft → submitted → approved → in_progress → completed → reconciled → closed (or cancelled).

* Components come from the SKU's approved default BOM (quantity = BOM quantity per unit × planned units); only approved BOM versions can be
  used, and any change to the loaded lines is kept as a recorded variance. A product with a BOM can't have a work order without components.
* Approval is the control point, enforced here whatever the caller: someone other than the creator, every component available after
  other orders' reservations (and then reserved), enough approved water, and no unresolved quality hold on the line.
* Completion records what happened (good, rejected, damaged materials, water, downtime, variance reason), issues the materials, and puts
  the good units into a batch pending inspection (batch-tracked SKUs) — never straight into saleable stock. Each step posts its own
  journal once: Dr WIP / Cr materials at issue cost; Dr Finished Goods on Hold (+ Dr Production Loss for rejects) / Cr WIP at completion.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.stock_context import set_reason
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.bom import BillOfMaterial
from app.modules.manufacturing.models.production_item import ProductionItem
from app.modules.manufacturing.models.production_order import ProductionOrder
from app.modules.manufacturing.models.quality import (
    BatchAllocation,
    BatchEvent,
    MaterialReservation,
)
from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile
from app.modules.manufacturing.repository import ProductionOrderRepository
from app.modules.manufacturing.schemas import (
    ProductionItemCreate,
    ProductionOrderCreate,
    ProductionOrderRead,
    ProductionOrderUpdate,
)
from app.modules.manufacturing.schemas.production_order import ProductionCompletion

ZERO = Decimal(0)
EDITABLE = ("draft", "submitted")
OPEN = ("draft", "submitted", "approved", "in_progress")
COMPLETED = "completed"


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _n(value) -> str:
    """A quantity as people write it: 30, 2.5 (not 30.000)."""
    return f"{float(value or 0):g}"


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


# ── Reading ──────────────────────────────────────────────────────────────────

async def list_production_orders(db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50, branch_id: uuid.UUID | None = None) -> list[ProductionOrderRead]:
    items = await ProductionOrderRepository(db).list_for_tenant(tenant_id, offset, limit, branch_id)
    return [ProductionOrderRead.model_validate(i) for i in items]


async def count_production_orders(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None) -> int:
    return await ProductionOrderRepository(db).count_for_tenant(tenant_id, branch_id)


async def _get(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, lock: bool = False) -> ProductionOrder:
    repo = ProductionOrderRepository(db)
    if lock:
        await repo.lock_order(tenant_id, id)
    obj = await repo.get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Production order not found")
    return obj


async def get_production_order(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> ProductionOrderRead:
    return ProductionOrderRead.model_validate(await _get(db, tenant_id, id))


async def _read(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> ProductionOrderRead:
    return ProductionOrderRead.model_validate(await _get(db, tenant_id, id))


# ── Products, SKU profile and BOM ────────────────────────────────────────────

async def _resolve_product(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID | None, fallback_name: str | None) -> tuple[Product | None, str | None]:
    if product_id is None:
        return None, fallback_name
    product = await db.get(Product, product_id)
    if product is None or product.tenant_id != tenant_id:
        raise ValidationError(f"Product '{product_id}' not found in this tenant")
    return product, product.name


async def _profile(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID | None) -> ManufacturingSkuProfile | None:
    if product_id is None:
        return None
    return (await db.execute(select(ManufacturingSkuProfile).where(ManufacturingSkuProfile.tenant_id == tenant_id,
                                                                   ManufacturingSkuProfile.product_id == product_id))).unique().scalar_one_or_none()


async def _approved_bom(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID | None, bom_id: uuid.UUID | None) -> BillOfMaterial | None:
    """The BOM a work order uses: the one asked for (it must be an approved version of this product's BOM), else the SKU profile's default
    approved BOM, else the product's current approved version."""
    if bom_id is not None:
        bom = await db.get(BillOfMaterial, bom_id)
        if bom is None or bom.tenant_id != tenant_id:
            raise ValidationError("BOM not found in this company")
        if bom.status != "Approved":
            raise ValidationError(f"Only an approved BOM can be used: '{bom.name}' v{bom.version} is {bom.status}")
        if product_id is not None and bom.product_id is not None and bom.product_id != product_id:
            raise ValidationError("That BOM is for another product")
        return bom
    if product_id is None:
        return None
    profile = await _profile(db, tenant_id, product_id)
    if profile is not None and profile.default_bom_id is not None:
        default = await db.get(BillOfMaterial, profile.default_bom_id)
        if default is not None and default.status == "Approved":
            return default
    return (await db.execute(select(BillOfMaterial).where(BillOfMaterial.tenant_id == tenant_id, BillOfMaterial.product_id == product_id,
                                                          BillOfMaterial.status == "Approved").order_by(BillOfMaterial.version.desc()).limit(1))).unique().scalar_one_or_none()


async def _build_items(db: AsyncSession, tenant_id: uuid.UUID, order: ProductionOrder, items: list[ProductionItemCreate] | None,
                       bom: BillOfMaterial | None, load_bom: bool = True) -> tuple[list[ProductionItem], list[dict]]:
    """The order's component lines and the variance against the BOM. With no lines given, the BOM is loaded (per unit × planned units)."""
    from app.modules.manufacturing.models.bom import BillOfMaterialItem
    bom_rows = (await db.execute(select(BillOfMaterialItem).where(BillOfMaterialItem.bom_id == bom.id))).unique().scalars().all() if bom else []
    per_unit = {i.component_product_id: int(i.quantity_required) for i in bom_rows if i.component_product_id}
    names = {i.component_product_id: i.component_product_name for i in bom_rows if i.component_product_id}
    if not items and bom is not None and load_bom:
        items = [ProductionItemCreate(product_id=pid, product_name=names[pid], quantity_required=qty * order.quantity) for pid, qty in per_unit.items()]
    created, seen, variance = [], set(), []
    for item_data in items or []:
        product, product_name = await _resolve_product(db, tenant_id, item_data.product_id, item_data.product_name)
        if product is None and product_name is None:
            raise ValidationError("Each component must reference a product or provide a name")
        expected = per_unit.get(item_data.product_id) * order.quantity if item_data.product_id in per_unit else None
        is_variance = bom is not None and (expected is None or expected != item_data.quantity_required or item_data.wastage_quantity > 0)
        if is_variance:
            variance.append({"component": product_name, "bom_total": expected, "planned_total": item_data.quantity_required,
                             "wastage": item_data.wastage_quantity, "change": "added" if expected is None else "changed"})
        seen.add(item_data.product_id)
        created.append(ProductionItem(production_order_id=order.id, product_id=item_data.product_id, product_name=product_name,
                                      quantity_required=item_data.quantity_required, wastage_quantity=item_data.wastage_quantity,
                                      bom_qty_per_unit=per_unit.get(item_data.product_id), is_variance=is_variance))
    for pid, qty in per_unit.items():
        if pid not in seen:
            variance.append({"component": names.get(pid), "bom_total": qty * order.quantity, "planned_total": 0, "change": "removed"})
    return created, variance


async def _apply_plan(db: AsyncSession, tenant_id: uuid.UUID, order: ProductionOrder, items: list[ProductionItemCreate] | None,
                      bom_id: uuid.UUID | None, reload_bom: bool, load_bom: bool = True) -> None:
    bom = await _approved_bom(db, tenant_id, order.product_id, bom_id or order.bom_id) if (reload_bom or items is not None) else None
    if bom is not None:
        order.bom_id, order.bom_name, order.bom_version = bom.id, bom.name, bom.version
    if items is not None or reload_bom:
        order.items.clear()
        await db.flush()
        rows, variance = await _build_items(db, tenant_id, order, items, bom, load_bom)
        if not rows and (bom is not None or await _approved_bom(db, tenant_id, order.product_id, None) is not None):
            raise ValidationError("This product has a BOM, so the work order needs its components. Load the BOM or add the components.")
        for row in rows:
            db.add(row)
        order.reconciliation = {**(order.reconciliation or {}), "bom_variance": variance}
    profile = await _profile(db, tenant_id, order.product_id)
    if profile is not None and profile.nominal_volume_ml:
        order.planned_litres = (Decimal(order.quantity) * _d(profile.nominal_volume_ml) / 1000).quantize(Decimal("0.001"))


# ── Draft and edits ──────────────────────────────────────────────────────────

async def create_production_order(db: AsyncSession, tenant_id: uuid.UUID, data: ProductionOrderCreate, branch_id: uuid.UUID | None = None,
                                  actor_id: uuid.UUID | None = None) -> ProductionOrderRead:
    if (data.status or "draft").lower() != "draft":
        raise ValidationError("A work order starts as a draft, then it is submitted, approved, started and completed")
    repo = ProductionOrderRepository(db)
    _, finished_name = await _resolve_product(db, tenant_id, data.product_id, data.product_name)
    order = ProductionOrder(
        tenant_id=tenant_id, order_number=await repo.next_order_number(tenant_id), branch_id=branch_id, product_id=data.product_id,
        product_name=finished_name or data.product_name, quantity=data.quantity, status="draft", scheduled_date=data.scheduled_date,
        notes=data.notes, shift=data.shift, line_equipment=data.line_equipment, water_allocation_litres=data.water_allocation_litres,
        operator_id=data.operator_id, supervisor_id=data.supervisor_id, created_by=actor_id,
    )
    order = await repo.save(order)
    order = await _get(db, tenant_id, order.id)
    await _apply_plan(db, tenant_id, order, data.items, data.bom_id, reload_bom=True)
    await db.commit()
    return await _read(db, tenant_id, order.id)


async def update_production_order(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: ProductionOrderUpdate) -> ProductionOrderRead:
    obj = await _get(db, tenant_id, id, lock=True)
    payload = data.model_dump(exclude_unset=True)
    status = payload.pop("status", None)
    if status is not None and status.lower() != obj.status:
        raise ValidationError("Change the status with the work order actions (submit, approve, start, complete, reconcile, close, cancel)")
    if obj.status not in EDITABLE:
        raise ConflictError(f"A {obj.status.replace('_', ' ')} work order can't be edited")
    items = payload.pop("items", None)
    bom_id = payload.pop("bom_id", None)
    if payload.get("product_id") is not None or payload.get("product_name") is not None:
        _, resolved = await _resolve_product(db, tenant_id, payload.get("product_id", obj.product_id), payload.get("product_name", obj.product_name))
        payload["product_name"] = resolved or payload.get("product_name")
    reload_bom = bom_id is not None or "product_id" in payload or ("quantity" in payload and items is None and obj.bom_id is not None
                                                                   and not any(i.is_variance for i in obj.items))
    for field, value in payload.items():
        setattr(obj, field, value)
    # Lines sent explicitly are the plan (an empty list means none, and is refused for a product with a BOM); no lines sent with a
    # product, BOM or quantity change reloads the BOM.
    await _apply_plan(db, tenant_id, obj, [ProductionItemCreate(**i) for i in items] if items is not None else None, bom_id, reload_bom,
                      load_bom=items is None)
    if obj.status == "submitted":  # a changed plan is checked again
        obj.status, obj.submitted_at = "draft", None
    await db.commit()
    return await _read(db, tenant_id, id)


# ── Lifecycle ────────────────────────────────────────────────────────────────

def _expect(obj: ProductionOrder, *allowed: str, action: str) -> None:
    if obj.status not in allowed:
        raise ConflictError(f"Can't {action} a {obj.status.replace('_', ' ')} work order")


async def _audit(db: AsyncSession, obj: ProductionOrder, user_id, action: str, summary: str, **changes) -> None:
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=obj.tenant_id, actor_user_id=user_id, actor_name=None, action=f"work_order.{action}", entity_type="production_order",
                       entity_id=str(obj.id), summary=f"{obj.order_number}: {summary}", changes=changes or None)


async def submit_production_order(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, user_id: uuid.UUID | None) -> ProductionOrderRead:
    obj = await _get(db, tenant_id, id, lock=True)
    _expect(obj, "draft", action="submit")
    if obj.product_id is None:
        raise ValidationError("Link the finished product to inventory before submitting")
    if not obj.items or any(i.product_id is None for i in obj.items):
        raise ValidationError("A work order needs components linked to inventory before it is submitted")
    obj.status, obj.submitted_at = "submitted", datetime.now(UTC)
    await _audit(db, obj, user_id, "submit", "submitted for approval")
    await db.commit()
    return await _read(db, tenant_id, id)


async def _reserved_elsewhere(db: AsyncSession, tenant_id: uuid.UUID, product_ids: set[uuid.UUID], order_id: uuid.UUID) -> dict[uuid.UUID, Decimal]:
    rows = (await db.execute(select(MaterialReservation.product_id, func.sum(MaterialReservation.quantity)).where(
        MaterialReservation.tenant_id == tenant_id, MaterialReservation.status == "active", MaterialReservation.product_id.in_(product_ids),
        MaterialReservation.production_order_id != order_id).group_by(MaterialReservation.product_id))).all()
    return {pid: _d(q) for pid, q in rows}


async def approved_water_available(db: AsyncSession, tenant_id: uuid.UUID, exclude_order: uuid.UUID | None = None) -> Decimal:
    """Litres of approved, metered water not yet used by completed work orders or allocated to approved/running ones."""
    from app.modules.manufacturing.models.resources import Meter, MeterReading, SupplySource
    metered = (await db.execute(select(func.coalesce(func.sum(MeterReading.consumption_base), 0)).join(Meter, Meter.id == MeterReading.meter_id)
                                .join(SupplySource, SupplySource.id == Meter.source_id).where(
        MeterReading.tenant_id == tenant_id, MeterReading.status == "approved", SupplySource.resource == "water"))).scalar_one()
    used = (await db.execute(select(func.coalesce(func.sum(func.coalesce(ProductionOrder.actual_water_litres, ProductionOrder.water_allocation_litres)), 0))
                             .where(ProductionOrder.tenant_id == tenant_id, ProductionOrder.status.in_(("completed", "reconciled", "closed"))))).scalar_one()
    held = (await db.execute(select(func.coalesce(func.sum(ProductionOrder.water_allocation_litres), 0)).where(
        ProductionOrder.tenant_id == tenant_id, ProductionOrder.status.in_(("approved", "in_progress")),
        ProductionOrder.id != (exclude_order or uuid.UUID(int=0))))).scalar_one()
    return _d(metered) - _d(used) - _d(held)


async def approve_production_order(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, actor) -> ProductionOrderRead:
    """Approval checks everything the line needs, here and not only on the screen, then reserves the components."""
    from app.core.sod import enforce, is_owner_role
    obj = await _get(db, tenant_id, id, lock=True)
    _expect(obj, "submitted", action="approve")
    await enforce(db, tenant_id, "work_order_approval", creator_id=obj.created_by, actor_id=actor.id, actor_is_owner=is_owner_role(actor),
                  branch_id=obj.branch_id, entity_type="production_order", entity_id=str(obj.id))
    if obj.bom_id is not None:
        bom = await db.get(BillOfMaterial, obj.bom_id)
        if bom is None or bom.status != "Approved":
            raise ValidationError("The BOM this work order was planned from is no longer approved. Reload the components from the approved BOM.")
    needed: dict[uuid.UUID, Decimal] = {}
    for item in obj.items:
        if item.product_id is None:
            raise ValidationError("Link every component to inventory before approving")
        needed[item.product_id] = needed.get(item.product_id, ZERO) + Decimal(item.quantity_required + item.wastage_quantity)
    products = {p.id: p for p in (await db.execute(select(Product).where(Product.tenant_id == tenant_id, Product.id.in_(needed)).order_by(Product.id)
                                                   .with_for_update(of=Product))).unique().scalars().all()}
    reserved = await _reserved_elsewhere(db, tenant_id, set(needed), obj.id)
    short = []
    for product_id, quantity in needed.items():
        product = products.get(product_id)
        if product is None:
            raise ValidationError("A component is no longer available in this company")
        if product.has_variants or product.tracks_serials:
            raise ValidationError("Variant or serialized components are not supported by this production flow")
        free = _d(product.stock) - reserved.get(product_id, ZERO)
        if free < quantity:
            short.append(f"{product.name}: {_n(free)} available, {_n(quantity)} needed")
    if short:
        raise ValidationError("Not enough materials to approve this work order: " + "; ".join(short))
    if obj.water_allocation_litres and _d(obj.water_allocation_litres) > 0:
        water = await approved_water_available(db, tenant_id, obj.id)
        if water < _d(obj.water_allocation_litres):
            raise ValidationError(f"Not enough approved water: {_n(water)} L available, {_n(_d(obj.water_allocation_litres))} L allocated to this order")
    if obj.line_equipment:
        held = (await db.execute(select(InventoryBatch.batch_number).join(ProductionOrder, ProductionOrder.id == InventoryBatch.production_order_id).where(
            InventoryBatch.tenant_id == tenant_id, ProductionOrder.line_equipment == obj.line_equipment,
            InventoryBatch.status.in_(("quarantined", "rework"))).limit(3))).scalars().all()
        if held:
            raise ValidationError(f"Line '{obj.line_equipment}' has an unresolved quality hold (batch {', '.join(held)}). Resolve it before approving.")
    for product_id, quantity in needed.items():
        db.add(MaterialReservation(tenant_id=tenant_id, production_order_id=obj.id, product_id=product_id, quantity=quantity))
    obj.status, obj.approved_by, obj.approved_at = "approved", actor.id, datetime.now(UTC)
    await _audit(db, obj, actor.id, "approve", "approved; materials reserved", reserved={str(k): str(v) for k, v in needed.items()})
    await db.commit()
    return await _read(db, tenant_id, id)


async def start_production_order(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, user_id: uuid.UUID | None) -> ProductionOrderRead:
    obj = await _get(db, tenant_id, id, lock=True)
    _expect(obj, "approved", action="start")
    obj.status, obj.started_at = "in_progress", datetime.now(UTC)
    await _audit(db, obj, user_id, "start", "production started")
    await db.commit()
    return await _read(db, tenant_id, id)


async def _release_reservations(db: AsyncSession, obj: ProductionOrder, status: str) -> None:
    for reservation in (await db.execute(select(MaterialReservation).where(MaterialReservation.production_order_id == obj.id,
                                                                           MaterialReservation.status == "active"))).scalars().all():
        reservation.status = status


async def _issue_lots(db: AsyncSession, tenant_id: uuid.UUID, obj: ProductionOrder, product: Product, quantity: Decimal, user_id) -> Decimal:
    """Take an issued material from its lots (oldest expiry first) for traceability, and return its cost: the lots' cost where the
    material has lots, the item's cost for the rest."""
    lots = (await db.execute(select(InventoryBatch).where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.product_id == product.id,
                                                          InventoryBatch.status == "released", InventoryBatch.quantity_remaining > 0)
                             .order_by(InventoryBatch.expiry_date.asc().nulls_last(), InventoryBatch.created_at, InventoryBatch.batch_number).with_for_update(of=InventoryBatch)
                             .execution_options(populate_existing=True))).unique().scalars().all()
    left, cost = quantity, ZERO
    for lot in lots:
        if left <= 0:
            break
        take = min(left, _d(lot.quantity_remaining))
        before = _d(lot.quantity_remaining)
        lot.quantity_remaining = before - take
        db.add(BatchAllocation(tenant_id=tenant_id, batch_id=lot.id, kind="issue", quantity=take, unit_cost=_d(lot.unit_cost), production_order_id=obj.id))
        db.add(BatchEvent(tenant_id=tenant_id, batch_id=lot.id, kind="issue", from_status=lot.status, to_status=lot.status, quantity=take,
                          available_before=before, available_after=before - take, hold_before=_d(lot.qty_on_hold), hold_after=_d(lot.qty_on_hold),
                          branch_id=obj.branch_id, reason=f"Issued to work order {obj.order_number}", reference_type="production_order",
                          reference_id=obj.id, user_id=user_id))
        cost += take * (_d(lot.unit_cost) or _d(product.cost))
        left -= take
    return cost + left * _d(product.cost)


async def complete_production_order(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: ProductionCompletion | None = None,
                                    actor=None) -> ProductionOrderRead:
    from app.modules.accounting.service.transaction import inventory_account, post_journal
    from app.modules.manufacturing.service.batches import create_production_batch, tracked_profile
    user_id = getattr(actor, "id", None)
    obj = await _get(db, tenant_id, id, lock=True)
    if obj.status in ("completed", "reconciled", "closed"):
        raise ConflictError("Production order is already completed")
    _expect(obj, "approved", "in_progress", action="complete")
    if data is None:
        data = ProductionCompletion(good_qty=obj.quantity)
    if data.good_qty + data.rejected_qty <= 0:
        raise ValidationError("Record the units produced: good and rejected")
    if obj.product_id is None or not obj.items or any(item.product_id is None for item in obj.items):
        raise ValidationError("Link a finished product and all raw materials to inventory before completing production")
    damaged = {d.item_id: d.quantity for d in data.damaged}
    if set(damaged) - {i.id for i in obj.items}:
        raise ValidationError("A damaged-material line doesn't belong to this work order")
    for item in obj.items:
        item.damaged_qty = damaged.get(item.id, 0)
    consumed: dict[uuid.UUID, Decimal] = {}
    for item in obj.items:
        consumed[item.product_id] = consumed.get(item.product_id, ZERO) + Decimal(item.quantity_required + item.wastage_quantity + item.damaged_qty)
    ids = set(consumed) | {obj.product_id}
    locked = {p.id: p for p in (await db.execute(select(Product).where(Product.id.in_(ids), Product.tenant_id == tenant_id).order_by(Product.id)
                                                 .with_for_update(of=Product).execution_options(populate_existing=True))).unique().scalars().all()}
    if any(p.has_variants or p.tracks_serials for p in locked.values()):
        raise ValidationError("Variant or serialized manufacturing requires explicit item tracking and is not supported by this production flow")
    for product_id, quantity in consumed.items():
        product = locked.get(product_id)
        if product is None:
            raise ValidationError("A component is no longer available in this company")
        if _d(product.stock) < quantity:
            raise ValidationError(f"Insufficient stock for component '{product.name}': {_n(product.stock)} available, {_n(quantity)} required")

    # Materials issued: out of stock and out of their lots, at actual cost → Dr WIP / Cr the materials' inventory account.
    issue_lines, total_cost = [], ZERO
    for product_id, quantity in consumed.items():
        product = locked[product_id]
        cost = _money(await _issue_lots(db, tenant_id, obj, product, quantity, user_id))
        set_reason("production", reference_type="production_order", reference_id=obj.id, reference_number=obj.order_number, note="Materials issued")
        product.stock = _d(product.stock) - quantity
        await db.flush()
        code, label = inventory_account(product.item_type)
        issue_lines.append((code, label, "credit", cost, f"{product.name} issued ({_n(quantity)})"))
        total_cost += cost
        share = cost / quantity if quantity else ZERO
        for item in obj.items:
            if item.product_id == product_id:
                item.issued_cost = _money(share * Decimal(item.quantity_required + item.wastage_quantity + item.damaged_qty))
    if total_cost > 0:
        await post_journal(db, tenant_id, user_id, type="production", description=f"Materials issued to {obj.order_number}",
                           branch_id=obj.branch_id, client_reference=f"wo-issue:{obj.id}",
                           lines=[("1220", "Work in Progress", "debit", total_cost, f"Materials for {obj.order_number}"), *issue_lines])

    # Output: good units on hold for quality (batch-tracked) or to stock; rejected units are a production loss → Cr WIP.
    finished = locked[obj.product_id]
    units = Decimal(data.good_qty + data.rejected_qty)
    unit_cost = (total_cost / units).quantize(Decimal("0.0001")) if units else ZERO
    good_value = _money(unit_cost * data.good_qty)
    loss_value = total_cost - good_value
    profile = await tracked_profile(db, tenant_id, finished.id)
    batch = None
    if data.good_qty > 0 and profile is not None:
        batch = await create_production_batch(db, tenant_id=tenant_id, product=finished, order=obj, quantity=data.good_qty, unit_cost=unit_cost,
                                              user_id=user_id, expiry_days=profile.expiry_policy_days)
        output_account = ("1230", "Finished Goods on Hold (QC)")
    else:
        if data.good_qty > 0:
            set_reason("production", reference_type="production_order", reference_id=obj.id, reference_number=obj.order_number, note="Finished goods")
            stock = _d(finished.stock)
            if stock + data.good_qty > 0 and good_value > 0:
                finished.cost = _money((stock * _d(finished.cost) + good_value) / (stock + data.good_qty))
            finished.stock = stock + data.good_qty
        output_account = inventory_account(finished.item_type)
    if total_cost > 0:
        await post_journal(db, tenant_id, user_id, type="production", description=f"Output of {obj.order_number}", branch_id=obj.branch_id,
                           client_reference=f"wo-output:{obj.id}",
                           lines=[(output_account[0], output_account[1], "debit", good_value, f"{data.good_qty} good units of {finished.name}"),
                                  ("5850", "Production Loss / Scrap", "debit", loss_value, f"{data.rejected_qty} rejected units"),
                                  ("1220", "Work in Progress", "credit", total_cost, f"Work in progress of {obj.order_number}")])

    # Reconciliation: plan against actual.
    planned_units = obj.quantity
    obj.reconciliation = {
        **(obj.reconciliation or {}),
        "units": {"planned": planned_units, "good": data.good_qty, "rejected": data.rejected_qty, "variance": data.good_qty + data.rejected_qty - planned_units,
                  "yield_pct": round(data.good_qty * 100 / planned_units, 2) if planned_units else None},
        "materials": [{"component": i.product_name, "planned": i.quantity_required, "wastage": i.wastage_quantity, "damaged": i.damaged_qty,
                       "issued": i.quantity_required + i.wastage_quantity + i.damaged_qty, "cost": str(i.issued_cost or 0)} for i in obj.items],
        "water_litres": {"planned": str(obj.planned_litres) if obj.planned_litres is not None else None,
                         "allocated": str(obj.water_allocation_litres) if obj.water_allocation_litres is not None else None,
                         "actual": str(data.actual_water_litres) if data.actual_water_litres is not None else None},
        "unit_cost": str(unit_cost), "batch": batch.batch_number if batch else None,
    }
    obj.good_qty, obj.rejected_qty = data.good_qty, data.rejected_qty
    obj.actual_water_litres, obj.downtime_minutes, obj.variance_reason = data.actual_water_litres, data.downtime_minutes, data.variance_reason
    obj.material_cost = _money(total_cost)
    obj.status, obj.completed_at, obj.completed_by = COMPLETED, datetime.now(UTC), user_id
    await _release_reservations(db, obj, "consumed")
    await _audit(db, obj, user_id, "complete", f"completed: {data.good_qty} good, {data.rejected_qty} rejected" + (f", batch {batch.batch_number}" if batch else ""))
    await db.commit()
    return await _read(db, tenant_id, id)


async def reconcile_production_order(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, actor, note: str | None = None) -> ProductionOrderRead:
    """The supervisor's review of plan against actual. Someone other than the person who completed it."""
    from app.core.sod import enforce, is_owner_role
    obj = await _get(db, tenant_id, id, lock=True)
    _expect(obj, "completed", action="reconcile")
    await enforce(db, tenant_id, "work_order_approval", creator_id=obj.completed_by, actor_id=actor.id, actor_is_owner=is_owner_role(actor),
                  branch_id=obj.branch_id, entity_type="production_order", entity_id=str(obj.id))
    units = (obj.reconciliation or {}).get("units", {})
    if units.get("variance") and not (obj.variance_reason or note):
        raise ValidationError("Units produced differ from the plan: give the variance reason before reconciling")
    if note:
        obj.variance_reason = "\n".join(filter(None, [obj.variance_reason, note]))
    obj.status, obj.reconciled_by, obj.reconciled_at = "reconciled", actor.id, datetime.now(UTC)
    await _audit(db, obj, actor.id, "reconcile", "reconciled by supervisor")
    await db.commit()
    return await _read(db, tenant_id, id)


async def close_production_order(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, user_id: uuid.UUID | None) -> ProductionOrderRead:
    obj = await _get(db, tenant_id, id, lock=True)
    _expect(obj, "reconciled", action="close")
    obj.status, obj.closed_at = "closed", datetime.now(UTC)
    await _release_reservations(db, obj, "released")
    await _audit(db, obj, user_id, "close", "closed")
    await db.commit()
    return await _read(db, tenant_id, id)


async def cancel_production_order(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, user_id: uuid.UUID | None, reason: str | None) -> ProductionOrderRead:
    obj = await _get(db, tenant_id, id, lock=True)
    _expect(obj, *OPEN, action="cancel")
    if not (reason or "").strip():
        raise ValidationError("Say why the work order is cancelled")
    obj.status, obj.cancelled_at, obj.cancel_reason = "cancelled", datetime.now(UTC), reason.strip()
    await _release_reservations(db, obj, "released")
    await _audit(db, obj, user_id, "cancel", f"cancelled: {reason.strip()}")
    await db.commit()
    return await _read(db, tenant_id, id)


async def delete_production_order(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> None:
    obj = await _get(db, tenant_id, id)
    if obj.status != "draft":
        raise ConflictError("Only a draft work order can be deleted; cancel it instead")
    await ProductionOrderRepository(db).delete(obj)
    await db.commit()
