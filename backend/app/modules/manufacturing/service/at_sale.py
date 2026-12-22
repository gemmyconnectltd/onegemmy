"""Made when sold: a product with no stock of its own (a refill: it exists only once the customer brings the container). Selling it takes
its approved recipe's materials, per unit sold, out of the same branch warehouse the sale uses, in the sale's own transaction:

- each material leaves stock as a "used_at_sale" movement linked to the sale line (reference_type "order_item");
- the line's cost is those materials at their moving-average cost; the sale posts Dr Cost of Goods Sold / Cr Raw Materials (1210),
  never finished goods (1200): the refill is never in stock;
- a void, correction or return puts the materials back (the same "order_item" link) and reverses that cost to 1210;
- what a till may sell is the smallest of (material on hand ÷ quantity per unit) across the recipe.

Optional and binding only where the business chose it: today's passed daily check (e.g. free chlorine) before refill sales.
The made-ahead flow (production orders, its own stock, quality release) is not touched by any of this.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_FLOOR, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.core.stock_context import set_reason
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile

ZERO = Decimal(0)
USED, RETURNED = "used_at_sale", "customer_return"


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


@dataclass
class Need:
    product: Product
    per_unit: Decimal


async def at_sale_ids(db: AsyncSession, tenant_id: uuid.UUID, product_ids) -> set[uuid.UUID]:
    """Which of these products are made when sold."""
    ids = [p for p in product_ids if p]
    if not ids:
        return set()
    rows = await db.execute(select(ManufacturingSkuProfile.product_id).where(
        ManufacturingSkuProfile.tenant_id == tenant_id, ManufacturingSkuProfile.product_id.in_(ids),
        ManufacturingSkuProfile.make_mode == "at_sale", ManufacturingSkuProfile.is_active.is_(True)))
    return set(rows.scalars().all())


async def recipe(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, name: str = "") -> list[Need]:
    """The approved recipe's materials per unit sold (wastage included, optional lines left out). Refused without one."""
    from app.modules.manufacturing.service.batches import is_tracked
    from app.modules.manufacturing.service.bom_engine import approved_for, lines
    bom = await approved_for(db, tenant_id, product_id)
    if bom is None:
        raise ValidationError(f"'{name or 'This product'}' is made when sold but has no approved recipe, so it can't be sold. Approve its recipe first.")
    out: list[Need] = []
    for line in await lines(db, bom):
        if line.is_optional or line.product_id is None:
            continue
        product = await db.get(Product, line.product_id)
        if product is None or product.tenant_id != tenant_id:
            raise ValidationError(f"A material of '{name}' is no longer in this business. Update its recipe.")
        if await is_tracked(db, tenant_id, product.id):
            raise ValidationError(f"'{product.name}' is tracked in batches, which needs a quality release before use, so it can't be used at sale. "
                                  f"Make '{name}' ahead with production orders instead.")
        out.append(Need(product, line.per_unit + line.wastage_per_unit))
    if not out:
        raise ValidationError(f"The approved recipe of '{name}' has no materials. Add them to the recipe first.")
    return out


async def check_recipe(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, name: str) -> None:
    """For product details: made when sold needs an approved recipe with materials that can be used at sale."""
    await recipe(db, tenant_id, product_id, name)


def _how_many(on_hand: Decimal, per_unit: Decimal) -> Decimal:
    return (max(on_hand, ZERO) / per_unit).to_integral_value(rounding=ROUND_FLOOR) if per_unit > 0 else Decimal(10**9)


async def availability(db: AsyncSession, tenant_id: uuid.UUID, product_ids, warehouse_id: uuid.UUID | None) -> dict[uuid.UUID, dict]:
    """{product: {available, limiting, made_at_sale, problem}} for the made-when-sold products among these: how many can be sold from
    the materials in this warehouse (the business's stock without warehouses), and the material that runs out first."""
    ids = await at_sale_ids(db, tenant_id, product_ids)
    if not ids:
        return {}
    on_hand: dict | None = None
    if warehouse_id is not None:
        from app.modules.inventory.service.branch_stock import stock_in
        on_hand = await stock_in(db, tenant_id, {warehouse_id})
    names = dict((await db.execute(select(Product.id, Product.name).where(Product.id.in_(ids)))).all())
    out: dict[uuid.UUID, dict] = {}
    for pid in ids:
        try:
            needs = await recipe(db, tenant_id, pid, names.get(pid, ""))
        except ValidationError as exc:
            out[pid] = {"made_at_sale": True, "available": 0, "limiting": None, "problem": exc.detail if hasattr(exc, "detail") else str(exc)}
            continue
        best, limiting = None, None
        for n in needs:
            have = on_hand.get((n.product.id, None), ZERO) if on_hand is not None else _d(n.product.stock)
            can = _how_many(have, n.per_unit)
            if best is None or can < best:
                best, limiting = can, n.product.name
        out[pid] = {"made_at_sale": True, "available": int(best or 0), "limiting": limiting, "problem": None}
    return out


async def lock_materials(db: AsyncSession, tenant_id: uuid.UUID, product_ids) -> None:
    """Lock the materials of the made-when-sold products being sold (so two tills can't both sell the last litres)."""
    from app.modules.inventory.repository.product import ProductRepository
    materials: set[uuid.UUID] = set()
    for pid in await at_sale_ids(db, tenant_id, product_ids):
        from app.modules.manufacturing.service.bom_engine import approved_for
        bom = await approved_for(db, tenant_id, pid)
        if bom is not None:
            materials |= {i.component_product_id for i in bom.items if i.component_product_id}
    if materials:
        await ProductRepository(db).lock_stock(tenant_id, materials, set())


async def check_gate(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None) -> None:
    """Where the business switched it on: refill sales need today's daily check, passed, for this branch (or for the whole business)."""
    from app.modules.manufacturing.service.settings import is_on
    if not await is_on(db, tenant_id, "daily_check_blocks_sales"):
        return
    from app.modules.manufacturing.models.daily_check import DailyCheck
    today = await business_today(db, tenant_id)
    rows = (await db.execute(select(DailyCheck.result).where(
        DailyCheck.tenant_id == tenant_id, DailyCheck.check_date == today,
        (DailyCheck.branch_id == branch_id) | DailyCheck.branch_id.is_(None)))).scalars().all()
    if not rows:
        raise ValidationError("Today's water check hasn't been recorded, so refills can't be sold yet. Record it in Manufacturing › Quality.")
    if "fail" in rows:
        raise ValidationError("Today's water check failed, so refills can't be sold. Fix the water and record a new passed check in Manufacturing › Quality.")


async def business_today(db: AsyncSession, tenant_id: uuid.UUID) -> date:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    from app.modules.tenants.models import Tenant
    name = (await db.execute(select(Tenant.timezone).where(Tenant.id == tenant_id))).scalar_one_or_none() or "UTC"
    try:
        zone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    return datetime.now(zone).date()


async def take(db: AsyncSession, needs: list[Need], qty: Decimal, item, order, stock, label: str, reference_type: str = "order_item") -> Decimal:
    """Take each need × `qty` out of the sale's warehouse (or the business's stock without warehouses) as "used_at_sale" movements linked to
    the sale line; refused, naming the material, when one is short. Returns their cost at each material's moving-average cost."""
    warehouse_id = getattr(stock, "warehouse_id", None)
    cost = ZERO
    for n in needs:
        need = n.per_unit * qty
        in_warehouse = stock is not None and warehouse_id is not None
        have = (stock.on_hand.get((n.product.id, None), ZERO) - stock.used.get((n.product.id, None), ZERO)) if in_warehouse else _d(n.product.stock)
        if have < need:
            left = int(_how_many(have, n.per_unit))
            raise ValidationError(f"Not enough {n.product.name} for {float(qty):g} × {label}: {left:g} can be sold "
                                  f"({float(max(have, ZERO)):g} {n.product.name} on hand, {float(n.per_unit):g} per unit).")
        if in_warehouse:
            stock.take(n.product, None, float(need), n.product.name)
        set_reason(USED, reference_type=reference_type, reference_id=item.id, reference_number=getattr(order, "order_number", None),
                   note=f"Used at sale: {label}", warehouse_id=warehouse_id)
        n.product.stock = _d(n.product.stock) - need
        await db.flush()
        cost += need * _d(n.product.cost)
    return cost


async def issue(db: AsyncSession, tenant_id: uuid.UUID, item, quantity: float, order, stock, user_id: uuid.UUID | None) -> Decimal:
    """Take the recipe's materials for `quantity` units of a made-when-sold line out of stock; returns their cost (moving average).
    The product itself never moves: it has no stock. `stock` is the sale's _SaleStock (the branch warehouse), or None."""
    await check_gate(db, tenant_id, getattr(order, "branch_id", None))
    qty = _d(quantity)
    cost = await take(db, await recipe(db, tenant_id, item.product_id, item.product_name), qty, item, order, stock, item.product_name)
    item.cost_at_sale = float((cost / qty) if qty else ZERO)
    return cost


async def put_back(db: AsyncSession, tenant_id: uuid.UUID, order_item_id: uuid.UUID, share: Decimal, note: str,
                   warehouse_id: uuid.UUID | None = None, reference_number: str | None = None) -> bool:
    """Put back `share` (1 = all) of what a made-when-sold line took, not counting what was already put back. False when the line took
    nothing at sale (a normal product: the caller restocks it as before)."""
    from app.modules.inventory.models.warehouse import StockMovement
    rows = (await db.execute(select(StockMovement.product_id, StockMovement.movement_type, StockMovement.warehouse_id, func.sum(StockMovement.quantity))
                             .where(StockMovement.tenant_id == tenant_id, StockMovement.reference_type == "order_item",
                                    StockMovement.reference_id == order_item_id, StockMovement.movement_type.in_([USED, RETURNED]))
                             .group_by(StockMovement.product_id, StockMovement.movement_type, StockMovement.warehouse_id))).all()
    used = {(p, w): -_d(q) for p, kind, w, q in rows if kind == USED}
    if not used:
        return False
    back = {}
    for p, kind, w, q in rows:
        if kind == RETURNED:
            back[(p, w)] = back.get((p, w), ZERO) + _d(q)
    for (product_id, wh), taken in used.items():
        amount = min(taken * share, taken - back.get((product_id, wh), ZERO))
        if amount <= 0:
            continue
        product = await db.get(Product, product_id)
        if product is None:
            continue
        set_reason(RETURNED, reference_type="order_item", reference_id=order_item_id, reference_number=reference_number, note=note,
                   warehouse_id=warehouse_id or wh)
        product.stock = _d(product.stock) + amount
        await db.flush()
    return True


async def made_at_sale_line(db: AsyncSession, tenant_id: uuid.UUID, order_item_id: uuid.UUID) -> bool:
    """Did this sale line take its recipe's materials at sale (so its cost sits in raw materials, 1210)?"""
    from app.modules.inventory.models.warehouse import StockMovement
    return (await db.execute(select(StockMovement.id).where(StockMovement.tenant_id == tenant_id, StockMovement.reference_type == "order_item",
                                                            StockMovement.reference_id == order_item_id, StockMovement.movement_type == USED)
                             .limit(1))).first() is not None


# ── Daily checks ─────────────────────────────────────────────────────────────

def _check_row(c, names: dict) -> dict:
    return {"id": c.id, "branch_id": c.branch_id, "branch": names.get(c.branch_id), "check_date": c.check_date, "tank": c.tank, "name": c.name,
            "value": c.value, "result": c.result, "notes": c.notes, "recorded_by": c.recorded_by, "created_at": c.created_at}


async def blocks_sales(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    from app.modules.manufacturing.service.settings import is_on
    return await is_on(db, tenant_id, "daily_check_blocks_sales")


async def daily_checks(db: AsyncSession, tenant_id: uuid.UUID, on: date, branches) -> list[dict]:
    from app.modules.manufacturing.models.daily_check import DailyCheck
    from app.modules.tenants.models import Branch
    stmt = select(DailyCheck).where(DailyCheck.tenant_id == tenant_id, DailyCheck.check_date == on).order_by(DailyCheck.created_at.desc())
    if branches is not None:
        stmt = stmt.where(DailyCheck.branch_id.in_(list(branches)) | DailyCheck.branch_id.is_(None))
    rows = (await db.execute(stmt)).scalars().all()
    ids = {r.branch_id for r in rows if r.branch_id}
    names = dict((await db.execute(select(Branch.id, Branch.name).where(Branch.id.in_(ids)))).all()) if ids else {}
    return [_check_row(r, names) for r in rows]


async def record_daily_check(db: AsyncSession, user, data: dict, active_branch: uuid.UUID | None) -> dict:
    """Record today's check (name, value, pass/fail) for a branch and tank. Never edited: a new check replaces a failed one for the day."""
    from app.core.branches import visible_branches
    from app.modules.audit.service import record_audit
    from app.modules.manufacturing.models.daily_check import RESULTS, DailyCheck
    tenant_id = user.tenant_id
    name = str(data.get("name") or "").strip()
    result = str(data.get("result") or "").strip().lower()
    if not name:
        raise ValidationError("Name the check (for example Free chlorine)")
    if result not in RESULTS:
        raise ValidationError("Choose Pass or Fail")
    branch_id = data.get("branch_id") or active_branch or getattr(user, "branch_id", None)
    branch_id = uuid.UUID(str(branch_id)) if branch_id else None
    allowed = visible_branches(user, active_branch)
    if branch_id is not None and allowed is not None and branch_id not in allowed:
        raise ValidationError("This branch is not assigned to your account")
    row = DailyCheck(tenant_id=tenant_id, branch_id=branch_id, check_date=await business_today(db, tenant_id), name=name[:120],
                     tank=(str(data.get("tank") or "").strip() or None), value=(str(data.get("value") or "").strip()[:60] or None),
                     result=result, notes=(str(data.get("notes") or "").strip() or None), recorded_by=user.id)
    db.add(row)
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=getattr(user, "full_name", None), action="daily_check.record",
                       entity_type="daily_check", entity_id=str(row.id),
                       summary=f"Daily check {name}{' (' + row.tank + ')' if row.tank else ''}: {result}{' · ' + row.value if row.value else ''}")
    await db.commit()
    return (await daily_checks(db, tenant_id, row.check_date, None))[0] if row else {}
