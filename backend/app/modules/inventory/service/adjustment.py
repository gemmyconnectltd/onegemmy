"""Stock adjustments: a reasoned increase or decrease of one item in one place, as a document.

- Stock moves only when the adjustment is posted. Posting writes one stock movement (with the balance before and after, set by the
  database), the journal (Inventory against Inventory Adjustment, or Opening Balance Equity for opening stock) and the audit entry.
- Where the business requires approval for stock adjustments (Business Settings › Approvals), an adjustment by someone without
  approval authority waits in Approvals and is posted when approved there. A manufacturer's adjustments always wait for approval.
- Quantities may be entered in a package (2 Cartons): the document keeps what was entered and its base quantity (12 Pieces).
- Branch isolation: the change lands in a warehouse of the person's own branch (stock_target refuses any other).
"""
import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import Integer, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.stock_context import set_reason
from app.modules.audit.service import record_audit
from app.modules.inventory.models.packaging import ADJUSTMENT_REASONS, StockAdjustment
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.variant import ProductVariant
from app.modules.inventory.service.packaging import dec, describe, packages_for, resolve

ZERO = Decimal(0)
REASON_LABEL = {"damaged": "Damaged", "expired": "Expired", "lost": "Lost", "theft": "Theft", "found": "Found", "count_correction": "Count correction",
                "opening_stock": "Opening stock", "internal_use": "Internal use", "sample": "Sample or gift",
                "spillage": "Spilled or broken", "preparation_waste": "Preparation waste", "returned_food": "Sent back by a guest", "other": "Other"}
# The stock ledger's movement type for each reason (the movement history filters on these).
MOVEMENT_FOR = {"damaged": "damage", "expired": "damage", "opening_stock": "opening"}
DECREASE_ONLY = {"damaged", "expired", "lost", "theft", "internal_use", "sample", "spillage", "preparation_waste", "returned_food"}
INCREASE_ONLY = {"found", "opening_stock"}


def _plain(value) -> str:
    return format(dec(value).normalize(), "f")


def to_dict(a: StockAdjustment, base_unit: str | None = None) -> dict:
    sign = 1 if a.direction == "increase" else -1
    entered = (f"{_plain(a.package_quantity)} {a.unit_name} ({_plain(a.quantity)} {base_unit or 'units'})" if a.package_quantity is not None
               else f"{_plain(a.quantity)} {base_unit or 'units'}")
    return {
        "id": a.id, "number": a.number, "product_id": a.product_id, "variant_id": a.variant_id, "product_name": a.product_name,
        "warehouse_id": a.warehouse_id, "warehouse": a.warehouse.name if a.warehouse else None, "branch_id": a.branch_id,
        "direction": a.direction, "quantity": float(a.quantity), "signed_quantity": float(sign * dec(a.quantity)), "base_unit": base_unit,
        "packaging_id": a.packaging_id, "unit_name": a.unit_name, "units_per_package": float(a.units_per_package) if a.units_per_package is not None else None,
        "package_quantity": float(a.package_quantity) if a.package_quantity is not None else None, "entered": entered,
        "reason": a.reason, "reason_label": REASON_LABEL.get(a.reason, a.reason), "note": a.note, "attachment_url": a.attachment_url, "status": a.status,
        "stock_before": float(a.stock_before) if a.stock_before is not None else None, "stock_after": float(a.stock_after) if a.stock_after is not None else None,
        "unit_cost": float(a.unit_cost) if a.unit_cost is not None else None, "cost_value": float(a.value) if a.value is not None else None,
        "approval_request_id": a.approval_request_id, "requested_by": a.requested_by, "requested_by_name": a.requested_by_name,
        "decided_by": a.decided_by, "decided_by_name": a.decided_by_name, "decided_at": a.decided_at, "decision_note": a.decision_note,
        "posted_at": a.posted_at, "created_at": a.created_at,
        # Approved, but posting failed (e.g. not enough stock by then): the approver can try again.
        "posting_failed": a.status == "pending" and (a.decision_note or "").startswith("Approved, but"),
    }


async def _number(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    top = (await db.execute(select(func.max(cast(func.substring(StockAdjustment.number, 5), Integer))).where(
        StockAdjustment.tenant_id == tenant_id, StockAdjustment.number.like("ADJ-%")))).scalar_one() or 0
    return f"ADJ-{top + 1:05d}"


async def _item(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, variant_id: uuid.UUID | None) -> tuple[Product, ProductVariant | None]:
    from app.modules.inventory.repository import ProductRepository
    await ProductRepository(db).lock_stock(tenant_id, {product_id}, {variant_id} if variant_id else set())
    product = (await db.execute(select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id))).unique().scalar_one_or_none()
    if product is None:
        raise NotFoundError("Product not found")
    variant = None
    if variant_id:
        variant = await db.get(ProductVariant, variant_id)
        if variant is None or variant.product_id != product.id:
            raise ValidationError("That variant doesn't belong to this product")
    elif product.has_variants:
        raise ValidationError(f"{product.name} has variants: choose which one to adjust")
    if (product.item_type or "finished_good") == "service":
        raise ValidationError("A service has no stock to adjust")
    return product, variant


async def _target(db, tenant_id, user, branch_id, product, variant, warehouse_id, delta: Decimal):
    """Where the change lands and what it does there: (before, after, new company total, warehouse)."""
    from app.modules.inventory.service.product import stock_target
    target = variant if variant is not None else product
    before, after, total, place = await stock_target(db, tenant_id, branch_id, (product.id, variant.id if variant else None), "restock",
                                                     float(delta), target.stock, warehouse_id, user)
    if after < 0:
        raise ValidationError(f"Only {_plain(before)} {product.unit.name if product.unit else 'units'} of {product.name} are there to take out")
    return before, after, total, place


async def preview(db: AsyncSession, user, branch_id: uuid.UUID | None, data: dict) -> dict:
    """The stock before and after, without changing anything (for the form)."""
    tenant_id = user.tenant_id
    product, variant = await _item(db, tenant_id, data["product_id"], data.get("variant_id"))
    quantity, *_ = await _quantity(db, tenant_id, product, data)
    delta = quantity if data["direction"] == "increase" else -quantity
    before, after, _, place = await _target(db, tenant_id, user, branch_id, product, variant, data.get("warehouse_id"), delta)
    await db.rollback()  # the row locks only
    packs = (await packages_for(db, tenant_id, [product.id])).get(product.id, [])
    unit = product.unit.name if product.unit else None
    return {"before": float(before), "after": float(after), "change": float(delta), "base_unit": unit, "warehouse_id": place,
            "before_display": describe(before, packs, unit), "after_display": describe(after, packs, unit),
            "cost_value": float((delta * dec((variant.cost if variant is not None and variant.cost else product.cost) or 0)).quantize(Decimal("0.01")))}


async def _quantity(db, tenant_id, product, data) -> tuple[Decimal, object, Decimal | None]:
    if data.get("packaging_id"):
        pack = await resolve(db, tenant_id, product.id, data["packaging_id"], purpose="count")
        entered = dec(data["quantity"])
        return entered * dec(pack.units_per_package), pack, entered
    return dec(data["quantity"]), None, None


async def create(db: AsyncSession, user, branch_id: uuid.UUID | None, data: dict) -> dict:
    from app.core.sod import is_manufacturer
    from app.modules.approvals.service import can_decide, create_request, rule_on
    tenant_id = user.tenant_id
    reason, direction = data["reason"], data["direction"]
    if reason not in ADJUSTMENT_REASONS:
        raise ValidationError("Choose a reason for the adjustment")
    if direction == "increase" and reason in DECREASE_ONLY:
        raise ValidationError(f"{REASON_LABEL[reason]} takes stock out: choose Decrease")
    if direction == "decrease" and reason in INCREASE_ONLY:
        raise ValidationError(f"{REASON_LABEL[reason]} adds stock: choose Increase")
    note = (data.get("note") or "").strip() or None
    if reason in ("other", "count_correction") and (note is None or len(note) < 5):
        raise ValidationError("Explain the adjustment in a note of at least 5 characters")
    if dec(data["quantity"]) <= 0:
        raise ValidationError("The quantity must be above zero")
    product, variant = await _item(db, tenant_id, data["product_id"], data.get("variant_id"))
    quantity, pack, entered = await _quantity(db, tenant_id, product, data)
    if quantity != quantity.quantize(Decimal("0.001")):
        raise ValidationError("The quantity can have at most 3 decimal places in the base unit")
    if product.tracks_serials and quantity != quantity.to_integral_value():
        raise ValidationError("Serial-numbered items are adjusted in whole units")
    delta = quantity if direction == "increase" else -quantity
    before, after, _, place = await _target(db, tenant_id, user, branch_id, product, variant, data.get("warehouse_id"), delta)
    manufacturer = await is_manufacturer(db, tenant_id)
    if manufacturer and not (data.get("attachment_url") or "").strip():
        raise ValidationError("Attach the evidence for this stock adjustment (count sheet, photo or delivery note)")
    from app.modules.inventory.service.branch_stock import warehouse_branch
    name = product.name + (f" · {' / '.join(variant.attributes.values())}" if variant is not None and variant.attributes else "")
    adj = StockAdjustment(tenant_id=tenant_id, number=await _number(db, tenant_id), product_id=product.id, variant_id=variant.id if variant else None,
                          product_name=name[:255], warehouse_id=place, branch_id=(await warehouse_branch(db, tenant_id, place)) if place else branch_id,
                          direction=direction, quantity=quantity, packaging_id=pack.id if pack else None, unit_name=pack.name if pack else None,
                          units_per_package=pack.units_per_package if pack else None, package_quantity=entered, reason=reason, note=note,
                          attachment_url=(data.get("attachment_url") or "").strip() or None, status="pending",
                          requested_by=user.id, requested_by_name=user.full_name or user.email)
    db.add(adj)
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=adj.requested_by_name, action="stock_adjustment.create",
                       entity_type="stock_adjustment", entity_id=str(adj.id), summary=f"Stock adjustment {adj.number}: {'+' if delta > 0 else ''}{_plain(delta)} {name}",
                       changes={"reason": reason, "quantity": str(delta), "before": str(before), "after": str(after)})
    needs_approval = manufacturer or (await rule_on(db, tenant_id, "stock_adjustment") and not can_decide(user))
    unit = product.unit.name if product.unit else "units"
    if not needs_approval:
        await _post(db, adj, user.id, user.full_name or user.email, user)
        await db.commit()
        return await get(db, user, adj.id)
    label = f"{_plain(entered)} {pack.name}" if pack is not None else f"{_plain(quantity)} {unit}"
    request = await create_request(db, user, kind="stock_adjustment", subject_id=product.id, branch_id=adj.branch_id,
                                   reason=f"{REASON_LABEL[reason]}" + (f": {note}" if note else ""),
                                   payload={"adjustment_id": str(adj.id), "number": adj.number, "variant_id": str(variant.id) if variant else None,
                                            "warehouse_id": str(place) if place else None, "direction": direction, "quantity": str(quantity),
                                            "quantity_label": label, "stock_before": float(before), "stock_after": float(after),
                                            "evidence_url": adj.attachment_url, "opening_balance": reason == "opening_stock"})
    adj = await db.get(StockAdjustment, adj.id)  # create_request committed
    adj.approval_request_id = request.id
    await db.commit()
    return await get(db, user, adj.id)


async def _post(db: AsyncSession, adj: StockAdjustment, actor_id: uuid.UUID | None, actor_name: str | None, actor=None) -> None:
    """Move the stock and the books. Runs at the moment of posting: the balance is read again, so it never goes below zero."""
    from app.modules.inventory.service.product import (
        _where,
        post_stock_value_change,
        record_product_change,
    )
    if adj.status != "pending":
        raise ConflictError(f"This adjustment was already {adj.status}")
    product, variant = await _item(db, adj.tenant_id, adj.product_id, adj.variant_id)
    delta = dec(adj.quantity) if adj.direction == "increase" else -dec(adj.quantity)
    before, after, total, place = await _target(db, adj.tenant_id, None, adj.branch_id, product, variant, adj.warehouse_id, delta)
    label = f"Stock adjustment {adj.number} ({REASON_LABEL.get(adj.reason, adj.reason)})"
    held = ZERO
    if variant is None:
        from app.modules.manufacturing.service.batches import adjust_batches
        # Stock found of a batch-tracked product waits for inspection (it is not sellable yet); stock lost leaves released batches first.
        held = await adjust_batches(db, adj.tenant_id, product, delta, actor_id, label, adj.id)
    set_reason(MOVEMENT_FOR.get(adj.reason, "adjustment"), reference_type="stock_adjustment", reference_id=adj.id, reference_number=adj.number,
               note=(f"{REASON_LABEL.get(adj.reason, adj.reason)}" + (f": {adj.note}" if adj.note else ""))[:500], warehouse_id=place)
    target = variant if variant is not None else product
    target.stock = dec(total) - held
    await db.flush()
    from app.modules.inventory.service import lots
    await lots.stock_went_down(db, adj.tenant_id, product, variant.id if variant is not None else None, -delta, user_id=actor_id, reason=label,
                               branch_id=adj.branch_id, warehouse_id=place, expired_first=adj.reason == "expired",
                               reference_type="stock_adjustment", reference_id=adj.id)
    cost = dec((variant.cost if variant is not None and variant.cost else product.cost) or 0)
    moved = delta - held
    if moved:
        await post_stock_value_change(db, adj.tenant_id, actor or SimpleNamespace(id=actor_id), product.name, moved, cost, f"{adj.number}: {REASON_LABEL.get(adj.reason, adj.reason)}",
                                      product.item_type, opening_balance=adj.reason == "opening_stock", warehouse_id=place)
    now = datetime.now(UTC)
    adj.status, adj.stock_before, adj.stock_after, adj.unit_cost, adj.value, adj.posted_at = "posted", before, after, cost, (moved * cost).quantize(Decimal("0.01")), now
    adj.warehouse_id = place
    if adj.decided_by is None:
        adj.decided_by, adj.decided_by_name, adj.decided_at = actor_id, actor_name, now
    await record_product_change(db, product, "product.adjusted", {"stock": before}, {"stock": after}, actor, reason=label, notes=adj.note,
                                variant_id=str(variant.id) if variant else None, adjustment=adj.number, **(await _where(db, place)))
    await record_audit(db, tenant_id=adj.tenant_id, actor_user_id=actor_id, actor_name=actor_name, action="stock_adjustment.post", entity_type="stock_adjustment",
                       entity_id=str(adj.id), summary=f"Stock adjustment {adj.number} posted: {_plain(before)} → {_plain(after)}",
                       changes={"before": str(before), "after": str(after), "held_for_inspection": str(held)})
    await db.flush()


async def post_approved(db: AsyncSession, request) -> None:
    """Approvals › approve: post the adjustment the request is for."""
    adj = (await db.execute(select(StockAdjustment).where(StockAdjustment.id == uuid.UUID(str(request.payload["adjustment_id"])),
                                                           StockAdjustment.tenant_id == request.tenant_id).with_for_update(of=StockAdjustment))).unique().scalar_one_or_none()
    if adj is None:
        raise NotFoundError("The stock adjustment no longer exists")
    adj.decided_by, adj.decided_by_name, adj.decided_at, adj.decision_note = request.decided_by, request.decided_by_name, request.decided_at, request.decision_note
    await _post(db, adj, request.decided_by, request.decided_by_name)


async def follow_request(db: AsyncSession, request) -> None:
    adj = (await db.execute(select(StockAdjustment).where(StockAdjustment.id == uuid.UUID(str(request.payload["adjustment_id"])),
                                                           StockAdjustment.tenant_id == request.tenant_id))).unique().scalar_one_or_none()
    if adj is None or adj.status != "pending":
        return
    if request.status in ("rejected", "cancelled"):
        adj.status = request.status
        adj.decided_by, adj.decided_by_name, adj.decided_at, adj.decision_note = request.decided_by, request.decided_by_name, request.decided_at or datetime.now(UTC), request.decision_note
    elif request.status == "approved" and getattr(request, "execution_status", None) == "failed":
        adj.decision_note = f"Approved, but it could not be posted: {request.execution_error}"[:2000]


async def decide(db: AsyncSession, user, id: uuid.UUID, approve: bool, note: str | None) -> dict:
    from app.modules.approvals.service import decide as decide_request
    adj = await _one(db, user, id)
    if adj.status != "pending" or adj.approval_request_id is None:
        raise ConflictError(f"This adjustment was already {adj.status}")
    await decide_request(db, user, adj.approval_request_id, approve=approve, note=note)
    return await get(db, user, id)


async def retry(db: AsyncSession, user, id: uuid.UUID) -> dict:
    from app.modules.approvals.service import retry_execution
    adj = await _one(db, user, id)
    if adj.approval_request_id is None:
        raise ConflictError("This adjustment has no approval to carry out")
    await retry_execution(db, user, adj.approval_request_id)
    return await get(db, user, id)


async def cancel(db: AsyncSession, user, id: uuid.UUID) -> dict:
    from app.modules.approvals.service import cancel as cancel_request
    adj = await _one(db, user, id)
    if adj.status != "pending":
        raise ConflictError(f"This adjustment was already {adj.status}")
    if adj.requested_by != user.id and not user.is_superuser:
        raise ForbiddenError("Only the person who raised it can withdraw an adjustment")
    if adj.approval_request_id is not None:
        await cancel_request(db, user, adj.approval_request_id)
    else:
        adj.status = "cancelled"
        await db.commit()
    return await get(db, user, id)


# ── Reading ────────────────────────────────────────────────────────────────────

async def _allowed(db, user, branch_id) -> set[uuid.UUID] | None:
    from app.modules.inventory.service.branch_stock import viewing_warehouses, visible_warehouses
    return await viewing_warehouses(db, user, branch_id) if branch_id is not None else await visible_warehouses(db, user)


async def _one(db: AsyncSession, user, id: uuid.UUID) -> StockAdjustment:
    adj = (await db.execute(select(StockAdjustment).where(StockAdjustment.id == id, StockAdjustment.tenant_id == user.tenant_id)
                            .execution_options(populate_existing=True))).unique().scalar_one_or_none()
    if adj is None:
        raise NotFoundError("Stock adjustment not found")
    allowed = await _allowed(db, user, None)
    if allowed is not None and adj.warehouse_id not in allowed:
        raise ForbiddenError("This adjustment belongs to another branch")
    return adj


async def _units(db, ids) -> dict:
    if not ids:
        return {}
    return {p.id: (p.unit.name if p.unit else None) for p in (await db.execute(select(Product).where(Product.id.in_(ids)))).unique().scalars()}


async def get(db: AsyncSession, user, id: uuid.UUID) -> dict:
    adj = await _one(db, user, id)
    return to_dict(adj, (await _units(db, {adj.product_id})).get(adj.product_id))


async def list_adjustments(db: AsyncSession, user, branch_id: uuid.UUID | None, *, status: str | None, direction: str | None, reason: str | None,
                           product_id: uuid.UUID | None, warehouse_id: uuid.UUID | None, search: str | None, from_date: date | None, to_date: date | None,
                           offset: int, limit: int) -> tuple[list[dict], int, dict]:
    stmt = select(StockAdjustment).where(StockAdjustment.tenant_id == user.tenant_id)
    allowed = await _allowed(db, user, branch_id)
    if allowed is not None:
        stmt = stmt.where(StockAdjustment.warehouse_id.in_(allowed or {None}))
    if branch_id is not None and allowed is None:
        stmt = stmt.where(StockAdjustment.branch_id == branch_id)
    for col, value in ((StockAdjustment.status, status), (StockAdjustment.direction, direction), (StockAdjustment.reason, reason),
                       (StockAdjustment.product_id, product_id), (StockAdjustment.warehouse_id, warehouse_id)):
        if value:
            stmt = stmt.where(col == value)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(StockAdjustment.number.ilike(like), StockAdjustment.product_name.ilike(like)))
    if from_date:
        stmt = stmt.where(StockAdjustment.created_at >= datetime.combine(from_date, time.min, UTC))
    if to_date:
        stmt = stmt.where(StockAdjustment.created_at <= datetime.combine(to_date, time.max, UTC))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    sub = stmt.subquery()
    sums = (await db.execute(select(sub.c.status, sub.c.direction, func.count(), func.coalesce(func.sum(sub.c.value), 0))
                             .group_by(sub.c.status, sub.c.direction))).all() if total else []
    summary = {"pending": 0, "posted": 0, "rejected": 0, "cancelled": 0, "increase_cost_value": 0.0, "decrease_cost_value": 0.0}
    for st, direction_, n, value in sums:
        if st in summary:
            summary[st] += n
        if st == "posted":
            summary["increase_cost_value" if direction_ == "increase" else "decrease_cost_value"] += float(value or 0)
    rows = (await db.execute(stmt.order_by(StockAdjustment.created_at.desc(), StockAdjustment.number.desc()).offset(offset).limit(limit))).unique().scalars().all()
    units = await _units(db, {r.product_id for r in rows})
    return [to_dict(r, units.get(r.product_id)) for r in rows], total, summary
