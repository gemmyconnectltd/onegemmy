"""Production batches: the quality release gate, batch stock and traceability.

The one rule everything rests on: `Product.stock` is *released, available* stock. A work order's output goes into a batch on hold
(`qty_on_hold`, status pending_inspection) and is not added to `Product.stock`; only a release moves quantity into it. Every path that
sells, invoices, transfers or issues stock already draws on `Product.stock` (and on the warehouse ledger built from it), so none of them
can touch unreleased stock, whether called from the screens or straight through the API.

For a batch-tracked SKU, `Product.stock` is also the sum of its batches' released `quantity_remaining`; a sale line takes its quantity
from released batches, first-expiry-first-out then first-in-first-out, or from a batch picked by hand, and records which ones
(`BatchAllocation`) so a recall can follow every unit to the customer.

Every change of a batch is a `BatchEvent` (before/after quantities, who, when, why, reference) and every change that moves value posts
exactly one journal, with the batch/event as its unique source reference.
"""
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.stock_context import set_reason
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.quality import BatchAllocation, BatchEvent, QualityCheck
from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile

ZERO = Decimal(0)
HELD = ("pending_inspection", "quarantined", "rework")
RELEASE_PERMISSION = "quality:release"


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _n(value) -> str:
    """A quantity as people write it: 30, 2.5 (not 30.000)."""
    return f"{float(value or 0):g}"


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


# ── What is batch-tracked ────────────────────────────────────────────────────

async def tracked_profile(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID | None) -> ManufacturingSkuProfile | None:
    if product_id is None:
        return None
    return (await db.execute(select(ManufacturingSkuProfile).where(
        ManufacturingSkuProfile.tenant_id == tenant_id, ManufacturingSkuProfile.product_id == product_id,
        ManufacturingSkuProfile.batch_tracking.is_(True), ManufacturingSkuProfile.is_active.is_(True)))).unique().scalar_one_or_none()


async def is_tracked(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID | None) -> bool:
    return await tracked_profile(db, tenant_id, product_id) is not None


# ── The batch ledger ─────────────────────────────────────────────────────────

def _event(db: AsyncSession, batch: InventoryBatch, kind: str, quantity: Decimal, *, avail_before: Decimal, hold_before: Decimal,
           from_status: str | None, user_id: uuid.UUID | None, reason: str | None = None, reference_type: str | None = None,
           reference_id: uuid.UUID | None = None) -> BatchEvent:
    event = BatchEvent(id=uuid.uuid4(), tenant_id=batch.tenant_id, batch_id=batch.id, kind=kind, from_status=from_status, to_status=batch.status,
                       quantity=quantity, available_before=avail_before, available_after=_d(batch.quantity_remaining), hold_before=hold_before,
                       hold_after=_d(batch.qty_on_hold), branch_id=batch.branch_id, reason=reason, reference_type=reference_type,
                       reference_id=reference_id, user_id=user_id, created_at=datetime.now(UTC))  # the real moment: several can happen in one save
    db.add(event)
    return event


async def next_batch_number(db: AsyncSession, tenant_id: uuid.UUID, sku: str | None, day: date) -> str:
    prefix = f"{(sku or 'BATCH').strip().upper().replace(' ', '')[:60]}-{day:%Y%m%d}-"
    taken = (await db.execute(select(InventoryBatch.batch_number).where(InventoryBatch.tenant_id == tenant_id,
                                                                        InventoryBatch.batch_number.like(f"{prefix}%")))).scalars().all()
    seq = max((int(n[len(prefix):]) for n in taken if n[len(prefix):].isdigit()), default=0) + 1
    return f"{prefix}{seq:03d}"


async def _lock(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID) -> InventoryBatch:
    batch = (await db.execute(select(InventoryBatch).where(InventoryBatch.id == batch_id, InventoryBatch.tenant_id == tenant_id)
                              .with_for_update(of=InventoryBatch).execution_options(populate_existing=True))).unique().scalar_one_or_none()
    if batch is None:
        raise NotFoundError("Batch not found")
    return batch


async def _post(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID | None, *, type: str, description: str, reference: str,
                lines: list[tuple[str, str, str, Decimal, str]], branch_id: uuid.UUID | None = None) -> None:
    from app.modules.accounting.service.transaction import post_journal
    if all(_money(_d(a)) == 0 for *_, a, _ in lines):
        return
    await post_journal(db, tenant_id, user_id, type=type, description=description[:500], lines=lines, branch_id=branch_id,
                       client_reference=reference[:50])


# ── Producing a batch (called when a work order is completed) ────────────────

async def create_production_batch(db: AsyncSession, *, tenant_id: uuid.UUID, product: Product, order, quantity: int, unit_cost: Decimal,
                                  user_id: uuid.UUID | None, expiry_days: int | None) -> InventoryBatch:
    today = datetime.now(UTC).date()
    batch = InventoryBatch(
        id=uuid.uuid4(), tenant_id=tenant_id, product_id=product.id, batch_number=await next_batch_number(db, tenant_id, product.sku, today),
        quantity=quantity, quantity_remaining=0, qty_on_hold=quantity, qty_rejected=0, unit_cost=unit_cost, status="pending_inspection",
        source="production", branch_id=order.branch_id, production_order_id=order.id, shift=order.shift, operator_id=order.operator_id,
        produced_by=user_id, manufactured_date=today,
        expiry_date=date.fromordinal(today.toordinal() + expiry_days) if expiry_days else None,
        notes=f"Produced by work order {order.order_number}",
    )
    db.add(batch)
    await db.flush()
    _event(db, batch, "output", _d(quantity), avail_before=ZERO, hold_before=ZERO, from_status=None, user_id=user_id,
           reason="Produced: waiting for quality inspection", reference_type="production_order", reference_id=order.id)
    return batch


# ── Quality checks ───────────────────────────────────────────────────────────

async def record_check(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID, data: dict, user_id: uuid.UUID | None) -> QualityCheck:
    batch = await _lock(db, tenant_id, batch_id)
    if batch.status == "rejected":
        raise ConflictError("This batch was rejected; no further checks can be recorded")
    result = data.get("result") or "pending"
    if result not in ("pending", "pass", "fail"):
        raise ValidationError("A check result is pending, pass or fail")
    check = QualityCheck(tenant_id=tenant_id, batch_id=batch.id, recorded_by=user_id, **{**data, "result": result})
    db.add(check)
    await db.flush()
    if result == "fail" and check.required:
        await _hold(db, batch, user_id, f"Required check failed: {check.name}", automatic=True)
    return check


async def update_check(db: AsyncSession, tenant_id: uuid.UUID, check_id: uuid.UUID, data: dict, user_id: uuid.UUID | None) -> QualityCheck:
    check = (await db.execute(select(QualityCheck).where(QualityCheck.id == check_id, QualityCheck.tenant_id == tenant_id))).scalar_one_or_none()
    if check is None:
        raise NotFoundError("Quality check not found")
    if check.result != "pending":
        raise ConflictError("A recorded result is history: record a new check (a re-test) instead of changing it")
    batch = await _lock(db, tenant_id, check.batch_id)
    for field, value in data.items():
        setattr(check, field, value)
    check.reviewer_id = check.reviewer_id or user_id
    await db.flush()
    if check.result == "fail" and check.required:
        await _hold(db, batch, user_id, f"Required check failed: {check.name}", automatic=True)
    return check


async def hold_overdue(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """A required check still pending after its due time puts its batch on hold. Run whenever batches are listed or released."""
    now = datetime.now(UTC)
    ids = (await db.execute(select(QualityCheck.batch_id).join(InventoryBatch, InventoryBatch.id == QualityCheck.batch_id).where(
        QualityCheck.tenant_id == tenant_id, QualityCheck.required.is_(True), QualityCheck.result == "pending",
        QualityCheck.due_at.is_not(None), QualityCheck.due_at < now, InventoryBatch.status == "pending_inspection").distinct())).scalars().all()
    for batch_id in ids:
        await _hold(db, await _lock(db, tenant_id, batch_id), None, "A required check is overdue", automatic=True)
    return len(ids)


async def _release_blockers(db: AsyncSession, batch: InventoryBatch) -> str | None:
    checks = (await db.execute(select(QualityCheck).where(QualityCheck.batch_id == batch.id))).scalars().all()
    required = [c for c in checks if c.required]
    if not required:
        return "No required quality check is recorded for this batch. Record the checks before releasing it."
    if failed := [c.name for c in required if c.result == "fail"]:
        return f"Required checks failed: {', '.join(failed)}. Reject, rework, or record a passing re-test first."
    if pending := [c.name for c in required if c.result != "pass"]:
        return f"Required checks are not passed yet: {', '.join(pending)}."
    return None


# ── Status changes ───────────────────────────────────────────────────────────

async def _batch_warehouse(db: AsyncSession, batch: InventoryBatch) -> uuid.UUID | None:
    """The warehouse of the batch's own branch: a release puts the batch there and a hold takes it from there, whoever presses the button.
    None (the person's own branch, as before) for a business without warehouses or a branch without one."""
    from app.modules.inventory.service.branch_stock import NoBranchWarehouse, selling_warehouse
    try:
        return await selling_warehouse(db, batch.tenant_id, batch.branch_id)
    except NoBranchWarehouse:
        return None


async def _pull_back(db: AsyncSession, batch: InventoryBatch, user_id: uuid.UUID | None, reason: str) -> Decimal:
    """Take a released batch's remaining stock back out of available stock (a recall or quarantine after release)."""
    qty = _d(batch.quantity_remaining)
    if qty <= 0:
        return ZERO
    product = (await db.execute(select(Product).where(Product.id == batch.product_id).with_for_update(of=Product)
                                .execution_options(populate_existing=True))).unique().scalar_one()
    if _d(product.stock) < qty:
        raise ConflictError(f"Only {_n(product.stock)} of '{product.name}' is still in stock; the rest has left the store. Recall it from the customers.")
    set_reason("quality_hold", reference_type="batch", reference_id=batch.id, reference_number=batch.batch_number, note=reason[:200],
               warehouse_id=await _batch_warehouse(db, batch))
    product.stock = _d(product.stock) - qty
    batch.quantity_remaining = 0
    batch.qty_on_hold = _d(batch.qty_on_hold) + qty
    value = _money(qty * _d(batch.unit_cost))
    await _post(db, batch.tenant_id, user_id, type="adjustment", description=f"Batch {batch.batch_number} put on hold: {reason}",
                reference=f"hold:{batch.id}:{uuid.uuid4().hex[:8]}", branch_id=batch.branch_id,
                lines=[("1230", "Finished Goods on Hold (QC)", "debit", value, f"Batch {batch.batch_number} on hold"),
                       ("1200", "Inventory", "credit", value, f"Batch {batch.batch_number} taken out of available stock")])
    return qty


async def _hold(db: AsyncSession, batch: InventoryBatch, user_id: uuid.UUID | None, reason: str, *, automatic: bool = False) -> None:
    if batch.status in ("quarantined", "rejected"):
        return
    before = (_d(batch.quantity_remaining), _d(batch.qty_on_hold), batch.status)
    moved = await _pull_back(db, batch, user_id, reason)
    batch.status = "quarantined"
    _event(db, batch, "hold", moved, avail_before=before[0], hold_before=before[1], from_status=before[2], user_id=user_id,
           reason=("Automatic: " if automatic else "") + reason)
    await _audit(db, batch, user_id, "batch.hold", f"Batch {batch.batch_number} put on hold: {reason}", before[2])


async def _audit(db: AsyncSession, batch: InventoryBatch, user_id, action: str, summary: str, from_status: str | None, **extra) -> None:
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=batch.tenant_id, actor_user_id=user_id, actor_name=None, action=action, entity_type="batch",
                       entity_id=str(batch.id), summary=summary, changes={"from": from_status, "to": batch.status, **extra})


async def hold(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID, user, reason: str) -> InventoryBatch:
    if not (reason or "").strip():
        raise ValidationError("Say why the batch is put on hold")
    batch = await _lock(db, tenant_id, batch_id)
    if batch.status == "rejected":
        raise ConflictError("A rejected batch cannot be put on hold")
    if batch.status == "quarantined":
        raise ConflictError("This batch is already on hold")
    await _hold(db, batch, user.id, reason.strip())
    return batch


def _can_release(user) -> bool:
    from app.core.sod import is_owner
    return is_owner(user) or RELEASE_PERMISSION in (getattr(user, "permissions_names", None) or [])


async def release(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID, user, quantity: Decimal | None = None,
                  reason: str | None = None) -> InventoryBatch:
    """Release held quantity into available stock: only a user with quality:release, never the person who produced the batch, and only
    when every required check has passed. Posts Dr Inventory / Cr Finished Goods on Hold for exactly the released quantity."""
    from app.core.sod import enforce, is_owner_role
    if not _can_release(user):
        raise ForbiddenError(f"Permission required: {RELEASE_PERMISSION}")
    await hold_overdue(db, tenant_id)
    batch = await _lock(db, tenant_id, batch_id)
    if batch.status not in HELD:
        raise ConflictError(f"Only a batch on hold can be released (this one is {batch.status.replace('_', ' ')})")
    await enforce(db, tenant_id, "batch_release", creator_id=batch.produced_by, actor_id=user.id, actor_is_owner=is_owner_role(user),
                  branch_id=batch.branch_id, entity_type="batch", entity_id=str(batch.id))
    if blocker := await _release_blockers(db, batch):
        raise ValidationError(blocker)
    on_hold = _d(batch.qty_on_hold)
    qty = on_hold if quantity is None else _d(quantity)
    if qty <= 0 or qty > on_hold:
        raise ValidationError(f"Release between 1 and {_n(on_hold)}")
    product = (await db.execute(select(Product).where(Product.id == batch.product_id, Product.tenant_id == tenant_id).with_for_update(of=Product)
                                .execution_options(populate_existing=True))).unique().scalar_one()
    before = (_d(batch.quantity_remaining), on_hold, batch.status)
    # The product's cost becomes the weighted cost of what is available after the release (COGS itself uses each batch's own cost).
    stock = _d(product.stock)
    if stock + qty > 0:
        product.cost = _money((stock * _d(product.cost) + qty * _d(batch.unit_cost)) / (stock + qty))
    set_reason("release", reference_type="batch", reference_id=batch.id, reference_number=batch.batch_number, note="Released by quality",
               warehouse_id=await _batch_warehouse(db, batch))
    product.stock = stock + qty
    batch.qty_on_hold = on_hold - qty
    batch.quantity_remaining = _d(batch.quantity_remaining) + qty
    batch.status = "released" if batch.qty_on_hold == 0 else batch.status
    event = _event(db, batch, "release", qty, avail_before=before[0], hold_before=before[1], from_status=before[2], user_id=user.id,
                   reason=reason or "Released after quality checks", reference_type="batch", reference_id=batch.id)
    value = _money(qty * _d(batch.unit_cost))
    await _post(db, tenant_id, user.id, type="adjustment", description=f"Batch {batch.batch_number} released ({_n(qty)})",
                reference=f"rel:{event.id}", branch_id=batch.branch_id,
                lines=[("1200", "Inventory", "debit", value, f"Batch {batch.batch_number} released to available stock"),
                       ("1230", "Finished Goods on Hold (QC)", "credit", value, f"Batch {batch.batch_number} released")])
    await _audit(db, batch, user.id, "batch.release", f"Batch {batch.batch_number}: {_n(qty)} released", before[2], quantity=str(qty))
    return batch


async def reject(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID, user, reason: str) -> InventoryBatch:
    """Scrap everything held (and anything still available, pulled back first): Dr Production Loss / Cr Finished Goods on Hold."""
    if not (reason or "").strip():
        raise ValidationError("A reason is required to reject a batch")
    batch = await _lock(db, tenant_id, batch_id)
    if batch.status == "rejected":
        raise ConflictError("This batch is already rejected")
    before = (_d(batch.quantity_remaining), _d(batch.qty_on_hold), batch.status)
    await _pull_back(db, batch, user.id, reason)
    qty = _d(batch.qty_on_hold)
    batch.qty_rejected = _d(batch.qty_rejected) + qty
    batch.qty_on_hold = 0
    batch.status = "rejected"
    event = _event(db, batch, "reject", qty, avail_before=before[0], hold_before=before[1], from_status=before[2], user_id=user.id,
                   reason=reason.strip())
    value = _money(qty * _d(batch.unit_cost))
    await _post(db, tenant_id, user.id, type="adjustment", description=f"Batch {batch.batch_number} rejected: {reason.strip()}",
                reference=f"rej:{event.id}", branch_id=batch.branch_id,
                lines=[("5850", "Production Loss / Scrap", "debit", value, f"Batch {batch.batch_number} scrapped"),
                       ("1230", "Finished Goods on Hold (QC)", "credit", value, f"Batch {batch.batch_number} rejected")])
    await _audit(db, batch, user.id, "batch.reject", f"Batch {batch.batch_number} rejected: {reason.strip()}", before[2], quantity=str(qty))
    return batch


async def rework(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID, user, reason: str) -> InventoryBatch:
    """Send the batch for rework. It stays the same batch (its links to the work order, lots and checks are kept), on hold, and comes back
    through inspection: new checks, then release or reject."""
    if not (reason or "").strip():
        raise ValidationError("Say what is being reworked")
    batch = await _lock(db, tenant_id, batch_id)
    if batch.status in ("rejected", "rework"):
        raise ConflictError(f"This batch is already {batch.status}")
    before = (_d(batch.quantity_remaining), _d(batch.qty_on_hold), batch.status)
    moved = await _pull_back(db, batch, user.id, reason)
    batch.status = "rework"
    _event(db, batch, "rework", moved or _d(batch.qty_on_hold), avail_before=before[0], hold_before=before[1], from_status=before[2],
           user_id=user.id, reason=reason.strip())
    await _audit(db, batch, user.id, "batch.rework", f"Batch {batch.batch_number} sent for rework: {reason.strip()}", before[2])
    return batch


# ── Selling from batches (FEFO/FIFO, or a batch picked by hand) ──────────────

async def _released(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> list[InventoryBatch]:
    return list((await db.execute(select(InventoryBatch).where(
        InventoryBatch.tenant_id == tenant_id, InventoryBatch.product_id == product_id, InventoryBatch.status == "released",
        InventoryBatch.quantity_remaining > 0).order_by(InventoryBatch.expiry_date.asc().nulls_last(), InventoryBatch.manufactured_date.asc().nulls_last(),
                                                        InventoryBatch.created_at, InventoryBatch.batch_number)
        .with_for_update(of=InventoryBatch).execution_options(populate_existing=True))).unique().scalars().all())


async def released_quantity(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> Decimal:
    """Units of a batch-tracked product that may be sold: the remaining quantity of its released batches, nothing else."""
    return _d((await db.execute(select(func.coalesce(func.sum(InventoryBatch.quantity_remaining), 0)).where(
        InventoryBatch.tenant_id == tenant_id, InventoryBatch.product_id == product_id, InventoryBatch.status == "released"))).scalar_one())


async def receive_for_inspection(db: AsyncSession, tenant_id: uuid.UUID, product: Product, quantity: Decimal, user_id: uuid.UUID | None, *,
                                 source: str, contra: tuple[str, str], reason: str, reference: str, branch_id: uuid.UUID | None = None,
                                 unit_cost: Decimal | None = None, batch_number: str | None = None, expiry_date: date | None = None,
                                 manufactured_date: date | None = None, supplier_id: uuid.UUID | None = None,
                                 purchase_order_id: uuid.UUID | None = None) -> InventoryBatch:
    """Finished goods that arrive outside production (received at a warehouse, restocked, found in an approved count, added as a batch)
    never become sellable on arrival: they land in a batch pending inspection, off `Product.stock`, and are released like any
    production batch. Books Dr Finished Goods on Hold / Cr `contra` (Opening Balance Equity, GRNI, Inventory Adjustment…)."""
    quantity = _d(quantity)
    if quantity <= 0:
        raise ValidationError("The quantity must be above zero")
    today = datetime.now(UTC).date()
    cost = _d(product.cost if unit_cost is None else unit_cost)
    batch = InventoryBatch(id=uuid.uuid4(), tenant_id=tenant_id, product_id=product.id, quantity=quantity, quantity_remaining=0,
                           qty_on_hold=quantity, qty_rejected=0, unit_cost=cost, status="pending_inspection", source=source[:20],
                           branch_id=branch_id, produced_by=user_id, manufactured_date=manufactured_date or today, expiry_date=expiry_date,
                           supplier_id=supplier_id, purchase_order_id=purchase_order_id,
                           batch_number=batch_number or await next_batch_number(db, tenant_id, f"{product.sku or 'ITEM'}-{source[:1].upper()}", today),
                           notes=reason[:500])
    db.add(batch)
    await db.flush()
    _event(db, batch, "receive", quantity, avail_before=ZERO, hold_before=ZERO, from_status=None, user_id=user_id,
           reason=f"{reason[:200]}: waiting for quality inspection")
    value = _money(quantity * cost)
    await _post(db, tenant_id, user_id, type="adjustment", description=f"Batch {batch.batch_number} received for inspection: {product.name}",
                reference=f"{reference}"[:50], branch_id=branch_id,
                lines=[("1230", "Finished Goods on Hold (QC)", "debit", value, f"Batch {batch.batch_number} waiting for inspection"),
                       (contra[0], contra[1], "credit", value, reason[:200])])
    await _audit(db, batch, user_id, "batch.received", f"Batch {batch.batch_number} received for inspection ({_n(quantity)})", None, source=source)
    return batch


async def quarantine_unreleased(db: AsyncSession, tenant_id: uuid.UUID) -> list[str]:
    """Backfill: batch-tracked stock that is available but was never inspected (legacy stock, stock adopted from a receipt, batches added
    by hand) goes back to pending inspection, and stock of a tracked SKU held outside any batch becomes a pending batch too. Moves the
    value Inventory → Finished Goods on Hold. Idempotent: a second run finds nothing to move."""
    moved: list[str] = []
    profiles = (await db.execute(select(ManufacturingSkuProfile.product_id).where(
        ManufacturingSkuProfile.tenant_id == tenant_id, ManufacturingSkuProfile.batch_tracking.is_(True),
        ManufacturingSkuProfile.is_active.is_(True)))).scalars().all()
    for product_id in profiles:
        inspected = select(QualityCheck.batch_id).where(QualityCheck.tenant_id == tenant_id)
        batches = (await db.execute(select(InventoryBatch).where(
            InventoryBatch.tenant_id == tenant_id, InventoryBatch.product_id == product_id, InventoryBatch.status == "released",
            InventoryBatch.quantity_remaining > 0, InventoryBatch.id.not_in(inspected)).with_for_update(of=InventoryBatch)
            .execution_options(populate_existing=True))).unique().scalars().all()
        for batch in batches:
            before = (_d(batch.quantity_remaining), _d(batch.qty_on_hold), batch.status)
            qty = await _pull_back(db, batch, None, "Never inspected: back to pending inspection")
            batch.status = "pending_inspection"
            _event(db, batch, "hold", qty, avail_before=before[0], hold_before=before[1], from_status=before[2], user_id=None,
                   reason="Released without a quality record: back to pending inspection")
            await _audit(db, batch, None, "batch.pending", f"Batch {batch.batch_number} sent back to inspection (no quality record)", before[2])
            moved.append(batch.batch_number)
        product = (await db.execute(select(Product).where(Product.id == product_id).with_for_update(of=Product)
                                    .execution_options(populate_existing=True))).unique().scalar_one_or_none()
        if product is None:
            continue
        extra = _d(product.stock) - await released_quantity(db, tenant_id, product_id)
        if extra > 0:
            set_reason("quality_hold", reference_type="product", reference_id=product.id, note="Stock without a batch sent to inspection")
            product.stock = _d(product.stock) - extra
            batch = await receive_for_inspection(db, tenant_id, product, extra, None, source="legacy", contra=("1200", "Inventory"),
                                                 reason="Stock without a batch", reference=f"unbatched:{product.id}:{_n(extra)}")
            moved.append(batch.batch_number)
    return moved


async def void_batch(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID, user, reason: str) -> InventoryBatch:
    """A batch that has been used is never deleted: it is voided, with a reason, and stays in the history. A tracked batch must be empty
    first (sold, rejected or adjusted down), so voiding never makes stock disappear without a journal."""
    if not (reason or "").strip():
        raise ValidationError("Give a reason for voiding this batch")
    batch = await _lock(db, tenant_id, batch_id)
    if batch.status == "void":
        raise ConflictError("This batch is already void")
    if (batch.is_lot or await is_tracked(db, tenant_id, batch.product_id)) and (_d(batch.quantity_remaining) > 0 or _d(batch.qty_on_hold) > 0):
        raise ConflictError("This batch still holds stock. Reject it, or adjust its stock down through an approved adjustment, before voiding it.")
    before = (_d(batch.quantity_remaining), _d(batch.qty_on_hold), batch.status)
    batch.status = "void"
    _event(db, batch, "void", ZERO, avail_before=before[0], hold_before=before[1], from_status=before[2], user_id=user.id, reason=reason.strip()[:500])
    await _audit(db, batch, user.id, "batch.void", f"Batch {batch.batch_number} voided: {reason.strip()}", before[2])
    return batch


async def batch_in_use(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID) -> bool:
    """Any movement, sale or quality record makes a batch part of the history: it can then only be voided."""
    for model, column in ((BatchEvent, BatchEvent.batch_id), (BatchAllocation, BatchAllocation.batch_id), (QualityCheck, QualityCheck.batch_id)):
        if (await db.execute(select(func.count()).select_from(model).where(column == batch_id, model.tenant_id == tenant_id))).scalar_one():
            return True
    return False


async def allocate_sale(db: AsyncSession, tenant_id: uuid.UUID, *, item, product: Product | None, quantity: float, stock_before: Decimal,
                        order, user_id: uuid.UUID | None, batch_id: uuid.UUID | None = None) -> Decimal | None:
    """Take a sale line's quantity from released batches and return its cost (None when the product is not batch-tracked). The line's
    cost_at_sale becomes the weighted cost of the batches it drew on."""
    if product is None or getattr(item, "variant_id", None) is not None or not await is_tracked(db, tenant_id, product.id):
        return None
    want = _d(quantity)
    batches = await _released(db, tenant_id, product.id)
    manual = batch_id is not None
    if manual:
        picked = next((b for b in batches if b.id == batch_id), None)
        if picked is None:
            status = (await db.execute(select(InventoryBatch.status).where(InventoryBatch.id == batch_id, InventoryBatch.tenant_id == tenant_id))).scalar_one_or_none()
            if status is None:
                raise ValidationError("The chosen batch does not exist in this company")
            raise ValidationError(f"Batch cannot be sold: it is {status.replace('_', ' ')}. Only released stock can be sold.")
        batches = [picked]
    available = sum((_d(b.quantity_remaining) for b in batches), ZERO)
    if available < want:
        raise ValidationError(f"Only {_n(available)} released units of '{product.name}' available{' in that batch' if manual else ''} "
                              f"({_n(want)} requested). Stock pending inspection, quarantined or rejected cannot be sold.")
    cost = ZERO
    for batch in batches:
        if want <= 0:
            break
        take = min(want, _d(batch.quantity_remaining))
        if take <= 0:
            continue
        before = (_d(batch.quantity_remaining), _d(batch.qty_on_hold))
        batch.quantity_remaining = before[0] - take
        db.add(BatchAllocation(tenant_id=tenant_id, batch_id=batch.id, kind="sale", quantity=take, unit_cost=_d(batch.unit_cost),
                               order_item_id=item.id, order_id=order.id, customer_id=order.customer_id, manual=manual))
        _event(db, batch, "sale", take, avail_before=before[0], hold_before=before[1], from_status=batch.status, user_id=user_id,
               reference_type="order", reference_id=order.id, reason=f"Sold on {order.order_number}")
        cost += take * _d(batch.unit_cost)
        want -= take
    item.cost_at_sale = _money(cost / _d(quantity)) if _d(quantity) else ZERO
    return _money(cost)


async def reverse_sale(db: AsyncSession, tenant_id: uuid.UUID, order_item_id: uuid.UUID, user_id: uuid.UUID | None, reason: str) -> None:
    """A voided or corrected sale puts its units back into the batches they came from."""
    allocations = (await db.execute(select(BatchAllocation).where(BatchAllocation.tenant_id == tenant_id, BatchAllocation.order_item_id == order_item_id,
                                                                  BatchAllocation.kind == "sale"))).scalars().all()
    for allocation in allocations:
        open_qty = _d(allocation.quantity) - _d(allocation.reversed_qty)
        if open_qty <= 0:
            continue
        batch = await _lock(db, tenant_id, allocation.batch_id)
        before = (_d(batch.quantity_remaining), _d(batch.qty_on_hold))
        if batch.is_lot:  # a pharmacy's batch: the caller put the units back in stock, so they are in stock here too
            batch.quantity_remaining = before[0] + open_qty
            batch.status = "released"
        elif batch.status == "released":
            batch.quantity_remaining = before[0] + open_qty
        else:  # the batch was put on hold since: the units come back held too
            batch.qty_on_hold = before[1] + open_qty
        allocation.reversed_qty = _d(allocation.reversed_qty) + open_qty
        _event(db, batch, "sale_reversed", open_qty, avail_before=before[0], hold_before=before[1], from_status=batch.status, user_id=user_id,
               reason=reason, reference_type="order", reference_id=allocation.order_id)


async def receive_return(db: AsyncSession, tenant_id: uuid.UUID, *, return_item, quantity: Decimal, user_id: uuid.UUID | None,
                         branch_id: uuid.UUID | None) -> Decimal:
    """An approved return of a batch-tracked product goes to a quarantine batch linked to the batch it was sold from, never to available
    stock. Returns the value moved to Finished Goods on Hold (at the sold batches' cost)."""
    allocations = (await db.execute(select(BatchAllocation).where(BatchAllocation.tenant_id == tenant_id, BatchAllocation.kind == "sale",
                                                                  BatchAllocation.order_item_id == return_item.order_item_id)
                                    .order_by(BatchAllocation.created_at))).scalars().all()
    left, value = _d(quantity), ZERO
    sources = [(a, _d(a.quantity) - _d(a.reversed_qty)) for a in allocations] or [(None, left)]
    today = datetime.now(UTC).date()
    for allocation, room in sources:
        if left <= 0:
            break
        take = min(left, room)
        if take <= 0:
            continue
        parent = await db.get(InventoryBatch, allocation.batch_id) if allocation else None
        unit_cost = _d(allocation.unit_cost) if allocation else ZERO
        product = await db.get(Product, return_item.product_id) if return_item.product_id else None
        if allocation is None and product is not None:
            unit_cost = _d(product.cost)
        batch = InventoryBatch(id=uuid.uuid4(), tenant_id=tenant_id, product_id=return_item.product_id, quantity=take, quantity_remaining=0,
                               qty_on_hold=take, unit_cost=unit_cost, status="quarantined", source="return", branch_id=branch_id,
                               parent_batch_id=parent.id if parent else None, manufactured_date=parent.manufactured_date if parent else today,
                               expiry_date=parent.expiry_date if parent else None,
                               batch_number=await next_batch_number(db, tenant_id, f"{parent.batch_number if parent else (product.sku if product else 'RET')}-R", today),
                               notes="Customer return waiting for inspection")
        db.add(batch)
        await db.flush()
        db.add(BatchAllocation(tenant_id=tenant_id, batch_id=batch.id, kind="return", quantity=take, unit_cost=unit_cost,
                               return_item_id=return_item.id, order_item_id=return_item.order_item_id))
        _event(db, batch, "return", take, avail_before=ZERO, hold_before=ZERO, from_status=None, user_id=user_id,
               reason=f"Returned from batch {parent.batch_number}" if parent else "Returned (sold before batch tracking)",
               reference_type="return", reference_id=return_item.return_id)
        value += take * unit_cost
        left -= take
    await db.flush()  # the return's journal reads these allocations to book the quarantined cost to Finished Goods on Hold
    return _money(value)


async def adjust_batches(db: AsyncSession, tenant_id: uuid.UUID, product: Product, change: Decimal, user_id: uuid.UUID | None, reason: str,
                         reference_id: uuid.UUID | None) -> Decimal:
    """An approved stock adjustment of a batch-tracked product: stock found becomes a batch pending inspection (returns that quantity,
    which the caller keeps off Product.stock); stock lost comes out of released batches, oldest expiry first. Unreleased stock is never
    touched."""
    if change == 0 or not await is_tracked(db, tenant_id, product.id):
        return ZERO
    if change > 0:
        # Stock found is not sellable until inspected: it becomes a batch pending inspection (the caller keeps it off Product.stock),
        # and its value moves on to Finished Goods on Hold.
        await receive_for_inspection(db, tenant_id, product, change, user_id, source="adjustment", contra=("1200", "Inventory"),
                                     reason=reason or "Approved stock adjustment", reference=f"adjhold:{reference_id or uuid.uuid4().hex}")
        return change
    batches = await _released(db, tenant_id, product.id)
    need = -change
    if sum((_d(b.quantity_remaining) for b in batches), ZERO) < need:
        raise ValidationError(f"Only released stock can be adjusted down; '{product.name}' has less released stock than that")
    for batch in batches:
        if need <= 0:
            break
        take = min(need, _d(batch.quantity_remaining))
        before = (_d(batch.quantity_remaining), _d(batch.qty_on_hold))
        batch.quantity_remaining = before[0] - take
        _event(db, batch, "adjust", -take, avail_before=before[0], hold_before=before[1], from_status=batch.status, user_id=user_id,
               reason=reason, reference_type="approval", reference_id=reference_id)
        need -= take
    return ZERO


# ── Reading ──────────────────────────────────────────────────────────────────

async def list_batches(db: AsyncSession, tenant_id: uuid.UUID, *, status: str | None, product_id: uuid.UUID | None, branch_id: uuid.UUID | None,
                       source: str | None, offset: int, limit: int) -> tuple[list[InventoryBatch], int]:
    await hold_overdue(db, tenant_id)
    where = [InventoryBatch.tenant_id == tenant_id]
    if status:
        where.append(InventoryBatch.status == status)
    if product_id:
        where.append(InventoryBatch.product_id == product_id)
    if branch_id:  # a batch received at a shared warehouse belongs to no branch: every branch's register shows it
        where.append(or_(InventoryBatch.branch_id == branch_id, InventoryBatch.branch_id.is_(None)))
    if source:
        where.append(InventoryBatch.source == source)
    else:  # the quality register: every batch of a batch-tracked SKU (produced, received, restocked, returned, legacy)
        tracked = select(ManufacturingSkuProfile.product_id).where(ManufacturingSkuProfile.tenant_id == tenant_id,
                                                                   ManufacturingSkuProfile.batch_tracking.is_(True))
        where.append(or_(InventoryBatch.source.in_(("production", "return", "legacy")), InventoryBatch.product_id.in_(tracked)))
    total = (await db.execute(select(func.count()).select_from(InventoryBatch).where(*where))).scalar_one()
    rows = (await db.execute(select(InventoryBatch).where(*where).order_by(InventoryBatch.created_at.desc()).offset(offset).limit(limit))).unique().scalars().all()
    return list(rows), total


async def batch_detail(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID) -> dict:
    batch = (await db.execute(select(InventoryBatch).where(InventoryBatch.id == batch_id, InventoryBatch.tenant_id == tenant_id))).unique().scalar_one_or_none()
    if batch is None:
        raise NotFoundError("Batch not found")
    checks = (await db.execute(select(QualityCheck).where(QualityCheck.batch_id == batch.id).order_by(QualityCheck.created_at))).scalars().all()
    events = (await db.execute(select(BatchEvent).where(BatchEvent.batch_id == batch.id).order_by(BatchEvent.created_at))).scalars().all()
    return {"batch": batch, "checks": list(checks), "events": list(events), "release_blocker": await _release_blockers(db, batch)}


async def genealogy(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID) -> dict:
    """Backward: which work order, packaging/material lots, source-water readings and intake made this batch. Forward: which customers
    and orders received it, and the batches made from it (returns, rework)."""
    from app.modules.manufacturing.models.production_order import ProductionOrder
    from app.modules.manufacturing.models.resources import MaterialIntake, MeterReading
    batch = (await db.execute(select(InventoryBatch).where(InventoryBatch.id == batch_id, InventoryBatch.tenant_id == tenant_id))).unique().scalar_one_or_none()
    if batch is None:
        raise NotFoundError("Batch not found")
    root = batch
    while root.parent_batch_id is not None:  # a returned batch traces back through the batch it was sold from
        parent = await db.get(InventoryBatch, root.parent_batch_id)
        if parent is None or parent.tenant_id != tenant_id:
            break
        root = parent
    order = await db.get(ProductionOrder, root.production_order_id) if root.production_order_id else None
    materials, water, intake = [], [], []
    if order is not None and order.tenant_id == tenant_id:
        lots = (await db.execute(select(BatchAllocation, InventoryBatch).join(InventoryBatch, InventoryBatch.id == BatchAllocation.batch_id)
                                 .where(BatchAllocation.production_order_id == order.id, BatchAllocation.kind == "issue"))).unique().all()
        materials = [{"batch_id": b.id, "batch_number": b.batch_number, "product_id": b.product_id, "quantity": a.quantity,
                      "supplier_id": b.supplier_id, "purchase_order_id": b.purchase_order_id} for a, b in lots]
        start = order.started_at or order.approved_at or order.created_at
        end = order.completed_at or datetime.now(UTC)
        readings = (await db.execute(select(MeterReading).where(MeterReading.tenant_id == tenant_id, MeterReading.reading_at >= start,
                                                                MeterReading.reading_at <= end).order_by(MeterReading.reading_at))).scalars().all()
        water = [{"id": r.id, "meter_id": r.meter_id, "reading_at": r.reading_at, "consumption": r.consumption, "unit": r.unit, "status": r.status} for r in readings]
        intakes = (await db.execute(select(MaterialIntake).where(MaterialIntake.tenant_id == tenant_id, MaterialIntake.intake_at >= start,
                                                                 MaterialIntake.intake_at <= end))).unique().scalars().all()
        intake = [{"id": i.id, "source_id": i.source_id, "quantity": i.quantity, "unit": i.unit, "intake_at": i.intake_at} for i in intakes]
    family = [batch.id, *((await db.execute(select(InventoryBatch.id).where(InventoryBatch.parent_batch_id == batch.id))).scalars().all())]
    sold = (await db.execute(select(BatchAllocation).where(BatchAllocation.tenant_id == tenant_id, BatchAllocation.batch_id.in_(family),
                                                           BatchAllocation.kind == "sale"))).scalars().all()
    children = (await db.execute(select(InventoryBatch).where(InventoryBatch.parent_batch_id == batch.id))).unique().scalars().all()
    return {
        "batch": batch, "work_order": order, "materials": materials, "water_readings": water, "intake": intake,
        "customers": [{"order_id": a.order_id, "customer_id": a.customer_id, "order_item_id": a.order_item_id,
                       "quantity": _d(a.quantity) - _d(a.reversed_qty)} for a in sold],
        "derived_batches": [{"id": c.id, "batch_number": c.batch_number, "source": c.source, "status": c.status} for c in children],
    }


async def trace_forward_from_lot(db: AsyncSession, tenant_id: uuid.UUID, lot_id: uuid.UUID) -> dict:
    """A packaging/material lot (or a recalled batch): every batch produced with it, and every customer who received those batches."""
    lot = (await db.execute(select(InventoryBatch).where(InventoryBatch.id == lot_id, InventoryBatch.tenant_id == tenant_id))).unique().scalar_one_or_none()
    if lot is None:
        raise NotFoundError("Lot not found")
    orders = (await db.execute(select(BatchAllocation.production_order_id).where(BatchAllocation.batch_id == lot.id, BatchAllocation.kind == "issue",
                                                                                 BatchAllocation.production_order_id.is_not(None)).distinct())).scalars().all()
    produced = (await db.execute(select(InventoryBatch).where(InventoryBatch.tenant_id == tenant_id, InventoryBatch.production_order_id.in_(orders or [uuid.UUID(int=0)])))).unique().scalars().all()
    ids = [b.id for b in produced] or [lot.id]
    sold = (await db.execute(select(BatchAllocation).where(BatchAllocation.tenant_id == tenant_id, BatchAllocation.batch_id.in_(ids),
                                                           BatchAllocation.kind == "sale"))).scalars().all()
    return {"lot": lot, "batches": list(produced), "customers": [{"batch_id": a.batch_id, "order_id": a.order_id, "customer_id": a.customer_id,
                                                                   "quantity": _d(a.quantity) - _d(a.reversed_qty)} for a in sold]}
