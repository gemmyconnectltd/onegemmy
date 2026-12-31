"""Hospitality beyond the order: recipes and margins, wastage, reservations and the waiting list, a starter setup, and the
dashboard and reports.

Nothing here adds accounting. A recipe is the Manufacturing recipe (an approved BOM) of a product made when sold, so a paid bill
takes its ingredients as before. Wastage is an ordinary stock adjustment (its approval rule and journal included). Reports read
the hospitality orders and the payments that became sales."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.hospitality.models import (
    DiningTable,
    HospitalityOrder,
    HospitalityOrderItem,
    HospitalityPayment,
    HospitalityReservation,
    PrepStation,
)
from app.modules.hospitality.schemas import RecipeIn, ReservationIn, ReservationPatch, WasteIn
from app.modules.hospitality.service import (
    CHANNEL_LABELS,
    _audit,
    _check_branch,
    _get,
    _names,
    _now,
    _visible,
    d,
    money,
    open_order,
    resolve_branch,
)

WASTE_REASONS = ("spillage", "preparation_waste", "returned_food", "damaged", "expired")
QTY = Decimal("0.001")


# ── Recipes and margins ─────────────────────────────────────────────────────

async def _product(db: AsyncSession, tenant_id, product_id):
    from app.modules.inventory.models.product import Product
    product = await db.get(Product, product_id)
    if product is None or product.tenant_id != tenant_id:
        raise NotFoundError("Menu item not found")
    return product


async def _recipe_lines(db: AsyncSession, tenant_id, product_id) -> tuple[object | None, list[dict]]:
    from app.modules.inventory.models.product import Product
    from app.modules.manufacturing.service.bom_engine import approved_for, lines
    bom = await approved_for(db, tenant_id, product_id)
    if bom is None:
        return None, []
    out = []
    for line in await lines(db, bom):
        if line.product_id is None or line.is_optional:
            continue
        material = await db.get(Product, line.product_id)
        if material is None:
            continue
        qty = d(line.per_unit) + d(line.wastage_per_unit)
        unit = material.unit.name if getattr(material, "unit", None) else None
        out.append({"product_id": str(material.id), "name": material.name, "quantity": float(qty), "unit": unit,
                    "unit_cost": float(d(material.cost)), "cost": float(money(qty * d(material.cost)))})
    return bom, out


async def recipes(db: AsyncSession, tenant_id) -> dict:
    """Every menu item with its price, what one portion costs and the margin; for dishes made to order, their recipe."""
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.schemas.product import SALEABLE_ITEM_TYPES
    from app.modules.manufacturing.service.at_sale import at_sale_ids
    products = list((await db.execute(select(Product).where(
        Product.tenant_id == tenant_id, Product.is_active.is_(True),
        func.coalesce(Product.item_type, "finished_good").in_(sorted(SALEABLE_ITEM_TYPES))).order_by(Product.name).limit(1000))).scalars())
    made = await at_sale_ids(db, tenant_id, [p.id for p in products])
    rows = []
    for p in products:
        price = d(p.price)
        lines: list[dict] = []
        instructions = None
        if p.id in made:
            bom, lines = await _recipe_lines(db, tenant_id, p.id)
            instructions = bom.instructions if bom is not None else None
            cost = sum((d(line["cost"]) for line in lines), Decimal(0))
        else:
            cost = d(p.cost)
        margin = price - cost
        rows.append({"product_id": str(p.id), "name": p.name, "category_id": str(p.category_id) if p.category_id else None,
                     "price": float(price), "cost": float(money(cost)), "margin": float(money(margin)),
                     "margin_percent": float(round(margin / price * 100, 1)) if price > 0 else None,
                     "made_to_order": p.id in made, "recipe": lines, "instructions": instructions})
    return {"items": rows}


async def save_recipe(db: AsyncSession, tenant_id, user, product_id, data: RecipeIn) -> dict:
    """Writes the dish's recipe as a new approved Manufacturing recipe and makes the dish 'made when sold', so each portion paid
    takes these ingredients from the branch's stock. The previous recipe is archived, never changed (past sales keep their cost)."""
    from app.core.sod import is_owner
    from app.modules.manufacturing.repository.sku_profile import SkuProfileRepository
    from app.modules.manufacturing.schemas.bom import BomCreate, BomItemCreate
    from app.modules.manufacturing.schemas.sku_profile import SkuProfileCreate, SkuProfileUpdate
    from app.modules.manufacturing.service import bom as boms
    from app.modules.manufacturing.service import sku_profile as profiles
    product = await _product(db, tenant_id, product_id)
    seen: set = set()
    for i, line in enumerate(data.lines):
        if line.product_id == product.id:
            raise ValidationError("A dish can't be an ingredient of itself", field_errors={f"lines.{i}.product_id": ["Choose another ingredient"]})
        if line.product_id in seen:
            raise ValidationError("Each ingredient once, please", field_errors={f"lines.{i}.product_id": ["Already in the recipe"]})
        seen.add(line.product_id)
        await _product(db, tenant_id, line.product_id)
    name = product.name
    draft = await boms.create_bom(db, tenant_id, BomCreate(
        name=f"{name} recipe", product_id=product.id, instructions=(data.instructions or "").strip() or None,
        items=[BomItemCreate(component_product_id=line.product_id, quantity_required=line.quantity) for line in data.lines]), actor_id=user.id)
    await boms.approve_bom(db, tenant_id, draft.id, user.id, is_owner(user))
    repo = SkuProfileRepository(db)
    profile = await repo.get_by_product_for_tenant(tenant_id, product.id)
    if profile is None:
        await profiles.create_sku_profile(db, tenant_id, SkuProfileCreate(product_id=product.id, batch_tracking=False, make_mode="at_sale"))
    elif profile.make_mode != "at_sale" or not profile.is_active or profile.batch_tracking:
        await profiles.update_sku_profile(db, tenant_id, profile.id, SkuProfileUpdate(make_mode="at_sale", batch_tracking=False, is_active=True))
    await _audit(db, tenant_id, user, "hospitality.recipe_saved", "product", product.id, f"Recipe of {name} saved ({len(data.lines)} ingredients)",
                 {"lines": [{"product_id": str(line.product_id), "quantity": str(line.quantity)} for line in data.lines]})
    await db.commit()
    return next(r for r in (await recipes(db, tenant_id))["items"] if r["product_id"] == str(product.id))


# ── Wastage ─────────────────────────────────────────────────────────────────

async def record_waste(db: AsyncSession, tenant_id, user, active, data: WasteIn) -> dict:
    """Takes wasted stock out through an ordinary stock adjustment. A dish made to order wastes its recipe's ingredients."""
    from app.modules.inventory.service import adjustment
    from app.modules.manufacturing.service.at_sale import at_sale_ids, recipe
    if data.reason not in WASTE_REASONS:
        raise ValidationError("Choose why it was wasted", field_errors={"reason": ["Choose why it was wasted"]})
    product = await _product(db, tenant_id, data.product_id)
    branch_id = await resolve_branch(db, tenant_id, user, active)
    note = (data.note or "").strip() or None
    if product.id in await at_sale_ids(db, tenant_id, [product.id]):
        needs = await recipe(db, tenant_id, product.id, product.name)
        portions = d(data.quantity)
        parts = [(n.product, (n.per_unit * portions).quantize(QTY)) for n in needs]
        for material, qty in parts:  # check all first (and lock them): nothing is taken unless every ingredient is there
            await adjustment._target(db, tenant_id, user, branch_id, material, None, None, -qty)
        made = []
        for material, qty in parts:
            if qty <= 0:
                continue
            made.append(await adjustment.create(db, user, branch_id, {
                "product_id": material.id, "direction": "decrease", "quantity": qty, "reason": data.reason,
                "note": f"{product.name} × {portions.normalize():f}" + (f": {note}" if note else "")}))
        return {"product": product.name, "adjustments": made}
    made = await adjustment.create(db, user, branch_id, {"product_id": product.id, "variant_id": data.variant_id, "packaging_id": data.packaging_id, "direction": "decrease",
                                                         "quantity": d(data.quantity), "reason": data.reason, "note": note})
    return {"product": product.name, "adjustments": [made]}


async def wastage(db: AsyncSession, tenant_id, branch_ids, date_from: datetime | None, date_to: datetime | None, limit: int = 200) -> dict:
    from app.modules.inventory.models.packaging import StockAdjustment
    from app.modules.inventory.service.adjustment import REASON_LABEL
    stmt = select(StockAdjustment).where(StockAdjustment.tenant_id == tenant_id, StockAdjustment.reason.in_(WASTE_REASONS),
                                         StockAdjustment.direction == "decrease")
    if branch_ids is not None:
        stmt = stmt.where(StockAdjustment.branch_id.in_(branch_ids))
    if date_from:
        stmt = stmt.where(StockAdjustment.created_at >= date_from)
    if date_to:
        stmt = stmt.where(StockAdjustment.created_at < date_to)
    rows = list((await db.execute(stmt.order_by(StockAdjustment.created_at.desc()).limit(limit))).scalars())
    items = [{"id": str(a.id), "number": a.number, "product": a.product_name, "quantity": float(a.quantity), "unit": a.unit_name,
              "package_quantity": float(a.package_quantity) if a.package_quantity is not None else None, "reason": a.reason,
              "reason_label": REASON_LABEL.get(a.reason, a.reason), "note": a.note, "status": a.status,
              "value": abs(float(a.value)) if a.value is not None else None, "by": a.requested_by_name, "created_at": a.created_at} for a in rows]
    return {"items": items, "total_value": float(money(sum((d(i["value"]) for i in items if i["status"] == "posted"), Decimal(0))))}


# ── Reservations and the waiting list ───────────────────────────────────────

def _res_out(r: HospitalityReservation, tables: dict) -> dict:
    table = tables.get(r.table_id)
    return {"id": str(r.id), "branch_id": str(r.branch_id), "table_id": str(r.table_id) if r.table_id else None,
            "table": table.name if table else None, "name": r.name, "phone": r.phone, "guests": r.guests, "starts_at": r.starts_at,
            "duration_minutes": r.duration_minutes, "status": r.status, "notes": r.notes, "order_id": str(r.order_id) if r.order_id else None,
            "created_at": r.created_at}


async def _tables(db, tenant_id) -> dict:
    return {t.id: t for t in (await db.execute(select(DiningTable).where(DiningTable.tenant_id == tenant_id))).scalars()}


async def _clash(db, tenant_id, table_id, starts_at: datetime, minutes: int, skip: uuid.UUID | None) -> HospitalityReservation | None:
    """Another booking on the same table whose time overlaps this one."""
    ends = starts_at + timedelta(minutes=minutes)
    rows = (await db.execute(select(HospitalityReservation).where(
        HospitalityReservation.tenant_id == tenant_id, HospitalityReservation.table_id == table_id,
        HospitalityReservation.status == "booked", HospitalityReservation.starts_at.is_not(None),
        HospitalityReservation.starts_at < ends,
        HospitalityReservation.starts_at > starts_at - timedelta(hours=12)))).scalars()
    for r in rows:
        if r.id != skip and r.starts_at + timedelta(minutes=r.duration_minutes) > starts_at:
            return r
    return None


async def _check_table(db, tenant_id, branch_ids, table_id, guests: int):
    table = await _get(db, DiningTable, tenant_id, table_id, "Table")
    _check_branch(branch_ids, table.branch_id, "Table")
    if not table.is_active:
        raise ValidationError("This table is no longer used", field_errors={"table_id": ["This table is no longer used"]})
    return table


async def reservations(db: AsyncSession, tenant_id, branch_ids, day_start: datetime | None, day_end: datetime | None) -> dict:
    stmt = select(HospitalityReservation).where(HospitalityReservation.tenant_id == tenant_id, _visible(branch_ids, HospitalityReservation))
    if day_start and day_end:
        stmt = stmt.where(or_(HospitalityReservation.starts_at.is_(None) & (HospitalityReservation.status == "waiting"),
                              (HospitalityReservation.starts_at >= day_start) & (HospitalityReservation.starts_at < day_end)))
    rows = list((await db.execute(stmt.order_by(HospitalityReservation.starts_at.nulls_last(), HospitalityReservation.created_at).limit(500))).scalars())
    tables = await _tables(db, tenant_id)
    return {"items": [_res_out(r, tables) for r in rows]}


async def save_reservation(db: AsyncSession, tenant_id, user, active, branch_ids, data: ReservationIn | ReservationPatch,
                           reservation_id: uuid.UUID | None = None) -> dict:
    if reservation_id is None:
        r = HospitalityReservation(tenant_id=tenant_id, created_by=user.id, status="booked" if data.starts_at else "waiting")
        r.branch_id = await resolve_branch(db, tenant_id, user, active)
    else:
        r = await _get(db, HospitalityReservation, tenant_id, reservation_id, "Reservation", lock=True)
        _check_branch(branch_ids, r.branch_id, "Reservation")
        if r.status not in ("booked", "waiting"):
            raise ConflictError("This reservation is already finished.")
    values = data.model_dump(exclude_unset=True) if reservation_id else data.model_dump()
    for key in ("name", "phone", "guests", "starts_at", "duration_minutes", "notes", "table_id"):
        if key in values:
            value = values[key]
            if isinstance(value, str):
                value = value.strip() if key == "name" else (value.strip() or None)
            setattr(r, key, value)
    if not (r.name or "").strip():
        raise ValidationError("Whose reservation is it?", field_errors={"name": ["Whose reservation is it?"]})
    if reservation_id is not None and "starts_at" in values:
        r.status = "booked" if r.starts_at else "waiting"
    if r.table_id:
        table = await _check_table(db, tenant_id, branch_ids, r.table_id, r.guests)
        r.branch_id = table.branch_id
        if r.starts_at:
            other = await _clash(db, tenant_id, r.table_id, r.starts_at, r.duration_minutes, r.id)
            if other is not None:
                raise ConflictError(f"Table {table.name} is already booked for {other.name} at that time.",
                                    field_errors={"table_id": [f"Booked for {other.name} at that time"]})
    db.add(r)
    await db.flush()
    await _audit(db, tenant_id, user, "hospitality.reservation_saved", "hospitality_reservation", r.id,
                 f"Reservation for {r.name} ({r.guests}) " + (r.starts_at.isoformat() if r.starts_at else "on the waiting list"))
    await db.commit()
    return _res_out(r, await _tables(db, tenant_id))


async def set_reservation_status(db: AsyncSession, tenant_id, user, branch_ids, reservation_id, status: str) -> dict:
    if status not in ("cancelled", "no_show"):
        raise ValidationError("Choose cancelled or no-show")
    r = await _get(db, HospitalityReservation, tenant_id, reservation_id, "Reservation", lock=True)
    _check_branch(branch_ids, r.branch_id, "Reservation")
    if r.status not in ("booked", "waiting"):
        raise ConflictError("This reservation is already finished.")
    r.status = status
    await _audit(db, tenant_id, user, f"hospitality.reservation_{status}", "hospitality_reservation", r.id, f"Reservation for {r.name}: {status}")
    await db.commit()
    return _res_out(r, await _tables(db, tenant_id))


async def seat_reservation(db: AsyncSession, tenant_id, user, active, branch_ids, reservation_id, table_id: uuid.UUID | None) -> dict:
    """Seats the party: opens an order on the table (their booked one unless another is chosen) and links it."""
    from app.modules.hospitality.schemas import OpenIn
    r = await _get(db, HospitalityReservation, tenant_id, reservation_id, "Reservation", lock=True)
    _check_branch(branch_ids, r.branch_id, "Reservation")
    if r.status not in ("booked", "waiting"):
        raise ConflictError("This reservation is already finished.")
    table_id = table_id or r.table_id
    if table_id is None:
        raise ValidationError("Choose a table to seat them at", field_errors={"table_id": ["Choose a table"]})
    order = await open_order(db, tenant_id, user, active, branch_ids, OpenIn(channel="dine_in", table_id=table_id, guests=r.guests,
                                                                             name=r.name, notes=r.notes))
    r = await _get(db, HospitalityReservation, tenant_id, reservation_id, "Reservation")
    r.status, r.order_id, r.table_id = "seated", uuid.UUID(order["id"]), table_id
    await _audit(db, tenant_id, user, "hospitality.reservation_seated", "hospitality_reservation", r.id, f"{r.name} seated, order #{order['number']}")
    await db.commit()
    return order


async def upcoming(db: AsyncSession, tenant_id, branch_ids, hours: int = 3) -> dict[str, dict]:
    """The next booking per table within the coming hours (for the floor)."""
    now = _now()
    rows = (await db.execute(select(HospitalityReservation).where(
        HospitalityReservation.tenant_id == tenant_id, HospitalityReservation.status == "booked",
        HospitalityReservation.table_id.is_not(None), HospitalityReservation.starts_at >= now - timedelta(minutes=30),
        HospitalityReservation.starts_at <= now + timedelta(hours=hours), _visible(branch_ids, HospitalityReservation))
        .order_by(HospitalityReservation.starts_at))).scalars()
    out: dict[str, dict] = {}
    for r in rows:
        out.setdefault(str(r.table_id), {"id": str(r.id), "name": r.name, "guests": r.guests, "starts_at": r.starts_at})
    return out


# ── Starter setup ───────────────────────────────────────────────────────────

DRINK_WORDS = ("drink", "beer", "wine", "spirit", "liquor", "soda", "juice", "beverage", "cocktail", "coffee", "tea", "water", "bar")
STARTERS = {
    "hospitality-bar": (("Bar", "bar"),),
    "hospitality-cafe": (("Kitchen", "kitchen"), ("Coffee bar", "bar")),
}


async def starter(db: AsyncSession, tenant_id, user) -> dict:
    """A first Kitchen and Bar for a business with no stations, chosen by its kind, with drink categories sent to the bar and the rest
    to the kitchen. Never touches a business that already has stations."""
    from app.modules.inventory.models.category import Category
    from app.modules.tenants.models.tenant import Tenant
    if (await db.execute(select(func.count()).select_from(PrepStation).where(PrepStation.tenant_id == tenant_id))).scalar_one():
        raise ConflictError("You already have stations. Change them in Setup.")
    tenant = await db.get(Tenant, tenant_id)
    plan = STARTERS.get(getattr(tenant, "business_kind", None) or "", (("Kitchen", "kitchen"), ("Bar", "bar")))
    categories = list((await db.execute(select(Category).where(Category.tenant_id == tenant_id))).scalars())
    drinks = [str(c.id) for c in categories if any(w in (c.name or "").lower() for w in DRINK_WORDS)]
    food = [str(c.id) for c in categories if str(c.id) not in drinks]
    made = []
    for i, (name, kind) in enumerate(plan):
        ids = drinks if kind == "bar" else food
        if len(plan) == 1:
            ids = drinks or food
        station = PrepStation(tenant_id=tenant_id, name=name, kind=kind, category_ids=ids, late_after_minutes=10 if kind == "bar" else 15, sort_order=i)
        db.add(station)
        made.append(name)
    await db.flush()
    await _audit(db, tenant_id, user, "hospitality.starter_setup", "hospitality_station", tenant_id, f"Starter stations added: {', '.join(made)}")
    await db.commit()
    return {"stations": made}


# ── Dashboard and reports ───────────────────────────────────────────────────

async def report(db: AsyncSession, tenant_id, user, branch_ids, date_from: datetime, date_to: datetime) -> dict:
    """Sales, covers, channels, waiters, best sellers, preparation times, cancellations, wastage and table use for a period."""
    if date_to <= date_from:
        raise ValidationError("The end must be after the start")
    if date_to - date_from > timedelta(days=370):
        raise ValidationError("Choose a period of at most a year")
    pays = (await db.execute(select(HospitalityPayment, HospitalityOrder).join(HospitalityOrder, HospitalityOrder.id == HospitalityPayment.order_id)
                             .where(HospitalityPayment.tenant_id == tenant_id, HospitalityPayment.created_at >= date_from,
                                    HospitalityPayment.created_at < date_to, _visible(branch_ids, HospitalityOrder)))).all()
    revenue = sum((d(p.total) for p, _ in pays), Decimal(0))
    by_channel: dict = defaultdict(lambda: Decimal(0))
    by_waiter: dict = defaultdict(lambda: Decimal(0))
    by_hour: dict = defaultdict(lambda: Decimal(0))
    item_qty: dict = defaultdict(lambda: Decimal(0))
    for p, o in pays:
        by_channel[o.channel] += d(p.total)
        by_waiter[o.waiter_id] += d(p.total)
        by_hour[p.created_at.isoformat()[:13]] += d(p.total)  # UTC hour; the browser shows it in local time
        for line in p.lines or []:
            item_qty[line["item_id"]] += d(line["quantity"])
    items = {}
    if item_qty:
        ids = [uuid.UUID(i) for i in item_qty]
        items = {str(i.id): i for i in (await db.execute(select(HospitalityOrderItem).where(HospitalityOrderItem.id.in_(ids)))).scalars()}
    best: dict = defaultdict(lambda: {"quantity": Decimal(0), "revenue": Decimal(0)})
    for item_id, qty in item_qty.items():
        i = items.get(item_id)
        if i is None:
            continue
        key = i.name + (f" ({i.size_name})" if i.size_name else "")
        best[key]["quantity"] += qty
        unit = d(i.unit_price) + sum((d(m.get("price")) for m in i.modifiers or []), Decimal(0))
        best[key]["revenue"] += unit * qty
    names = await _names(db, [w for w in by_waiter if w])

    closed = list((await db.execute(select(HospitalityOrder).where(
        HospitalityOrder.tenant_id == tenant_id, HospitalityOrder.status == "closed", HospitalityOrder.closed_at >= date_from,
        HospitalityOrder.closed_at < date_to, _visible(branch_ids, HospitalityOrder)))).scalars())
    dine = [o for o in closed if o.table_id]
    covers = sum((o.guests or 0) for o in dine)
    dine_revenue = sum((v for (p, o) in pays for v in [d(p.total)] if o.table_id), Decimal(0))
    seat_minutes = [(o.closed_at - o.opened_at).total_seconds() / 60 for o in dine if o.closed_at]
    tables = (await db.execute(select(func.count()).select_from(DiningTable).where(
        DiningTable.tenant_id == tenant_id, DiningTable.is_active.is_(True), _visible(branch_ids, DiningTable)))).scalar_one()
    days = max(1, round((date_to - date_from).total_seconds() / 86400))

    stations = {s.id: s for s in (await db.execute(select(PrepStation).where(PrepStation.tenant_id == tenant_id))).scalars()}
    prepared = (await db.execute(select(HospitalityOrderItem).join(HospitalityOrder, HospitalityOrder.id == HospitalityOrderItem.order_id).where(
        HospitalityOrderItem.tenant_id == tenant_id, HospitalityOrderItem.sent_at >= date_from, HospitalityOrderItem.sent_at < date_to,
        _visible(branch_ids, HospitalityOrder)))).scalars().all()
    prep: dict = defaultdict(list)
    cancelled = {"count": 0, "value": Decimal(0), "reasons": defaultdict(int)}
    for i in prepared:
        if i.status == "cancelled":
            cancelled["count"] += 1
            cancelled["value"] += d(i.unit_price) * d(i.quantity)
            cancelled["reasons"][(i.cancel_reason or "No reason").strip()[:60]] += 1
            continue
        if i.ready_at and i.sent_at and i.station_id in stations:
            prep[i.station_id].append((i.ready_at - i.sent_at).total_seconds() / 60)
    waste = await wastage(db, tenant_id, branch_ids, date_from, date_to, limit=1000)

    def ranked(values: dict, label) -> list[dict]:
        return [{"name": label(k), "total": float(money(v))} for k, v in sorted(values.items(), key=lambda kv: -kv[1])]

    return {
        "period": {"from": date_from, "to": date_to},
        "sales": float(money(revenue)), "bills": len(pays), "orders": len(closed),
        "average_bill": float(money(revenue / len(pays))) if pays else 0.0,
        "covers": covers, "per_cover": float(money(dine_revenue / covers)) if covers else None,
        "average_seated_minutes": round(sum(seat_minutes) / len(seat_minutes)) if seat_minutes else None,
        "turns_per_table_per_day": round(len(dine) / tables / days, 2) if tables else None,
        "by_channel": ranked(by_channel, lambda k: CHANNEL_LABELS.get(k, k)),
        "by_waiter": ranked(by_waiter, lambda k: names.get(k) or "Unknown"),
        "by_hour": [{"hour": k, "total": float(money(v))} for k, v in sorted(by_hour.items())],
        "best_sellers": [{"name": k, "quantity": float(v["quantity"]), "revenue": float(money(v["revenue"]))}
                         for k, v in sorted(best.items(), key=lambda kv: -kv[1]["revenue"])[:20]],
        "prep_times": [{"station": stations[s].name, "kind": stations[s].kind, "items": len(v), "average_minutes": round(sum(v) / len(v), 1),
                        "late": sum(1 for m in v if m >= stations[s].late_after_minutes)} for s, v in prep.items()],
        "cancelled": {"count": cancelled["count"], "value": float(money(cancelled["value"])),
                      "reasons": [{"reason": k, "count": v} for k, v in sorted(cancelled["reasons"].items(), key=lambda kv: -kv[1])[:10]]},
        "wastage": {"value": waste["total_value"], "count": len(waste["items"])},
    }


async def dashboard(db: AsyncSession, tenant_id, user, branch_ids, day_start: datetime, day_end: datetime) -> dict:
    """Today at a glance: the report for today, open orders, bookings still to come, ingredients running low and open tills."""
    from app.modules.hospitality.service import summary
    from app.modules.inventory.models.product import Product
    from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem
    today = await report(db, tenant_id, user, branch_ids, day_start, day_end)
    live = await summary(db, tenant_id, branch_ids)
    bookings = [r for r in (await reservations(db, tenant_id, branch_ids, day_start, day_end))["items"]
                if r["status"] in ("booked", "waiting")]
    materials = select(BillOfMaterialItem.component_product_id).join(BillOfMaterial, BillOfMaterial.id == BillOfMaterialItem.bom_id).where(
        BillOfMaterial.tenant_id == tenant_id, BillOfMaterial.status == "Approved")
    low = (await db.execute(select(Product).where(Product.tenant_id == tenant_id, Product.is_active.is_(True), Product.min_stock > 0,
                                                  Product.stock <= Product.min_stock, Product.id.in_(materials))
                            .order_by(Product.stock - Product.min_stock).limit(10))).scalars().all()
    tills = None
    try:
        from app.modules.accounting.service.cash_tills import sessions
        tills = [{"id": s["id"], "cashier": s.get("cashier_name") or s.get("cashier"), "opened_at": s.get("opened_at"), "expected": s.get("expected")}
                 for s in (await sessions(db, user, {"status": "open"}, 0, 20))["items"]]
    except Exception:  # noqa: BLE001 - tills are shown only to people who may see them
        await db.rollback()
        tills = None
    return {"today": today, "live": live, "bookings": bookings[:8],
            "low_stock": [{"id": str(p.id), "name": p.name, "stock": float(p.stock or 0), "min_stock": float(p.min_stock or 0)} for p in low],
            "tills": tills}
