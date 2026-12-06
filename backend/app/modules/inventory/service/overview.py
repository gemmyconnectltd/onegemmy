"""Inventory Overview (/inventory): one request for the whole page, built from the services the other stock pages use.

- Figures, health and the top products come from `inventory_valuation` with the same branch scoping and branch reorder levels as
  Inventory → Valuation and Products (`viewing_warehouses`, `stock_in`, `branch_levels`), so every number reconciles with them.
- The value trend, movement summary and recent movements come from the stock ledger (`inventory_stock_movements`). A business
  that keeps one business-wide stock figure (no warehouses) has no ledger: those parts say "not tracked" (None), never zero.
- Value over time is each day's units on hand from the ledger at the products' current cost, the rule the Daily report uses for
  its closing stock value. Historical cost is not stored, so a past day is valued at today's cost; the page says so.

Strictly one tenant; a branch-limited person only ever sees their branches' warehouses (`viewing_warehouses`).
"""
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import Date, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cost_visibility import at_cost
from app.core.exceptions import ForbiddenError, ValidationError
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.variant import ProductVariant
from app.modules.inventory.models.warehouse import StockMovement, Warehouse

ADJUSTING = {"adjustment", "count"}
ZERO = Decimal(0)


def _can(user, permission: str) -> bool:
    return bool(user.is_superuser or permission in user.permissions_names)


def _approver(user, permission: str) -> bool:
    """Actually given the permission (the everyone-can-view baseline does not count), as the stock count routes check."""
    return bool(user.is_superuser or (getattr(user, "role", "") or "").lower() in ("admin", "owner", "owner/ceo")
                or permission in (getattr(user, "role_permissions_names", None) or user.permissions_names))


def grain_for(days: int) -> str:
    return "day" if days <= 62 else "week" if days <= 366 else "month"


def _bucket(d: date, grain: str) -> date:
    return d if grain == "day" else d - timedelta(days=d.weekday()) if grain == "week" else d.replace(day=1)


def _next(d: date, grain: str) -> date:
    return d + timedelta(days=1) if grain == "day" else d + timedelta(days=7) if grain == "week" else (d.replace(day=28) + timedelta(days=4)).replace(day=1)


async def _ledger_scope(db: AsyncSession, tenant_id: uuid.UUID, warehouses: set[uuid.UUID] | None) -> set[uuid.UUID] | None:
    """The warehouses the ledger figures cover: the viewing scope, or every warehouse of the business. None: no ledger kept."""
    if warehouses is not None:
        return warehouses
    ids = set((await db.execute(select(Warehouse.id).where(Warehouse.tenant_id == tenant_id))).scalars().all())
    return ids or None


async def _trend(db: AsyncSession, tenant_id: uuid.UUID, wh: set[uuid.UUID], zone: ZoneInfo, start: date, end: date) -> dict:
    """Units and value on hand at the end of each day/week/month of the period and, point for point, of the previous period."""
    days = (end - start).days + 1
    grain = grain_for(days)
    p_end = start - timedelta(days=1)
    p_start = p_end - timedelta(days=days - 1)
    cost = func.coalesce(ProductVariant.cost, Product.cost, 0)
    day = cast(func.timezone(zone.key, StockMovement.created_at), Date)
    base = (select(func.coalesce(func.sum(StockMovement.quantity), 0), func.coalesce(func.sum(StockMovement.quantity * cost), 0))
            .select_from(StockMovement).join(Product, Product.id == StockMovement.product_id)
            .outerjoin(ProductVariant, ProductVariant.id == StockMovement.variant_id)
            .where(StockMovement.tenant_id == tenant_id, StockMovement.warehouse_id.in_(wh)))
    opening = (await db.execute(base.where(StockMovement.created_at < datetime.combine(p_start, time.min, zone)))).one()
    # {day: (units moved, value moved)} from the start of the previous period to the end of this one.
    daily = {r[2]: (Decimal(str(r[0])), Decimal(str(r[1]))) for r in (await db.execute(
        base.add_columns(day).where(StockMovement.created_at >= datetime.combine(p_start, time.min, zone),
                                    StockMovement.created_at < datetime.combine(end + timedelta(days=1), time.min, zone)).group_by(day))).all()}

    def series(a: date, b: date, units: Decimal, value: Decimal) -> tuple[list[dict], Decimal, Decimal]:
        out, cursor = [], _bucket(a, grain)
        d = a
        while cursor <= b:
            close = min(_next(cursor, grain) - timedelta(days=1), b)
            while d <= close:
                du, dv = daily.get(d, (ZERO, ZERO))
                units, value = units + du, value + dv
                d += timedelta(days=1)
            out.append({"date": cursor.isoformat(), "units": float(units), "value": at_cost(float(round(value, 2)))})
            cursor = _next(cursor, grain)
        return out, units, value

    o_units, o_value = Decimal(str(opening[0])), Decimal(str(opening[1]))
    previous, units_at_start, value_at_start = series(p_start, p_end, o_units, o_value)
    current, units_now, value_now = series(start, end, units_at_start, value_at_start)
    points = [{**c, "previous_value": previous[i]["value"] if i < len(previous) else None, "previous_units": previous[i]["units"] if i < len(previous) else None}
              for i, c in enumerate(current)]
    return {"grain": grain, "points": points, "previous_from": p_start, "previous_to": p_end,
            "start": {"units": float(units_at_start), "value": at_cost(float(round(value_at_start, 2)))},
            "end": {"units": float(units_now), "value": at_cost(float(round(value_now, 2)))}}


async def _movements(db: AsyncSession, tenant_id: uuid.UUID, wh: set[uuid.UUID], zone: ZoneInfo, start: date, end: date, whole_business: bool) -> dict:
    """Units received, issued, transferred and adjusted in the period. With every branch in view a transfer is counted once (the
    units that arrived), never as both an issue and a receipt."""
    rows = (await db.execute(select(StockMovement.movement_type, func.coalesce(func.sum(StockMovement.quantity).filter(StockMovement.quantity > 0), 0),
                                    func.coalesce(-func.sum(StockMovement.quantity).filter(StockMovement.quantity < 0), 0), func.count(StockMovement.id))
                             .where(StockMovement.tenant_id == tenant_id, StockMovement.warehouse_id.in_(wh),
                                    StockMovement.created_at >= datetime.combine(start, time.min, zone),
                                    StockMovement.created_at < datetime.combine(end + timedelta(days=1), time.min, zone))
                             .group_by(StockMovement.movement_type))).all()
    out = {k: {"units": 0.0, "count": 0} for k in ("received", "issued", "transferred", "adjusted")}
    transfer_in = transfer_out = 0.0
    for kind, inward, outward, n in rows:
        inward, outward = float(inward), float(outward)
        if kind == "transfer_in":
            transfer_in += inward
            out["transferred"]["count"] += n
        elif kind == "transfer_out":
            transfer_out += outward
            if not whole_business:
                out["transferred"]["count"] += n
        elif kind in ADJUSTING:
            out["adjusted"]["units"] += inward + outward
            out["adjusted"]["count"] += n
        else:  # receipts, sales, returns, damage, production: in is received, out is issued
            out["received"]["units"] += inward
            out["issued"]["units"] += outward
            out["received" if inward else "issued"]["count"] += n
    out["transferred"]["units"] = transfer_in if whole_business else transfer_in + transfer_out
    out["transferred"]["in"], out["transferred"]["out"] = transfer_in, transfer_out
    return out


async def _alerts(db: AsyncSession, user, tenant_id: uuid.UUID, report, branches: list[uuid.UUID] | None, wh: set[uuid.UUID] | None, branch_q: str) -> list[dict]:
    """Only what applies now, for the branch in view, and what this person can act on."""
    from app.modules.inventory.models.transfer import StockTransfer
    from app.modules.inventory.models.warehouse import StockCount

    s = report.summary
    items: list[dict] = []
    negative = sum(1 for line in report.lines if line.stock < 0)
    if negative:
        items.append({"kind": "negative", "tone": "error", "count": negative, "title": f"{negative} item{'s' if negative != 1 else ''} below zero",
                      "detail": "Sold or moved more than was recorded. Check and correct the stock.", "action": "Review", "href": f"/inventory/products?stock=negative{branch_q}"})
    if s.out_of_stock_count:
        items.append({"kind": "out", "tone": "error", "count": s.out_of_stock_count, "title": f"{s.out_of_stock_count} out of stock",
                      "detail": "Can't be sold until restocked", "action": "Restock", "href": f"/inventory/products?stock=out{branch_q}"})
    if s.low_stock_count:
        items.append({"kind": "low", "tone": "warning", "count": s.low_stock_count, "title": f"{s.low_stock_count} below reorder level",
                      "detail": "Reorder before they run out", "action": "View", "href": f"/inventory/products?stock=low{branch_q}"})
    vat = int((await db.execute(select(func.count(Product.id)).where(Product.tenant_id == tenant_id, Product.is_active.is_(True), Product.vat_treatment.is_(None)))).scalar_one())
    if vat:
        items.append({"kind": "vat", "tone": "warning", "count": vat, "title": f"{vat} without VAT treatment",
                      "detail": "Sold at the standard rate until reviewed", "action": "Review", "href": "/inventory/products?vat=not_reviewed"})
    stmt = select(func.count(StockTransfer.id), func.count(StockTransfer.id).filter(StockTransfer.status == "in_transit")).where(
        StockTransfer.tenant_id == tenant_id, StockTransfer.status.in_(("pending", "in_transit")))
    if branches is not None:
        stmt = stmt.where(or_(StockTransfer.from_branch_id.in_(branches), StockTransfer.to_branch_id.in_(branches)))
    pending, on_the_way = (await db.execute(stmt)).one()
    if pending:
        items.append({"kind": "transfers", "tone": "info", "count": int(pending), "title": f"{pending} transfer{'s' if pending != 1 else ''} not completed",
                      "detail": f"{on_the_way} on the way, {pending - on_the_way} waiting to be sent", "action": "Open", "href": "/inventory/transfers"})
    if _approver(user, "stock:approve") and wh:
        counts = int((await db.execute(select(func.count(StockCount.id)).where(StockCount.tenant_id == tenant_id, StockCount.status == "Submitted",
                                                                               StockCount.warehouse_id.in_(wh)))).scalar_one())
        if counts:
            items.append({"kind": "counts", "tone": "info", "count": counts, "title": f"{counts} stock count{'s' if counts != 1 else ''} to approve",
                          "detail": "Counted, waiting for your decision", "action": "Approve", "href": "/inventory/counts"})
    return items


async def inventory_overview(db: AsyncSession, user, start: date, end: date, branch_id: uuid.UUID | None) -> dict:
    from app.modules.inventory.service import branch_stock
    from app.modules.inventory.service.branch_inventory import branch_levels
    from app.modules.inventory.service.valuation import inventory_valuation
    from app.modules.inventory.service.warehouse import movements as list_movements
    from app.modules.tenants.models import Tenant
    from app.modules.tenants.models.branch import Branch

    if user.tenant_id is None:
        raise ValidationError("This account has no tenant")
    if not _can(user, "items:read"):
        raise ForbiddenError("Permission required: items:read")
    if start > end:
        raise ValidationError("The start date must not be after the end date")
    tenant = await db.get(Tenant, user.tenant_id)
    zone = ZoneInfo(tenant.timezone)

    warehouses = await branch_stock.viewing_warehouses(db, user, branch_id)
    stock = None if warehouses is None else await branch_stock.stock_in(db, tenant.id, warehouses)
    levels = await branch_levels(db, tenant.id, branch_id) if branch_id else None
    report = await inventory_valuation(db, tenant.id, stock, levels)
    s = report.summary
    in_stock = sum(1 for line in report.lines if line.status == "ok")
    new_products = int((await db.execute(select(func.count(Product.id)).where(
        Product.tenant_id == tenant.id, Product.created_at >= datetime.combine(start, time.min, zone),
        Product.created_at < datetime.combine(end + timedelta(days=1), time.min, zone)))).scalar_one())

    wh = await _ledger_scope(db, tenant.id, warehouses)
    branches = [branch_id] if branch_id else branch_stock.restricted_branches(user)
    whole_business = branch_id is None and branches is None
    branch_q = f"&branch={branch_id}" if branch_id else ""

    recent = None
    if wh:
        rows, _ = await list_movements(db, tenant.id, warehouse_id=None, product_id=None, movement_type=None, start=None, end=None, offset=0, limit=8, allowed=wh)
        names = dict((await db.execute(select(Warehouse.id, Branch.name).join(Branch, Branch.id == Warehouse.branch_id, isouter=True)
                                       .where(Warehouse.id.in_({r["warehouse_id"] for r in rows} or {None})))).all())
        recent = [{"id": str(r["id"]), "created_at": r["created_at"], "type": r["movement_type"], "product": r["product"], "product_id": str(r["product_id"]),
                   "quantity": r["quantity"], "reference": r.get("reference_number"), "branch": names.get(r["warehouse_id"]) or r["warehouse"]} for r in rows]

    return {
        "from_date": start, "to_date": end, "branch_id": str(branch_id) if branch_id else None, "currency": tenant.currency,
        "ledger": wh is not None,
        "kpis": {"value": at_cost(float(s.cost_value)), "retail": float(s.retail_value), "units": float(s.total_units), "products": s.product_count,
                 "lines": s.line_count, "low": s.low_stock_count, "out": s.out_of_stock_count, "new_products": new_products},
        "health": {"in": in_stock, "low": s.low_stock_count, "out": s.out_of_stock_count,
                   "negative": sum(1 for line in report.lines if line.stock < 0)},
        "top": [{"product_id": str(line.product_id), "name": line.name, "sku": line.sku, "units": float(line.stock), "value": at_cost(float(line.cost_value)), "status": line.status}
                for line in sorted(report.lines, key=lambda x: x.cost_value, reverse=True)[:10] if line.cost_value > 0],
        "trend": await _trend(db, tenant.id, wh, zone, start, end) if wh else None,
        "movements": await _movements(db, tenant.id, wh, zone, start, end, whole_business) if wh else None,
        "recent": recent,
        "alerts": await _alerts(db, user, tenant.id, report, branches, wh, branch_q),
    }

