"""Inventory reports beyond valuation: stock alerts with suggested reorder quantities, value by warehouse, ABC analysis and ageing stock.
Every figure comes from the stock ledger, products and completed sales; nothing is estimated. Quantities are in base units, also shown
as packages and loose units."""
import uuid
from datetime import UTC, date, datetime, time
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.inventory.models.category import Category
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.warehouse import StockMovement, Warehouse
from app.modules.inventory.service.packaging import describe, packages_for

ZERO = Decimal(0)


def _d(v) -> Decimal:
    return Decimal(str(v if v is not None else 0))


def _f(v) -> float:
    return float(_d(v).quantize(Decimal("0.001")))


async def _scope(db: AsyncSession, user, branch_id: uuid.UUID | None) -> set[uuid.UUID] | None:
    from app.modules.inventory.service.branch_stock import viewing_warehouses
    return await viewing_warehouses(db, user, branch_id)


async def _stock(db: AsyncSession, user, branch_id: uuid.UUID | None) -> dict[uuid.UUID, Decimal] | None:
    """Product stock in the warehouses this person (or the chosen branch) sees; None: the business-wide figure on the product."""
    allowed = await _scope(db, user, branch_id)
    if allowed is None:
        return None
    from app.modules.inventory.service.branch_stock import stock_in
    out: dict[uuid.UUID, Decimal] = {}
    for (pid, vid), qty in (await stock_in(db, user.tenant_id, allowed)).items():
        if vid is None:
            out[pid] = out.get(pid, ZERO) + qty
    return out


async def _products(db: AsyncSession, tenant_id: uuid.UUID) -> list[Product]:
    return list((await db.execute(select(Product).where(Product.tenant_id == tenant_id, Product.is_active.is_(True), Product.has_variants.is_(False),
                                                          Product.item_type != "service").order_by(Product.name))).unique().scalars())


# ── Alerts ─────────────────────────────────────────────────────────────────────

async def alerts(db: AsyncSession, user, branch_id: uuid.UUID | None, *, status: str | None, warehouse_id: uuid.UUID | None) -> dict:
    """Products at or below their reorder level, per warehouse when warehouses are on. The suggested order tops stock back up to twice
    the reorder level, in whole purchase packages when the product is bought by the package."""
    tenant_id = user.tenant_id
    from app.modules.inventory.service.stock_ledger import has_warehouses
    products = {p.id: p for p in await _products(db, tenant_id)}
    packs = await packages_for(db, tenant_id, set(products))
    levels: dict = {}
    if branch_id is not None:
        from app.modules.inventory.service.branch_inventory import branch_levels
        levels = await branch_levels(db, tenant_id, branch_id)
    rows = []
    if await has_warehouses(db, tenant_id):
        from app.modules.inventory.service.stock_ledger import balances
        allowed = await _scope(db, user, branch_id)
        names = {w.id: w for w in (await db.execute(select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.is_active.is_(True)))).unique().scalars()}
        held = {(w, p): q for (w, p, v), q in (await balances(db, tenant_id)).items() if v is None}
        places = [w for w in names if (allowed is None or w in allowed) and (warehouse_id is None or w == warehouse_id)]
        for p in products.values():
            for w in places:
                qty = held.get((w, p.id), ZERO)
                rows.append((p, w, names[w].name, qty))
    else:
        for p in products.values():
            rows.append((p, None, None, _d(p.stock)))
    out = []
    for p, w, wname, qty in rows:
        level = _d(levels.get((p.id, None), p.min_stock))
        if level <= 0 and qty > 0:
            continue
        if qty > level:
            continue
        state = "out" if qty <= 0 else "low"
        if status and state != status:
            continue
        need = max(level * 2 - qty, ZERO) if level > 0 else ZERO
        default = next((x for x in packs.get(p.id, []) if x.is_purchase_default), None)
        if default is not None and need > 0:
            size = _d(default.units_per_package)
            need = (need / size).to_integral_value(rounding=ROUND_CEILING) * size
        unit = p.unit.name if p.unit else None
        out.append({"product_id": p.id, "variant_id": None, "name": p.name, "sku": p.sku, "category": p.category.name if p.category else None,
                    "warehouse_id": w, "warehouse": wname, "stock": _f(qty), "stock_display": describe(qty, packs.get(p.id, []), unit),
                    "reorder_level": _f(level), "status": state, "suggested": _f(need), "suggested_display": describe(need, packs.get(p.id, []), unit) if need > 0 else "—",
                    "unit": unit})
    out.sort(key=lambda r: (r["status"] != "out", r["name"].lower(), r["warehouse"] or ""))
    return {"rows": out[:1000], "low": sum(1 for r in out if r["status"] == "low"), "out": sum(1 for r in out if r["status"] == "out")}


# ── Value by warehouse ─────────────────────────────────────────────────────────

async def value_by_warehouse(db: AsyncSession, user, branch_id: uuid.UUID | None) -> list[dict]:
    from app.modules.inventory.service.stock_ledger import balances
    from app.modules.tenants.models import Branch
    tenant_id = user.tenant_id
    allowed = await _scope(db, user, branch_id)
    cost = {pid: (_d(c), {}) for pid, c in (await db.execute(select(Product.id, Product.cost).where(Product.tenant_id == tenant_id))).all()}
    from app.modules.inventory.models.variant import ProductVariant
    vcost = {vid: _d(c) for vid, c in (await db.execute(select(ProductVariant.id, ProductVariant.cost).join(Product, Product.id == ProductVariant.product_id)
                                                          .where(Product.tenant_id == tenant_id))).all() if c is not None}
    totals: dict[uuid.UUID, dict] = {}
    for (w, p, v), qty in (await balances(db, tenant_id)).items():
        if allowed is not None and w not in allowed or qty == 0:
            continue
        t = totals.setdefault(w, {"products": set(), "units": ZERO, "value": ZERO})
        t["products"].add(p)
        t["units"] += qty
        t["value"] += qty * (vcost.get(v) if v and v in vcost else cost.get(p, (ZERO, {}))[0])
    rows = (await db.execute(select(Warehouse.id, Warehouse.name, Warehouse.code, Branch.name).outerjoin(Branch, Branch.id == Warehouse.branch_id)
                             .where(Warehouse.tenant_id == tenant_id))).all()
    out = []
    for wid, name, code, branch in rows:
        if allowed is not None and wid not in allowed:
            continue
        t = totals.get(wid, {"products": set(), "units": ZERO, "value": ZERO})
        out.append({"warehouse_id": wid, "warehouse": name, "code": code, "branch": branch, "products": len(t["products"]), "units": _f(t["units"]),
                    "cost_value": float(t["value"].quantize(Decimal("0.01")))})
    out.sort(key=lambda r: -r["cost_value"])
    return out


# ── ABC analysis ───────────────────────────────────────────────────────────────

async def abc(db: AsyncSession, user, branch_id: uuid.UUID | None, start: date, end: date) -> dict:
    """Products ranked by sales revenue in the period: A = the first 80% of revenue, B = the next 15%, C = the rest (including products
    that did not sell). Completed sales only, in the base currency."""
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    tenant_id = user.tenant_id
    stmt = (select(OrderItem.product_id, func.coalesce(func.sum(OrderItem.quantity), 0), func.coalesce(func.sum(OrderItem.line_total), 0))
            .join(Order, Order.id == OrderItem.order_id)
            .where(Order.tenant_id == tenant_id, Order.status == "Completed", Order.archived_at.is_(None), OrderItem.product_id.isnot(None),
                   Order.ordered_at >= datetime.combine(start, time.min, UTC), Order.ordered_at <= datetime.combine(end, time.max, UTC))
            .group_by(OrderItem.product_id))
    if branch_id is not None:
        stmt = stmt.where(Order.branch_id == branch_id)
    sold = {pid: (_d(q), _d(r)) for pid, q, r in (await db.execute(stmt)).all()}
    products = await _products(db, tenant_id)
    stock = await _stock(db, user, branch_id)
    total = sum((r for _, r in sold.values()), ZERO)
    ranked = sorted(products, key=lambda p: (-(sold.get(p.id, (ZERO, ZERO))[1]), p.name.lower()))
    out, running = [], ZERO
    totals = {k: {"products": 0, "revenue": 0.0} for k in "ABC"}
    for p in ranked:
        qty, revenue = sold.get(p.id, (ZERO, ZERO))
        share = (revenue / total * 100) if total else ZERO
        before = running
        running += share
        klass = "A" if revenue > 0 and before < 80 else "B" if revenue > 0 and before < 95 else "C"
        have = stock.get(p.id, ZERO) if stock is not None else _d(p.stock)
        out.append({"product_id": p.id, "name": p.name, "sku": p.sku, "category": p.category.name if p.category else None, "quantity_sold": _f(qty),
                    "revenue": float(revenue.quantize(Decimal("0.01"))), "share": float(share.quantize(Decimal("0.01"))), "cumulative": float(min(running, Decimal(100)).quantize(Decimal("0.01"))),
                    "class": klass, "stock": _f(have), "cost_value": float((have * _d(p.cost)).quantize(Decimal("0.01")))})
        totals[klass]["products"] += 1
        totals[klass]["revenue"] += float(revenue)
    return {"rows": out, "totals": totals, "revenue": float(total)}


# ── Ageing ─────────────────────────────────────────────────────────────────────

BUCKETS = (("0–30 days", 30), ("31–60 days", 60), ("61–90 days", 90), ("91–180 days", 180), ("Over 180 days", None))


async def ageing(db: AsyncSession, user, branch_id: uuid.UUID | None) -> dict:
    """Stock on hand by how long since the item last went out (sold, used or moved out); items that never went out are aged from when
    they last came in. Taken from the stock ledger; a business without warehouses uses its sales instead."""
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    tenant_id = user.tenant_id
    products = [p for p in await _products(db, tenant_id)]
    stock = await _stock(db, user, branch_id)
    allowed = await _scope(db, user, branch_id)
    moves = select(StockMovement.product_id, func.max(StockMovement.created_at).filter(StockMovement.quantity > 0),
                   func.max(StockMovement.created_at).filter(StockMovement.quantity < 0)).where(StockMovement.tenant_id == tenant_id)
    if allowed is not None:
        moves = moves.where(StockMovement.warehouse_id.in_(allowed or {None}))
    last = {pid: (i, o) for pid, i, o in (await db.execute(moves.group_by(StockMovement.product_id))).all()}
    if not last:
        sales = (await db.execute(select(OrderItem.product_id, func.max(Order.ordered_at)).join(Order, Order.id == OrderItem.order_id)
                                  .where(Order.tenant_id == tenant_id, Order.status == "Completed", OrderItem.product_id.isnot(None))
                                  .group_by(OrderItem.product_id))).all()
        last = {pid: (None, at) for pid, at in sales}
    packs = await packages_for(db, tenant_id, {p.id for p in products})
    now = datetime.now(UTC)
    rows, buckets = [], {name: {"bucket": name, "products": 0, "cost_value": 0.0} for name, _ in BUCKETS}
    buckets["Never moved"] = {"bucket": "Never moved", "products": 0, "cost_value": 0.0}
    for p in products:
        have = stock.get(p.id, ZERO) if stock is not None else _d(p.stock)
        if have <= 0:
            continue
        came, went = last.get(p.id, (None, None))
        since = went or came or p.created_at
        days = (now - since).days if since else None
        bucket = "Never moved" if days is None else next(name for name, limit in BUCKETS if limit is None or days <= limit)
        value = float((have * _d(p.cost)).quantize(Decimal("0.01")))
        unit = p.unit.name if p.unit else None
        rows.append({"product_id": p.id, "name": p.name, "sku": p.sku, "category": p.category.name if p.category else None, "stock": _f(have),
                     "stock_display": describe(have, packs.get(p.id, []), unit), "cost_value": value, "last_in": came, "last_out": went,
                     "days_since_out": days, "bucket": bucket})
        buckets[bucket]["products"] += 1
        buckets[bucket]["cost_value"] += value
    rows.sort(key=lambda r: -(r["days_since_out"] or 0))
    return {"rows": rows, "buckets": list(buckets.values())}


async def by_category(db: AsyncSession, user, branch_id: uuid.UUID | None) -> list[dict]:
    """Stock value per category (cost and retail), for the valuation screen's category view."""
    products = await _products(db, user.tenant_id)
    stock = await _stock(db, user, branch_id)
    names = {c.id: c.name for c in (await db.execute(select(Category).where(Category.tenant_id == user.tenant_id))).scalars()}
    out: dict = {}
    for p in products:
        have = stock.get(p.id, ZERO) if stock is not None else _d(p.stock)
        row = out.setdefault(p.category_id, {"category_id": p.category_id, "category": names.get(p.category_id, "Uncategorised"), "products": 0, "units": ZERO,
                                             "cost_value": ZERO, "retail_value": ZERO})
        row["products"] += 1
        row["units"] += max(have, ZERO)
        row["cost_value"] += max(have, ZERO) * _d(p.cost)
        row["retail_value"] += max(have, ZERO) * _d(p.price)
    return sorted(({**r, "units": _f(r["units"]), "cost_value": float(r["cost_value"].quantize(Decimal("0.01"))),
                    "retail_value": float(r["retail_value"].quantize(Decimal("0.01")))} for r in out.values()), key=lambda r: -r["cost_value"])
