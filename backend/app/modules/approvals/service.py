"""Requests and approvals for changes a person may ask for but not make: a new selling price, a stock count correction, a stock transfer.

Authority is one permission, approvals:approve (the business owner always holds it). Everyone with the underlying module permission
may *request*. Nobody decides their own request (the owner excepted), the decision is audited, and the people who need to know are
emailed: approvers when a request arrives, the requester and the General Manager when it is decided.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    ApprovalRequiredError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.logging import get_logger
from app.core.stock_context import set_reason
from app.modules.approvals.models import ApprovalRequest
from app.modules.audit.service import record_audit
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.transfer import StockTransfer
from app.modules.inventory.models.variant import ProductVariant
from app.modules.tenants.models import Role, User

log = get_logger("approvals")

KINDS = ("price_change", "stock_adjustment", "stock_transfer", "debt_over_limit", "sale_void", "discount", "price_override")
KIND_LABEL = {"price_change": "Price change", "stock_adjustment": "Stock adjustment", "stock_transfer": "Stock transfer", "credit": "Credit sale", "debt_over_limit": "Debt over the limit", "sale_void": "Void a sale", "discount": "Discount",
              "price_override": "Price override"}
GM_ROLE = "General Manager"
AUTHORITY = "approvals:approve"


async def rule_on(db: AsyncSession, tenant_id: uuid.UUID, kind: str) -> bool:
    """Whether this kind of request needs approval at all for the business (Business Settings -> Approval rules). A missing rule means on."""
    from app.modules.tenants.models import Tenant
    rules = (await db.execute(select(Tenant.approval_rules).where(Tenant.id == tenant_id))).scalar_one_or_none() or {}
    return bool(rules.get(kind, True))


async def exempt_fields(db: AsyncSession, tenant_id: uuid.UUID) -> frozenset[str]:
    """Guarded product fields the business has chosen to let people change directly (their approval rule is switched off)."""
    off: set[str] = set()
    if not await rule_on(db, tenant_id, "price_change"):
        off |= {"price", "promo_price"}
    if not await rule_on(db, tenant_id, "stock_adjustment"):
        off.add("stock")
    return frozenset(off)


def can_decide(user, kind: str | None = None) -> bool:
    """Who may decide requests. Discount requests are also decided by people holding the discounts approval permission, who see nothing else in the inbox."""
    if user.is_superuser or AUTHORITY in user.permissions_names:
        return True
    return kind == "discount" and "discounts:approve" in user.permissions_names


def _num(value) -> float:
    return float(value if value is not None else 0)


def guard_direct_change(current: dict, updates: dict, can_approve: bool, labels: dict[str, str], exempt: frozenset[str] = frozenset()) -> None:
    """A person without approval authority may not change a guarded field (price, stock) directly: they must send a request.
    Saving a form that merely re-sends the unchanged value is fine."""
    if can_approve:
        return
    changed = [labels[f] for f in labels if f not in exempt and f in updates and updates[f] is not None and abs(_num(updates[f]) - _num(current.get(f))) > 1e-9]
    if changed:
        raise ApprovalRequiredError(f"Changing {' and '.join(changed)} needs approval. Send a request instead: someone with approval authority will review it.")


# ── Creating a request ────────────────────────────────────────────────────────

async def create_request(db: AsyncSession, user, *, kind: str, subject_id: uuid.UUID | None, branch_id: uuid.UUID | None, reason: str | None,
                         payload: dict, notify: bool = True) -> ApprovalRequest:
    if kind not in KINDS:
        raise ValidationError("Unknown kind of request")
    tenant_id = user.tenant_id
    reason = (reason or "").strip() or None
    title, snapshot = await _describe(db, tenant_id, kind, subject_id, payload)
    if kind in ("price_change", "stock_adjustment", "sale_void", "discount", "price_override") and (reason is None or len(reason) < 5):
        raise ValidationError("Say why: give a short reason of at least 5 characters")
    existing = None if kind in ("debt_over_limit", "discount", "price_override") else (await db.execute(select(ApprovalRequest).where(
        ApprovalRequest.tenant_id == tenant_id, ApprovalRequest.kind == kind, ApprovalRequest.subject_id == subject_id, ApprovalRequest.status == "pending",
    ))).scalars().first()
    if existing is not None:
        raise ConflictError("A request for this is already waiting for a decision")
    request = ApprovalRequest(
        tenant_id=tenant_id, branch_id=branch_id, kind=kind, status="pending", subject_id=subject_id, title=title, reason=reason,
        payload={**payload, **snapshot}, requested_by=user.id, requested_by_name=user.full_name or user.email,
        reference=await next_reference(db, tenant_id),
    )
    db.add(request)
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=request.requested_by_name, action="approval.requested",
                       entity_type="approval", entity_id=str(request.id), summary=f"{KIND_LABEL[kind]} requested: {title}", changes={"payload": request.payload, "reason": reason})
    await db.commit()
    if notify:
        await notify_approvers(db, request)
    return request


async def _describe(db: AsyncSession, tenant_id: uuid.UUID, kind: str, subject_id: uuid.UUID | None, payload: dict) -> tuple[str, dict]:
    """Validate what is being asked for and capture what it is right now, so the decision is made on the facts at request time."""
    if kind == "debt_over_limit":
        from app.modules.sales.models.customer import Customer
        customer = await db.get(Customer, subject_id) if subject_id else None
        if customer is None or customer.tenant_id != tenant_id:
            raise NotFoundError("Customer not found")
        return f"Debt of {payload.get('amount')} for {customer.name}", {"customer_name": customer.name}
    if kind == "discount":
        return f"Discount of {payload.get('discount_percent')}% ({payload.get('discount')}) on a sale of {payload.get('subtotal')}", {}
    if kind == "price_override":
        lines = payload.get("lines") or []
        if not lines:
            raise ValidationError("Say which products are sold below the price list, and at what price")
        names, snapshot = [], []
        for line in lines:
            product = await db.get(Product, uuid.UUID(str(line["product_id"])))
            if product is None or product.tenant_id != tenant_id:
                raise NotFoundError("Product not found")
            variant = await db.get(ProductVariant, uuid.UUID(str(line["variant_id"]))) if line.get("variant_id") else None
            listed = Decimal(str((variant.price if variant is not None and variant.price is not None else product.price) or 0))
            price = Decimal(str(line.get("price", -1)))
            if price < 0 or price >= listed:
                raise ValidationError(f"The override price of {product.name} must be below its list price ({listed:f})")
            names.append(f"{product.name} at {price:f} (list {listed:f})")
            snapshot.append({"product_id": str(product.id), "variant_id": str(variant.id) if variant else None, "price": str(price), "list_price": str(listed)})
        return "Sell " + "; ".join(names), {"lines": snapshot}
    if kind == "sale_void":
        from app.modules.sales.models.order import Order
        order = await db.get(Order, subject_id) if subject_id else None
        if order is None or order.tenant_id != tenant_id:
            raise NotFoundError("Sale not found")
        if order.status != "Completed":
            raise ValidationError("Only a completed sale can be voided")
        return f"Void sale {order.order_number}", {"order_number": order.order_number, "total": _num(order.total)}
    if kind == "stock_transfer":
        transfer = await db.get(StockTransfer, subject_id) if subject_id else None
        if transfer is None or transfer.tenant_id != tenant_id:
            raise NotFoundError("Transfer not found")
        return f"Transfer {transfer.transfer_number}", {"transfer_number": transfer.transfer_number}
    product = await db.get(Product, subject_id) if subject_id else None
    if product is None or product.tenant_id != tenant_id:
        raise NotFoundError("Product not found")
    variant = None
    if payload.get("variant_id"):
        variant = await db.get(ProductVariant, uuid.UUID(str(payload["variant_id"])))
        if variant is None or variant.product_id != product.id:
            raise NotFoundError("Variant not found")
    name = f"{product.name}" + (f" ({variant.sku or 'variant'})" if variant else "")
    if kind == "stock_adjustment" and payload.get("adjustment_id"):
        # A stock adjustment document (Inventory › Stock Adjustments): it was validated when it was raised and is posted on approval.
        sign = "+" if payload.get("direction") == "increase" else "−"
        return (f"Stock adjustment {payload.get('number')}: {sign}{payload.get('quantity_label')} {name}",
                {"old_stock": payload.get("stock_before"), "new_stock": payload.get("stock_after")})
    if kind == "price_change":
        new_price = payload.get("new_price")
        if new_price is None or float(new_price) < 0:
            raise ValidationError("Give the new price (zero or more)")
        old = variant.price if variant is not None and hasattr(variant, "price") else product.price
        if abs(float(new_price) - _num(old)) < 1e-9:
            raise ValidationError("That is already the current price")
        return f"New price for {name}", {"old_price": _num(old), "new_price": float(new_price)}
    new_stock = payload.get("new_stock")
    if new_stock is None or float(new_stock) < 0:
        raise ValidationError("Give the counted stock (zero or more)")
    old = variant.stock if variant is not None else product.stock
    if abs(float(new_stock) - _num(old)) < 1e-9:
        raise ValidationError("That is already the recorded stock")
    from app.core.sod import is_manufacturer
    if await is_manufacturer(db, tenant_id) and not (payload.get("evidence_url") or "").strip():
        raise ValidationError("Attach the evidence for this stock adjustment (count sheet, photo or delivery note)")
    return f"Stock of {name}", {"old_stock": _num(old), "new_stock": float(new_stock), "difference": float(new_stock) - _num(old)}


# ── Deciding ──────────────────────────────────────────────────────────────────

async def decide(db: AsyncSession, user, request_id: uuid.UUID, *, approve: bool, note: str | None) -> ApprovalRequest:
    request = await _get(db, user.tenant_id, request_id, lock=True)
    if request.kind == "discount":
        assigned = getattr(user, "branch_ids", None)
        fixed = getattr(user, "branch_id", None)
        if assigned is not None and str(request.branch_id) not in {str(b) for b in assigned} or assigned is None and fixed and request.branch_id != fixed:
            raise ForbiddenError("This discount request belongs to another branch")
    if request.kind == "discount" and approve:
        from decimal import Decimal

        from app.modules.discounts.service import require_enabled
        from app.modules.discounts.settings import authority_percent
        config = await require_enabled(db, user, "approvals")
        limit = await authority_percent(db, user, config)
        if limit is not None and Decimal(str(request.payload.get("discount_percent", 0))) > limit:
            raise ForbiddenError("This discount exceeds your approval authority")
    if not can_decide(user, request.kind):
        raise ForbiddenError("You don't have approval authority")
    if request.status != "pending":
        raise ConflictError(f"This request was already {request.status}")
    if request.requested_by == user.id:
        from app.core.sod import enforce, is_owner_role, rule_on
        if request.kind == "stock_adjustment" and await rule_on(db, user.tenant_id, "stock_adjustment", request.branch_id):
            # Only the Owner, and only where Business Settings › Approvals allows it, approves their own adjustment; it is audited.
            await enforce(db, user.tenant_id, "stock_adjustment", creator_id=request.requested_by, actor_id=user.id, actor_is_owner=is_owner_role(user),
                          branch_id=request.branch_id, entity_type="approval", entity_id=str(request.id))
        elif not user.is_superuser:
            raise ForbiddenError("You can't decide your own request: someone else has to")
    note = (note or "").strip() or None
    if not approve and not note:
        raise ValidationError("Say why it is rejected, so the requester knows what to change")
    request.decided_by, request.decided_by_name, request.decided_at, request.decision_note = user.id, user.full_name or user.email, datetime.now(UTC), note
    request.status = "approved" if approve else "rejected"
    if approve:
        await execute(db, request, user)
    await _sync_adjustment(db, request)
    await record_audit(db, tenant_id=user.tenant_id, actor_user_id=user.id, actor_name=request.decided_by_name, action=f"approval.{request.status}",
                       entity_type="approval", entity_id=str(request.id), summary=f"{KIND_LABEL[request.kind]} {request.status}: {request.title}", changes={"note": note, "payload": request.payload})
    await db.commit()
    await notify_decision(db, request)
    return request


async def next_reference(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    from sqlalchemy import Integer, cast, func
    last = (await db.execute(select(func.max(cast(func.substring(ApprovalRequest.reference, 5), Integer))).where(
        ApprovalRequest.tenant_id == tenant_id, ApprovalRequest.reference.like("REQ-%")))).scalar_one() or 0
    return f"REQ-{last + 1:05d}"


# Approving these unlocks something people still do later (the discounted sale, moving the stock): executed when that happens.
LATER = {"discount": "Used when the discounted sale is completed", "price_override": "Used when the sale is made at that price", "stock_transfer": "Done when the transfer is completed"}


async def execute(db: AsyncSession, request: ApprovalRequest, user) -> None:
    """Run the approved business operation with the module's own service, in a savepoint: if it fails, the approval stays
    recorded and the failure is kept with its reason (retry with retry_execution), never shown as done."""
    if request.kind in LATER:
        request.execution_status = "waiting"
        return
    try:
        async with db.begin_nested():
            await _apply(db, request)
        now = datetime.now(UTC)
        request.execution_status, request.executed_at, request.applied_at, request.execution_error = "executed", now, now, None
        request.result_ref = request.result_ref or str(request.payload.get("order_number") or request.title)[:120]
        await record_audit(db, tenant_id=request.tenant_id, actor_user_id=user.id, actor_name=user.full_name or user.email, action="approval.executed",
                           entity_type="approval", entity_id=str(request.id), summary=f"{KIND_LABEL[request.kind]} carried out: {request.title}")
    except Exception as e:  # noqa: BLE001 - kept on the request, the decision stands
        request.execution_status, request.execution_error = "failed", (getattr(e, "detail", None) or str(e) or e.__class__.__name__)[:500]
        await record_audit(db, tenant_id=request.tenant_id, actor_user_id=user.id, actor_name=user.full_name or user.email, action="approval.execution_failed",
                           entity_type="approval", entity_id=str(request.id), summary=f"{KIND_LABEL[request.kind]} approved but not carried out: {request.execution_error}")


async def retry_execution(db: AsyncSession, user, request_id: uuid.UUID) -> ApprovalRequest:
    request = await _get(db, user.tenant_id, request_id, lock=True)
    if not can_decide(user, request.kind):
        raise ForbiddenError("You don't have approval authority")
    if request.status != "approved" or request.execution_status != "failed":
        raise ConflictError("Only an approved request that failed to be carried out can be tried again")
    await execute(db, request, user)
    await db.commit()
    return request


async def mark_executed(db: AsyncSession, tenant_id: uuid.UUID, request: ApprovalRequest | None, result_ref: str | None) -> None:
    """A request approved earlier whose operation was just done elsewhere (the transfer completed, the discount used)."""
    if request is None or request.status != "approved" or request.execution_status == "executed":
        return
    now = datetime.now(UTC)
    request.execution_status, request.executed_at, request.result_ref = "executed", now, (result_ref or request.result_ref)
    request.applied_at = request.applied_at or now
    await record_audit(db, tenant_id=tenant_id, actor_user_id=None, actor_name=None, action="approval.executed", entity_type="approval",
                       entity_id=str(request.id), summary=f"{KIND_LABEL[request.kind]} carried out: {request.title}" + (f" ({result_ref})" if result_ref else ""))


async def _apply(db: AsyncSession, request: ApprovalRequest) -> None:
    payload = request.payload
    if request.kind == "discount":
        return  # approving only unlocks the discount: it is used (and checked again) when the sale is completed
    if request.kind == "debt_over_limit":
        from app.modules.accounting.service.debt_actions import insert_manual
        await insert_manual(db, request.tenant_id, request.requested_by, "receivable", uuid.UUID(str(payload["branch_id"])), payload)
        return
    if request.kind == "sale_void":
        from app.modules.sales.service.order import void_order
        await void_order(db, request.tenant_id, request.subject_id, request.decided_by, request.decided_by_name, request.reason or "Approved void request")
        return
    if request.kind == "stock_transfer":
        return  # approval unlocks the transfer; the people doing it still move it along
    if request.kind == "stock_adjustment" and payload.get("adjustment_id"):
        from app.modules.inventory.service.adjustment import post_approved
        await post_approved(db, request)
        return
    from app.modules.inventory.repository import ProductRepository
    await ProductRepository(db).lock_stock(request.tenant_id, {request.subject_id}, set())
    product = await db.get(Product, request.subject_id)
    if product is None:
        raise NotFoundError("The product no longer exists")
    variant = await db.get(ProductVariant, uuid.UUID(str(payload["variant_id"]))) if payload.get("variant_id") else None
    if request.kind == "price_change":
        target = variant if variant is not None and hasattr(variant, "price") else product
        old_values = {"price": target.price}
        target.price = Decimal(str(payload["new_price"]))
        from app.modules.inventory.service.product import record_product_change
        await record_product_change(db, product, "product.price", old_values, {"price": target.price},
            variant_id=str(variant.id) if variant else None, approval_id=str(request.id),
            actor_id=request.decided_by, actor_name=request.decided_by_name)
    elif request.kind == "stock_adjustment":
        from app.modules.inventory.service.product import (
            _where,
            record_product_change,
            stock_target,
        )
        from app.modules.inventory.service.stock_ledger import has_warehouses
        target = variant if variant is not None else product
        old_values, where = {"stock": target.stock}, {}
        place = None
        if request.branch_id is not None and await has_warehouses(db, request.tenant_id):
            # The count was for one branch: only that branch's stock becomes the new figure, never the company total.
            wid = uuid.UUID(str(payload["warehouse_id"])) if payload.get("warehouse_id") else None
            held, after, total, place = await stock_target(db, request.tenant_id, request.branch_id, (product.id, variant.id if variant else None),
                                                           "adjust", float(payload["new_stock"]), target.stock, wid)
            old_values, new_values, where = {"stock": held}, {"stock": after}, await _where(db, place)
        else:
            total = Decimal(str(payload["new_stock"]))
            new_values = {"stock": total}
        set_reason("adjustment", reference_type="approval", reference_id=request.id, note="Approved stock adjustment", warehouse_id=place)
        change = Decimal(str(total)) - Decimal(str(target.stock or 0))
        held = Decimal(0)
        if variant is None:
            from app.modules.manufacturing.service.batches import adjust_batches
            # Stock found of a batch-tracked finished good waits for inspection: it is not added to sellable stock.
            held = await adjust_batches(db, request.tenant_id, product, change, request.decided_by, request.reason or "Approved stock adjustment", request.id)
        target.stock = Decimal(str(total)) - held
        from app.modules.inventory.service import lots
        await lots.stock_went_down(db, request.tenant_id, product, variant.id if variant is not None else None, -change, user_id=request.decided_by,
                                   reason=f"Approved stock adjustment {request.reference or ''}".strip(), branch_id=request.branch_id, warehouse_id=place,
                                   expired_first="expired" in (request.reason or "").lower(), reference_type="approval", reference_id=request.id)
        # The books move with the stock, once per request: Dr/Cr the item's inventory account against Inventory Adjustment
        # (or Owner Equity for an opening balance).
        from app.modules.accounting.service.transaction import create_stock_adjustment_transaction
        unit_cost = (variant.cost if variant is not None and variant.cost else product.cost) or 0
        await create_stock_adjustment_transaction(
            db, request.tenant_id, request.decided_by, (change * Decimal(str(unit_cost))).quantize(Decimal("0.01")),
            f"Approved stock adjustment {request.reference or ''}: {product.name}"[:500], f"adj:{request.id}", branch_id=request.branch_id,
            item_type=product.item_type, opening_balance=bool(payload.get("opening_balance")))
        await record_product_change(db, product, "product.adjusted", old_values, new_values,
            variant_id=str(variant.id) if variant else None, approval_id=str(request.id),
            actor_id=request.decided_by, actor_name=request.decided_by_name, **where)
    await db.flush()


async def cancel(db: AsyncSession, user, request_id: uuid.UUID) -> ApprovalRequest:
    request = await _get(db, user.tenant_id, request_id, lock=True)
    if request.requested_by != user.id and not user.is_superuser:
        raise ForbiddenError("Only the person who asked can withdraw a request")
    if request.status != "pending":
        raise ConflictError(f"This request was already {request.status}")
    request.status = "cancelled"
    await _sync_adjustment(db, request)
    await record_audit(db, tenant_id=user.tenant_id, actor_user_id=user.id, actor_name=user.full_name or user.email, action="approval.cancelled",
                       entity_type="approval", entity_id=str(request.id), summary=f"{KIND_LABEL[request.kind]} withdrawn: {request.title}")
    await db.commit()
    return request


async def _sync_adjustment(db: AsyncSession, request: ApprovalRequest) -> None:
    """A stock adjustment document follows its request: rejected or withdrawn here, it is rejected or cancelled there (an approved one
    is posted by execute, or keeps waiting with the reason when posting failed)."""
    if request.kind != "stock_adjustment" or not (request.payload or {}).get("adjustment_id"):
        return
    from app.modules.inventory.service.adjustment import follow_request
    await follow_request(db, request)


async def _get(db: AsyncSession, tenant_id: uuid.UUID, request_id: uuid.UUID, lock: bool = False) -> ApprovalRequest:
    stmt = select(ApprovalRequest).where(ApprovalRequest.id == request_id, ApprovalRequest.tenant_id == tenant_id)
    row = (await db.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Request not found")
    return row


# ── Transfers: moving stock needs an approved request ─────────────────────────

async def open_transfer_request(db: AsyncSession, user, transfer: StockTransfer) -> ApprovalRequest | None:
    """A person without approval authority who creates a transfer gets a request opened for it automatically."""
    if can_decide(user) or not await rule_on(db, user.tenant_id, "stock_transfer"):
        return None
    return await create_request(db, user, kind="stock_transfer", subject_id=transfer.id, branch_id=transfer.from_branch_id or transfer.to_branch_id,
                                reason=transfer.notes, payload={})


async def require_transfer_approval(db: AsyncSession, user, transfer_id: uuid.UUID) -> None:
    """Starting or completing a transfer needs approval authority, or an approved request for that transfer."""
    if can_decide(user) or not await rule_on(db, user.tenant_id, "stock_transfer"):
        return
    status = (await db.execute(select(ApprovalRequest.status).where(
        ApprovalRequest.tenant_id == user.tenant_id, ApprovalRequest.kind == "stock_transfer", ApprovalRequest.subject_id == transfer_id,
    ).order_by(ApprovalRequest.created_at.desc()).limit(1))).scalar_one_or_none()
    if status == "approved":
        return
    waiting = "It is waiting for approval." if status == "pending" else "Its request was rejected." if status == "rejected" else "No request was made for it."
    raise ApprovalRequiredError(f"This transfer can't be started or completed yet. {waiting}")


# ── Listing ───────────────────────────────────────────────────────────────────

def to_dict(r: ApprovalRequest) -> dict:
    return {"id": str(r.id), "kind": r.kind, "status": r.status, "title": r.title, "reason": r.reason, "payload": r.payload,
            "branch_id": str(r.branch_id) if r.branch_id else None, "subject_id": str(r.subject_id) if r.subject_id else None,
            "requested_by": r.requested_by_name, "requested_by_id": str(r.requested_by) if r.requested_by else None,
            "requested_at": r.created_at.isoformat() if r.created_at else None,
            "decided_by": r.decided_by_name, "decided_at": r.decided_at.isoformat() if r.decided_at else None, "decision_note": r.decision_note,
            "reference": r.reference, "execution_status": r.execution_status, "executed_at": r.executed_at.isoformat() if r.executed_at else None,
            "execution_error": r.execution_error, "result_ref": r.result_ref,
            "self_approved": r.status == "approved" and r.decided_by is not None and r.decided_by == r.requested_by}


async def list_requests(db: AsyncSession, user, *, status: str | None, kind: str | None, mine: bool, offset: int, limit: int) -> tuple[list[dict], int]:
    from sqlalchemy import func
    stmt = select(ApprovalRequest).where(ApprovalRequest.tenant_id == user.tenant_id)
    if mine or not (can_decide(user) or "approvals:read" in user.permissions_names):
        own = ApprovalRequest.requested_by == user.id
        # discount approvers see the discount requests, and only those
        stmt = stmt.where(own | (ApprovalRequest.kind == "discount")) if "discounts:approve" in user.permissions_names and not mine else stmt.where(own)
    if status:
        stmt = stmt.where(ApprovalRequest.status == status)
    if kind:
        stmt = stmt.where(ApprovalRequest.kind == kind)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(ApprovalRequest.created_at.desc()).offset(offset).limit(limit))).scalars().all()
    return [to_dict(r) for r in rows], total


# ── Who gets told ─────────────────────────────────────────────────────────────

async def _approver_emails(db: AsyncSession, tenant_id: uuid.UUID) -> list[tuple[str, str]]:
    roles = (await db.execute(select(Role).where(Role.tenant_id == tenant_id))).scalars().all()
    ids = [r.id for r in roles if any(p.name == AUTHORITY for p in r.permissions)]
    users = (await db.execute(select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True), (User.is_superuser.is_(True)) | (User.role_id.in_(ids))))).scalars().all()
    return [(u.email, u.full_name) for u in users if u.email]


async def _gm_emails(db: AsyncSession, tenant_id: uuid.UUID) -> list[tuple[str, str]]:
    rows = (await db.execute(select(User).join(Role, Role.id == User.role_id).where(User.tenant_id == tenant_id, User.is_active.is_(True), Role.name == GM_ROLE))).scalars().all()
    return [(u.email, u.full_name) for u in rows if u.email]


async def _send(recipients: list[tuple[str, str]], subject: str, title: str, body: str) -> None:
    from app.core.email import send_notice_email
    seen: set[str] = set()
    for email, _ in recipients:
        if email.lower() in seen:
            continue
        seen.add(email.lower())
        try:
            await send_notice_email(to=email, subject=subject, title=title, body_html=body, sender="admin")
        except Exception:  # noqa: BLE001 - a mail problem must never undo or block a decision
            log.warning("approvals.notify_failed", extra={"_extra_fields": {"to": email}})


async def notify_approvers(db: AsyncSession, request: ApprovalRequest) -> None:
    """In-app and (as the business set it) email to everyone who may decide this request, never the requester."""
    from app.modules.notifications.engine import publish
    roles = (await db.execute(select(Role).where(Role.tenant_id == request.tenant_id))).scalars().all()
    ids = [r.id for r in roles if any(p.name == AUTHORITY for p in r.permissions)]
    approvers = set((await db.execute(select(User.id).where(User.tenant_id == request.tenant_id, User.is_active.is_(True),
                                                            (User.is_superuser.is_(True)) | (User.role_id.in_(ids))))).scalars())
    await publish(db, request.tenant_id, "approval.requested", title=f"{KIND_LABEL[request.kind]}: {request.title}",
                  body=f"{request.requested_by_name} asked for this. Reason: {request.reason or '—'}", dedupe=f"approval:{request.id}:requested",
                  link=f"/approvals?request={request.id}", branch_ids=[request.branch_id], reference=request.title,
                  details=[("Requested by", request.requested_by_name or ""), ("Reason", request.reason or "")],
                  to=approvers, actor=request.requested_by)
    await db.commit()


async def notify_decision(db: AsyncSession, request: ApprovalRequest) -> None:
    """Tell the requester (and anyone the business named for decisions) what was decided."""
    from app.modules.notifications.engine import publish
    verdict = "approved" if request.status == "approved" else "rejected"
    await publish(db, request.tenant_id, "approval.decided", title=f"{KIND_LABEL[request.kind]} {verdict}: {request.title}",
                  body=f"{request.decided_by_name} {verdict} it. Note: {request.decision_note or '—'}", dedupe=f"approval:{request.id}:{verdict}",
                  link=f"/approvals?request={request.id}", branch_ids=[request.branch_id], reference=request.title,
                  details=[("Decided by", request.decided_by_name or ""), ("Note", request.decision_note or "")],
                  to={request.requested_by} if request.requested_by else set(), actor=request.decided_by,
                  severity="info" if verdict == "approved" else "warning")
    await db.commit()



# ── Sidebar badges ───────────────────────────────────────────────────────────

URGENT_AFTER_DAYS = 2
MODULE_OF = {"sale_void": "/pos", "discount": "/pos", "debt_over_limit": "/debts", "price_change": "/inventory",
             "stock_adjustment": "/inventory", "stock_transfer": "/inventory"}


def _branch_ok(user, branch_id) -> bool:
    if branch_id is None or user.is_superuser:
        return True
    assigned = getattr(user, "branch_ids", None)
    if assigned is not None:
        return str(branch_id) in {str(b) for b in assigned}
    fixed = getattr(user, "branch_id", None)
    return fixed is None or fixed == branch_id


async def badges(db: AsyncSession, user) -> dict:
    """What waits for this person, per sidebar module (keyed by the module's link), from saved records: only what they may
    decide (their permission, their branches, never their own request). "urgent" = something waiting over 2 days.
    /approvals is the total of approval requests (and credit sales) they may decide; module counts are not added to it twice."""
    from datetime import timedelta

    from app.modules.accounting.models.expense import Expense
    from app.modules.hr.models.leave import LeaveRequest
    from app.modules.procurement.models.requisition import PurchaseRequisition
    from app.modules.sales.models.order import Order
    tenant_id = user.tenant_id
    old = datetime.now(UTC) - timedelta(days=URGENT_AFTER_DAYS)
    perms = set(getattr(user, "permissions_names", []) or [])
    can = lambda name: user.is_superuser or (user.role or "").lower() in ("admin", "owner") or name in perms
    out: dict[str, dict] = {}

    def add(module: str, created, n: int = 1) -> None:
        b = out.setdefault(module, {"count": 0, "urgent": False})
        b["count"] += n
        b["urgent"] = b["urgent"] or (created is not None and created < old)

    rows = (await db.execute(select(ApprovalRequest.kind, ApprovalRequest.branch_id, ApprovalRequest.requested_by, ApprovalRequest.created_at)
                             .where(ApprovalRequest.tenant_id == tenant_id, ApprovalRequest.status == "pending"))).all()
    for kind, branch_id, requested_by, created in rows:
        if requested_by == user.id or not can_decide(user, kind) or not _branch_ok(user, branch_id):
            continue
        add("/approvals", created)
        if kind in MODULE_OF:
            add(MODULE_OF[kind], created)
    if can("credit:approve"):
        for (created,) in (await db.execute(select(Order.ordered_at).where(Order.tenant_id == tenant_id, Order.status == "Awaiting Approval"))).all():
            add("/approvals", created)
            add("/sales", created)
    for perm, model, module, owner_field in (("expenses:approve", Expense, "/expenses", "created_by"),
                                             ("requisitions:approve", PurchaseRequisition, "/procurement", None),
                                             ("leave:approve", LeaveRequest, "/hr", None)):
        if not can(perm):
            continue
        stmt = select(model.created_at, *( [model.branch_id] if hasattr(model, "branch_id") else [] ), *([getattr(model, owner_field)] if owner_field else []))\
            .where(model.tenant_id == tenant_id, model.status == "Pending")
        for row in (await db.execute(stmt)).all():
            created = row[0]
            branch_id = row[1] if hasattr(model, "branch_id") else None
            if owner_field and row[-1] == user.id:
                continue
            if _branch_ok(user, branch_id):
                add(module, created)
    # Manufacturing: work orders waiting for this person's approval (never their own) and batches waiting for a quality decision.
    if can("work_orders:approve"):
        from app.modules.manufacturing.models.production_order import ProductionOrder
        for created, branch_id, created_by in (await db.execute(select(ProductionOrder.submitted_at, ProductionOrder.branch_id, ProductionOrder.created_by).where(
                ProductionOrder.tenant_id == tenant_id, ProductionOrder.status == "submitted"))).all():
            if created_by != user.id and _branch_ok(user, branch_id):
                add("/manufacturing/work-orders", created)
    if can("quality:release"):
        from app.modules.inventory.models.batch import InventoryBatch
        for created, branch_id in (await db.execute(select(InventoryBatch.created_at, InventoryBatch.branch_id).where(
                InventoryBatch.tenant_id == tenant_id, InventoryBatch.status == "pending_inspection"))).all():
            if _branch_ok(user, branch_id):
                add("/manufacturing/quality", created)
    return out
