"""Returnable containers: the customer container ledger, empties inspection, deposits, and the physical pool.

    outstanding = opening + full supplied − accepted empties ± approved adjustments

* Full containers supplied are recorded when a sale of a returnable SKU completes (POS, sales order) or a delivery is closed.
* An empty handed back is `pending` until someone inspects it and grades it reusable, damaged or rejected. Only a reusable or damaged
  empty counts against what the customer holds (a rejected one isn't ours); no returned empty is ever ready for filling until graded
  reusable.
* Deposits are money held for the customer: Dr Cash/Bank/Mobile / Cr Customer Container Deposits (a liability), never revenue. A refund
  is approved by someone other than the person who recorded it, then posts the reverse.
* Adjustments (lost, damaged by the customer, corrections) count once approved by someone else.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.sales.models.container import EMPTY_GRADES, ContainerLedgerEntry

PAY_ACCOUNTS = {"cash": ("1000", "Cash"), "bank": ("1010", "Bank"), "card": ("1010", "Bank"), "mobile": ("1020", "Mobile Money"),
                "mobile_money": ("1020", "Mobile Money")}


async def returnable_asset(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID | None) -> str | None:
    """The container type a SKU goes out in, when its profile says the container comes back."""
    from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile
    if product_id is None:
        return None
    row = (await db.execute(select(ManufacturingSkuProfile.is_returnable, ManufacturingSkuProfile.container_asset_type, ManufacturingSkuProfile.container_model)
                            .where(ManufacturingSkuProfile.tenant_id == tenant_id, ManufacturingSkuProfile.product_id == product_id))).first()
    if row is None or not (row[0] or row[2] == "returnable"):
        return None
    return row[1] or "Returnable container"


def _entry(tenant_id, user_id, **kw) -> ContainerLedgerEntry:
    return ContainerLedgerEntry(id=uuid.uuid4(), tenant_id=tenant_id, created_by=user_id, **kw)


async def _post_deposit(db: AsyncSession, tenant_id: uuid.UUID, user_id, entry: ContainerLedgerEntry, refund: bool) -> None:
    from app.modules.accounting.service.transaction import post_journal
    code, label = PAY_ACCOUNTS.get((entry.payment_method or "cash").lower(), ("1000", "Cash"))
    amount = Decimal(str(entry.amount))
    lines = [(code, label, "credit" if refund else "debit", amount, f"Container deposit {'refunded' if refund else 'received'}"),
             ("2300", "Customer Container Deposits", "debit" if refund else "credit", amount, entry.asset_type)]
    txn = await post_journal(db, tenant_id, user_id, type="deposit", description=f"Container deposit {'refund' if refund else ''} ({entry.asset_type})".replace("  ", " "),
                             branch_id=entry.branch_id, order_id=entry.order_id, client_reference=f"cdep:{entry.id}", lines=lines)
    entry.transaction_id = txn.id


async def record_sale(db: AsyncSession, tenant_id: uuid.UUID, order, user_id, *, empties_received: int = 0, deposit: Decimal | float = 0,
                      deposit_method: str | None = None, delivery_id: uuid.UUID | None = None, quantities: dict | None = None,
                      include_supplied: bool = True) -> list[ContainerLedgerEntry]:
    """Full containers out for every returnable line of a completed sale or delivery; empties handed back wait for inspection; a deposit
    posts to the deposits liability. `quantities` overrides the line quantities (a delivery's delivered quantities)."""
    from app.modules.sales.models.order_item import OrderItem
    items = (await db.execute(select(OrderItem).where(OrderItem.order_id == order.id))).scalars().all()
    # Containers go out once per sale: a sale handed over at the counter records them there, a delivered one when the delivery closes.
    # An exchange sold with a sale option records its own swap (EXCHANGE_REASON); it doesn't count as this sale's containers going out.
    from app.modules.manufacturing.service.sale_options import CONTENTS_KINDS, EXCHANGE_REASON
    already = (await db.execute(select(ContainerLedgerEntry.id).where(ContainerLedgerEntry.tenant_id == tenant_id, ContainerLedgerEntry.order_id == order.id,
                                                                      ContainerLedgerEntry.kind == "supplied",
                                                                      ContainerLedgerEntry.reason.is_distinct_from(EXCHANGE_REASON)).limit(1))).first() is not None
    rows, asset_types = [], []
    for item in items:
        if item.sale_option_id is not None and item.sale_option_kind in CONTENTS_KINDS:
            continue  # a Refill fills the customer's own container; an Exchange recorded its swap at the sale
        asset = await returnable_asset(db, tenant_id, item.product_id)
        qty = int((quantities or {}).get(item.id, item.quantity))
        if asset is None or qty <= 0:
            continue
        asset_types.append(asset)
        if already or not include_supplied:
            continue
        rows.append(_entry(tenant_id, user_id, branch_id=order.branch_id, customer_id=order.customer_id, product_id=item.product_id, asset_type=asset,
                           kind="supplied", quantity=qty, order_id=order.id, delivery_id=delivery_id, status="approved"))
    if (empties_received or deposit) and not asset_types:
        raise ValidationError("Empties and container deposits apply only to returnable products")
    asset = asset_types[0] if asset_types else None
    if empties_received:
        rows.append(_entry(tenant_id, user_id, branch_id=order.branch_id, customer_id=order.customer_id, asset_type=asset, kind="empty_returned",
                           quantity=int(empties_received), order_id=order.id, delivery_id=delivery_id, status="pending"))
    db.add_all(rows)
    if deposit and Decimal(str(deposit)) > 0:
        entry = _entry(tenant_id, user_id, branch_id=order.branch_id, customer_id=order.customer_id, asset_type=asset, kind="deposit_received",
                       amount=Decimal(str(deposit)), order_id=order.id, delivery_id=delivery_id, payment_method=deposit_method or "cash")
        db.add(entry)
        await db.flush()
        await _post_deposit(db, tenant_id, user_id, entry, refund=False)
        rows.append(entry)
    await db.flush()
    return rows


async def record_entry(db: AsyncSession, tenant_id: uuid.UUID, user_id, *, kind: str, customer_id: uuid.UUID | None, asset_type: str, quantity: int = 0,
                       amount: Decimal | float = 0, reason: str | None = None, branch_id: uuid.UUID | None = None,
                       payment_method: str | None = None) -> ContainerLedgerEntry:
    """Opening balances, empties brought back to the counter, adjustments and deposit movements recorded by hand."""
    if kind not in ("opening", "empty_returned", "adjustment", "deposit_received", "deposit_refunded"):
        raise ValidationError("Supplied containers are recorded by the sale or delivery that sends them out")
    if kind in ("adjustment", "deposit_refunded") and not (reason or "").strip():
        raise ValidationError("Give the reason for this container adjustment or refund")
    if kind in ("deposit_received", "deposit_refunded") and Decimal(str(amount or 0)) <= 0:
        raise ValidationError("Give the deposit amount")
    if kind == "deposit_refunded" and Decimal(str(amount)) > await deposit_balance(db, tenant_id, customer_id, asset_type):
        raise ValidationError("The refund is more than the deposit held for this customer")
    status = {"empty_returned": "pending", "adjustment": "pending", "deposit_refunded": "pending"}.get(kind, "approved")
    entry = _entry(tenant_id, user_id, kind=kind, customer_id=customer_id, asset_type=asset_type, quantity=int(quantity or 0),
                   amount=Decimal(str(amount or 0)), reason=reason, branch_id=branch_id, status=status, payment_method=payment_method)
    db.add(entry)
    await db.flush()
    if kind == "deposit_received":
        await _post_deposit(db, tenant_id, user_id, entry, refund=False)
    return entry


async def _get(db, tenant_id, entry_id) -> ContainerLedgerEntry:
    entry = (await db.execute(select(ContainerLedgerEntry).where(ContainerLedgerEntry.id == entry_id, ContainerLedgerEntry.tenant_id == tenant_id)
                              .with_for_update())).scalar_one_or_none()
    if entry is None:
        raise NotFoundError("Container entry not found")
    return entry


async def inspect_empty(db: AsyncSession, tenant_id: uuid.UUID, entry_id: uuid.UUID, user_id, grades: dict[str, int]) -> list[ContainerLedgerEntry]:
    """Grade empties that came back. Several grades split the entry into one graded row each (quantities add up to what was received)."""
    entry = await _get(db, tenant_id, entry_id)
    if entry.kind != "empty_returned" or entry.status != "pending":
        raise ConflictError("Only empties waiting for inspection can be graded")
    grades = {g: int(q) for g, q in grades.items() if int(q or 0) > 0}
    if set(grades) - set(EMPTY_GRADES):
        raise ValidationError("Grade empties as reusable, damaged or rejected")
    if sum(grades.values()) != entry.quantity:
        raise ValidationError(f"Grade all {entry.quantity} empties received (graded {sum(grades.values())})")
    now = datetime.now(UTC)
    first, *rest = grades.items()
    entry.grade, entry.quantity, entry.status, entry.decided_by, entry.decided_at = first[0], first[1], "inspected", user_id, now
    split = []
    for grade, qty in rest:
        split.append(_entry(tenant_id, entry.created_by, branch_id=entry.branch_id, customer_id=entry.customer_id, asset_type=entry.asset_type,
                            kind="empty_returned", quantity=qty, grade=grade, status="inspected", order_id=entry.order_id, delivery_id=entry.delivery_id,
                            decided_by=user_id, decided_at=now, reason=f"Graded with entry {entry.id}"))
    db.add_all(split)
    await db.flush()
    return [entry, *split]


async def decide(db: AsyncSession, tenant_id: uuid.UUID, entry_id: uuid.UUID, actor, approve: bool, note: str | None = None) -> ContainerLedgerEntry:
    """Approve or reject a pending adjustment or deposit refund: never by the person who recorded it (deposit refunds and adjustments
    are under segregation of duties)."""
    from app.core.sod import enforce, is_owner_role
    entry = await _get(db, tenant_id, entry_id)
    if entry.kind not in ("adjustment", "deposit_refunded") or entry.status != "pending":
        raise ConflictError("Only a pending container adjustment or deposit refund can be decided")
    action = "deposit_refund" if entry.kind == "deposit_refunded" else "stock_adjustment"
    await enforce(db, tenant_id, action, creator_id=entry.created_by, actor_id=actor.id, actor_is_owner=is_owner_role(actor), branch_id=entry.branch_id,
                  entity_type="container_entry", entity_id=str(entry.id))
    entry.status, entry.decided_by, entry.decided_at = ("approved" if approve else "rejected"), actor.id, datetime.now(UTC)
    if note:
        entry.reason = f"{entry.reason or ''}\n{note}".strip()
    if approve and entry.kind == "deposit_refunded":
        if Decimal(str(entry.amount)) > await deposit_balance(db, tenant_id, entry.customer_id, entry.asset_type):
            raise ValidationError("The refund is more than the deposit held for this customer")
        await _post_deposit(db, tenant_id, actor.id, entry, refund=True)
    await db.flush()
    return entry


def _counts():
    E = ContainerLedgerEntry
    accepted = (E.kind == "empty_returned") & (E.status == "inspected") & E.grade.in_(("reusable", "damaged"))
    return {
        "opening": func.coalesce(func.sum(case((E.kind == "opening", E.quantity), else_=0)), 0),
        "supplied": func.coalesce(func.sum(case((E.kind == "supplied", E.quantity), else_=0)), 0),
        "empties_accepted": func.coalesce(func.sum(case((accepted, E.quantity), else_=0)), 0),
        "empties_pending": func.coalesce(func.sum(case(((E.kind == "empty_returned") & (E.status == "pending"), E.quantity), else_=0)), 0),
        "adjustments": func.coalesce(func.sum(case(((E.kind == "adjustment") & (E.status == "approved"), E.quantity), else_=0)), 0),
        "deposits": func.coalesce(func.sum(case(((E.kind == "deposit_received") & (E.status == "approved"), E.amount),
                                                ((E.kind == "deposit_refunded") & (E.status == "approved"), -E.amount), else_=0)), 0),
    }


def _row(values: dict) -> dict:
    out = {k: (Decimal(str(v)) if k == "deposits" else int(v)) for k, v in values.items()}
    out["outstanding"] = out["opening"] + out["supplied"] - out["empties_accepted"] + out["adjustments"]
    return out


async def customer_balances(db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID | None = None,
                            branches: list[uuid.UUID] | None = None) -> list[dict]:
    """Per customer and container type: opening, supplied, empties accepted / waiting, adjustments, outstanding and deposit held."""
    E = ContainerLedgerEntry
    counts = _counts()
    stmt = select(E.customer_id, E.asset_type, *counts.values()).where(E.tenant_id == tenant_id)
    if customer_id is not None:
        stmt = stmt.where(E.customer_id == customer_id)
    if branches is not None:
        stmt = stmt.where(E.branch_id.in_(branches))
    rows = (await db.execute(stmt.group_by(E.customer_id, E.asset_type))).all()
    return [{"customer_id": r[0], "asset_type": r[1], **_row(dict(zip(counts, r[2:], strict=True)))} for r in rows]


async def outstanding(db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID, asset_type: str | None = None) -> int:
    return sum(r["outstanding"] for r in await customer_balances(db, tenant_id, customer_id) if asset_type in (None, r["asset_type"]))


async def deposit_balance(db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID | None, asset_type: str) -> Decimal:
    return sum((r["deposits"] for r in await customer_balances(db, tenant_id, customer_id) if r["asset_type"] == asset_type), Decimal(0))


async def pool(db: AsyncSession, tenant_id: uuid.UUID, branches: list[uuid.UUID] | None = None) -> list[dict]:
    """The physical pool of returned empties by container type: waiting for inspection, reusable (the only ones that may be filled),
    damaged and rejected; with what customers still hold and the deposits held, so the ledger reconciles to what is on the floor."""
    E = ContainerLedgerEntry
    stmt = select(E.asset_type,
                  func.coalesce(func.sum(case(((E.kind == "empty_returned") & (E.status == "pending"), E.quantity), else_=0)), 0),
                  func.coalesce(func.sum(case(((E.kind == "empty_returned") & (E.grade == "reusable"), E.quantity), else_=0)), 0),
                  func.coalesce(func.sum(case(((E.kind == "empty_returned") & (E.grade == "damaged"), E.quantity), else_=0)), 0),
                  func.coalesce(func.sum(case(((E.kind == "empty_returned") & (E.grade == "rejected"), E.quantity), else_=0)), 0),
                  ).where(E.tenant_id == tenant_id)
    if branches is not None:
        stmt = stmt.where(E.branch_id.in_(branches))
    rows = (await db.execute(stmt.group_by(E.asset_type))).all()
    held = {}
    for r in await customer_balances(db, tenant_id, branches=branches):
        h = held.setdefault(r["asset_type"], {"issued": 0, "returned": 0, "outstanding": 0, "deposits": Decimal(0)})
        h["issued"] += r["opening"] + r["supplied"]
        h["returned"] += r["empties_accepted"]
        h["outstanding"] += r["outstanding"]
        h["deposits"] += r["deposits"]
    return [{"asset_type": a, "awaiting_inspection": int(p), "ready_for_filling": int(ok), "damaged": int(dmg), "rejected": int(rej),
             **held.get(a, {"issued": 0, "returned": 0, "outstanding": 0, "deposits": Decimal(0)})} for a, p, ok, dmg, rej in rows]
