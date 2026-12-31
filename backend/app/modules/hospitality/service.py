"""Hospitality: floor, stations, menu settings, modifiers, open orders, the kitchen and bar display, and paying the bill.

Event rules (docs/HOSPITALITY.md):
- A table is occupied while it has an open order (a unique index allows one); it is free otherwise unless staff marked it
  cleaning or unavailable. Nothing else stores "occupied".
- Sending items routes each to its station (its own setting, else its category's station). Sending moves no stock and no money.
- Paying (all of the bill, or some items for a split) creates an ordinary Completed sale through the sales service, with the
  prices the items were ordered at. That sale moves stock (recipes of dishes made when sold included), cost, payments and
  accounting, exactly as a till sale. The quantities paid are written in the same transaction as the sale, and a retry with the
  same request key returns the first payment, so a bill is never paid twice.
- The order closes when every item still on it is paid. Cancelling an item before it is paid moves nothing; an item cancelled
  after the kitchen received it needs hospitality:approve and its reason is kept.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.hospitality.models import (
    DiningArea,
    DiningTable,
    HospitalityOrder,
    HospitalityOrderItem,
    HospitalityPayment,
    MenuItemSetting,
    ModifierGroup,
    ModifierOption,
    PrepStation,
)
from app.modules.hospitality.schemas import (
    AddItemsIn,
    AreaIn,
    ItemPatch,
    ModifierGroupIn,
    OpenIn,
    OrderPatch,
    PayIn,
    StationIn,
    TableIn,
    TablesBulkIn,
)

CENT = Decimal("0.01")
QTY = Decimal("0.001")
CHANNEL_LABELS = {"dine_in": "Dine-in", "takeaway": "Takeaway", "counter": "Counter", "bar_tab": "Bar tab", "delivery": "Delivery"}
# Item steps the kitchen and bar move through, and the one step back allowed to undo a tap.
NEXT = {"sent": {"preparing", "ready"}, "preparing": {"ready", "sent"}, "ready": {"served", "preparing"}, "served": {"ready"}}


def d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def money(value) -> Decimal:
    return d(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _now() -> datetime:
    return datetime.now(UTC)


async def _audit(db, tenant_id, user, action, entity_type, entity_id, summary, changes=None) -> None:
    await record_audit(db, tenant_id=tenant_id, actor_user_id=getattr(user, "id", None),
                       actor_name=getattr(user, "full_name", None) or getattr(user, "email", None) or "system",
                       action=action, entity_type=entity_type, entity_id=str(entity_id), summary=summary, changes=changes or {})


async def _get(db: AsyncSession, model, tenant_id: uuid.UUID, id: uuid.UUID, what: str, *, lock: bool = False):
    stmt = select(model).where(model.id == id, model.tenant_id == tenant_id)
    if lock:
        stmt = stmt.with_for_update()
    obj = (await db.execute(stmt)).scalar_one_or_none()
    if obj is None:
        raise NotFoundError(f"{what} not found")
    return obj


async def resolve_branch(db: AsyncSession, tenant_id: uuid.UUID, user, active: uuid.UUID | None, wanted: uuid.UUID | None = None) -> uuid.UUID:
    """The branch to act in: the workspace branch, else the one asked for (if this person may use it), else their own, else the main one."""
    from app.core.branches import branch_allowed
    from app.modules.tenants.repository import BranchRepository
    repo = BranchRepository(db)
    if active is not None:
        return active
    if wanted is not None:
        branch = await repo.get_by_id_for_tenant(tenant_id, wanted)
        if branch is None:
            raise ValidationError("Choose a branch of this business", field_errors={"branch_id": ["Choose a branch of this business"]})
        if not branch_allowed(user, branch.id):
            raise ForbiddenError("You can't work in that branch.")
        return branch.id
    if getattr(user, "branch_id", None):
        return user.branch_id
    main = await repo.get_main_for_tenant(tenant_id)
    if main is None:
        raise ValidationError("Add a branch first.")
    return main.id


def _visible(branch_ids: list[uuid.UUID] | None, model):
    return True if branch_ids is None else model.branch_id.in_(branch_ids)


def _check_branch(branch_ids: list[uuid.UUID] | None, branch_id: uuid.UUID, what: str = "This order") -> None:
    if branch_ids is not None and branch_id not in branch_ids:
        raise NotFoundError(f"{what} not found")


# ── Floor: dining areas and tables ──────────────────────────────────────────

def _area_out(a: DiningArea) -> dict:
    return {"id": str(a.id), "name": a.name, "branch_id": str(a.branch_id), "sort_order": a.sort_order, "is_active": a.is_active}


def _table_out(t: DiningTable) -> dict:
    return {"id": str(t.id), "name": t.name, "branch_id": str(t.branch_id), "area_id": str(t.area_id) if t.area_id else None,
            "seats": t.seats, "shape": t.shape, "sort_order": t.sort_order, "hold": t.hold, "is_active": t.is_active}


async def save_area(db: AsyncSession, tenant_id, user, active, data: AreaIn, area_id: uuid.UUID | None = None) -> dict:
    if area_id:
        area = await _get(db, DiningArea, tenant_id, area_id, "Dining area")
        area.name, area.sort_order, area.is_active = data.name.strip(), data.sort_order, data.is_active
    else:
        area = DiningArea(tenant_id=tenant_id, branch_id=await resolve_branch(db, tenant_id, user, active, data.branch_id),
                          name=data.name.strip(), sort_order=data.sort_order, is_active=data.is_active)
        db.add(area)
    await _flush_unique(db, "name", "There is already a dining area with this name in this branch.")
    await _audit(db, tenant_id, user, "hospitality.area_saved", "hospitality_area", area.id, f"Dining area {area.name} saved")
    await db.commit()
    return _area_out(area)


async def _flush_unique(db: AsyncSession, field: str, message: str) -> None:
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError(message, field_errors={field: [message]}) from exc


async def _area_for(db, tenant_id, area_id, branch_id) -> uuid.UUID:
    if area_id is None:
        return branch_id
    area = await _get(db, DiningArea, tenant_id, area_id, "Dining area")
    if branch_id is not None and area.branch_id != branch_id:
        raise ValidationError("That dining area is in another branch", field_errors={"area_id": ["Choose an area of this branch"]})
    return area.branch_id


async def save_table(db: AsyncSession, tenant_id, user, active, data: TableIn, table_id: uuid.UUID | None = None) -> dict:
    fields = {"name": data.name.strip(), "seats": data.seats, "shape": data.shape, "sort_order": data.sort_order, "is_active": data.is_active}
    if table_id:
        table = await _get(db, DiningTable, tenant_id, table_id, "Table")
        await _area_for(db, tenant_id, data.area_id, table.branch_id)
        if not data.is_active and await _open_on_table(db, table.id):
            raise ConflictError("This table has an open order. Close or move it first.")
        for k, v in fields.items():
            setattr(table, k, v)
        table.area_id = data.area_id
    else:
        branch_id = await resolve_branch(db, tenant_id, user, active, data.branch_id)
        branch_id = await _area_for(db, tenant_id, data.area_id, branch_id)
        table = DiningTable(tenant_id=tenant_id, branch_id=branch_id, area_id=data.area_id, **fields)
        db.add(table)
    await _flush_unique(db, "name", "There is already a table with this name in this branch.")
    await _audit(db, tenant_id, user, "hospitality.table_saved", "hospitality_table", table.id, f"Table {table.name} saved")
    await db.commit()
    return _table_out(table)


async def add_tables(db: AsyncSession, tenant_id, user, active, data: TablesBulkIn) -> dict:
    if data.end < data.start or data.end - data.start >= 100:
        raise ValidationError("Add between 1 and 100 tables at a time", field_errors={"end": ["Choose a number from the first one, at most 99 more"]})
    branch_id = await resolve_branch(db, tenant_id, user, active, data.branch_id)
    branch_id = await _area_for(db, tenant_id, data.area_id, branch_id)
    taken = set((await db.execute(select(DiningTable.name).where(DiningTable.tenant_id == tenant_id, DiningTable.branch_id == branch_id))).scalars())
    added = 0
    for n in range(data.start, data.end + 1):
        name = f"{data.prefix.strip()}{n}"
        if name in taken:
            continue
        db.add(DiningTable(tenant_id=tenant_id, branch_id=branch_id, area_id=data.area_id, name=name, seats=data.seats, sort_order=n))
        added += 1
    await _audit(db, tenant_id, user, "hospitality.tables_added", "hospitality_table", branch_id, f"{added} tables added")
    await db.commit()
    return {"added": added, "skipped": data.end - data.start + 1 - added}


async def set_hold(db: AsyncSession, tenant_id, user, branch_ids, table_id: uuid.UUID, hold: str | None) -> dict:
    table = await _get(db, DiningTable, tenant_id, table_id, "Table", lock=True)
    _check_branch(branch_ids, table.branch_id, "Table")
    if hold and await _open_on_table(db, table.id):
        raise ConflictError("This table has an open order. Pay or move it first.")
    table.hold = hold
    await _audit(db, tenant_id, user, "hospitality.table_hold", "hospitality_table", table.id,
                 f"Table {table.name}: {hold or 'available'}")
    await db.commit()
    return _table_out(table)


async def _open_on_table(db: AsyncSession, table_id: uuid.UUID) -> HospitalityOrder | None:
    return (await db.execute(select(HospitalityOrder).where(HospitalityOrder.table_id == table_id, HospitalityOrder.status == "open"))).scalar_one_or_none()


# ── Stations, menu settings and modifiers ───────────────────────────────────

def _station_out(s: PrepStation) -> dict:
    return {"id": str(s.id), "name": s.name, "kind": s.kind, "category_ids": list(s.category_ids or []),
            "late_after_minutes": s.late_after_minutes, "sort_order": s.sort_order, "is_active": s.is_active}


async def save_station(db: AsyncSession, tenant_id, user, data: StationIn, station_id: uuid.UUID | None = None) -> dict:
    values = {"name": data.name.strip(), "kind": data.kind, "category_ids": [str(c) for c in data.category_ids],
              "late_after_minutes": data.late_after_minutes, "sort_order": data.sort_order, "is_active": data.is_active}
    if station_id:
        station = await _get(db, PrepStation, tenant_id, station_id, "Station")
        for k, v in values.items():
            setattr(station, k, v)
    else:
        station = PrepStation(tenant_id=tenant_id, **values)
        db.add(station)
    await _flush_unique(db, "name", "There is already a station with this name.")
    await _audit(db, tenant_id, user, "hospitality.station_saved", "hospitality_station", station.id, f"Station {station.name} saved")
    await db.commit()
    return _station_out(station)


def _group_out(g: ModifierGroup) -> dict:
    return {"id": str(g.id), "name": g.name, "min_choices": g.min_choices, "max_choices": g.max_choices,
            "product_ids": list(g.product_ids or []), "category_ids": list(g.category_ids or []), "is_active": g.is_active,
            "options": [{"id": str(o.id), "name": o.name, "price": float(o.price), "product_id": str(o.product_id) if o.product_id else None,
                         "is_active": o.is_active} for o in g.options]}


async def save_modifier_group(db: AsyncSession, tenant_id, user, data: ModifierGroupIn, group_id: uuid.UUID | None = None) -> dict:
    if data.min_choices > data.max_choices:
        raise ValidationError("The least number of choices can't be more than the most", field_errors={"min_choices": ["At most the most choices"]})
    names = [o.name.strip().lower() for o in data.options]
    if len(set(names)) != len(names):
        raise ValidationError("Give each choice a different name", field_errors={"options": ["Two choices have the same name"]})
    from app.modules.inventory.models.product import Product
    linked = {o.product_id for o in data.options if o.product_id} | set(data.product_ids)
    if linked:
        found = set((await db.execute(select(Product.id).where(Product.tenant_id == tenant_id, Product.id.in_(linked)))).scalars())
        if found != linked:
            raise ValidationError("A product chosen is not in this business")
    if group_id:
        group = await _get(db, ModifierGroup, tenant_id, group_id, "Choice group")
        # Options already ordered keep their name and price on those orders (a snapshot), so replacing them is safe.
        group.options.clear()
        await db.flush()
    else:
        group = ModifierGroup(tenant_id=tenant_id, name=data.name.strip())
        db.add(group)
    group.name, group.min_choices, group.max_choices, group.is_active = data.name.strip(), data.min_choices, data.max_choices, data.is_active
    group.product_ids = [str(p) for p in data.product_ids]
    group.category_ids = [str(c) for c in data.category_ids]
    for n, o in enumerate(data.options):
        group.options.append(ModifierOption(name=o.name.strip(), price=money(o.price), product_id=o.product_id, sort_order=n, is_active=o.is_active))
    await _flush_unique(db, "name", "There is already a choice group with this name.")
    await _audit(db, tenant_id, user, "hospitality.modifiers_saved", "hospitality_modifier_group", group.id, f"Choices {group.name} saved")
    await db.commit()
    await db.refresh(group)
    return _group_out(group)


async def delete_modifier_group(db: AsyncSession, tenant_id, user, group_id: uuid.UUID) -> None:
    group = await _get(db, ModifierGroup, tenant_id, group_id, "Choice group")
    await db.delete(group)
    await _audit(db, tenant_id, user, "hospitality.modifiers_deleted", "hospitality_modifier_group", group_id, f"Choices {group.name} removed")
    await db.commit()


async def set_menu_item(db: AsyncSession, tenant_id, user, product_id: uuid.UUID, station_id: uuid.UUID | None, available: bool) -> dict:
    from app.modules.inventory.models.product import Product
    await _get(db, Product, tenant_id, product_id, "Product")
    if station_id:
        await _get(db, PrepStation, tenant_id, station_id, "Station")
    row = (await db.execute(select(MenuItemSetting).where(MenuItemSetting.tenant_id == tenant_id, MenuItemSetting.product_id == product_id))).scalar_one_or_none()
    if row is None:
        row = MenuItemSetting(tenant_id=tenant_id, product_id=product_id)
        db.add(row)
    row.station_id, row.available = station_id, available
    await _audit(db, tenant_id, user, "hospitality.menu_item", "product", product_id,
                 "Menu item " + ("available" if available else "sold out"), {"station_id": str(station_id) if station_id else None})
    await db.commit()
    return {"product_id": str(product_id), "station_id": str(station_id) if station_id else None, "available": available}


async def setup(db: AsyncSession, tenant_id, branch_ids) -> dict:
    areas = (await db.execute(select(DiningArea).where(DiningArea.tenant_id == tenant_id, _visible(branch_ids, DiningArea))
                              .order_by(DiningArea.sort_order, DiningArea.name))).scalars().all()
    tables = (await db.execute(select(DiningTable).where(DiningTable.tenant_id == tenant_id, _visible(branch_ids, DiningTable))
                               .order_by(DiningTable.sort_order, DiningTable.name))).scalars().all()
    stations = (await db.execute(select(PrepStation).where(PrepStation.tenant_id == tenant_id).order_by(PrepStation.sort_order, PrepStation.name))).scalars().all()
    groups = (await db.execute(select(ModifierGroup).where(ModifierGroup.tenant_id == tenant_id).order_by(ModifierGroup.name))).scalars().all()
    return {"areas": [_area_out(a) for a in areas], "tables": [_table_out(t) for t in tables],
            "stations": [_station_out(s) for s in stations], "modifier_groups": [_group_out(g) for g in groups]}


# ── The menu, as the order screen shows it ───────────────────────────────────

async def _settings(db, tenant_id) -> tuple[dict, list[PrepStation], list[ModifierGroup]]:
    settings = {r.product_id: r for r in (await db.execute(select(MenuItemSetting).where(MenuItemSetting.tenant_id == tenant_id))).scalars()}
    stations = list((await db.execute(select(PrepStation).where(PrepStation.tenant_id == tenant_id, PrepStation.is_active.is_(True))
                                      .order_by(PrepStation.sort_order, PrepStation.name))).scalars())
    groups = list((await db.execute(select(ModifierGroup).where(ModifierGroup.tenant_id == tenant_id, ModifierGroup.is_active.is_(True))
                                    .order_by(ModifierGroup.name))).scalars())
    return settings, stations, groups


def station_for(product, setting: MenuItemSetting | None, stations: list[PrepStation]) -> PrepStation | None:
    """The item's own station, else the first station that prepares its category. None: nothing to prepare (a bottled soda)."""
    if setting is not None and setting.station_id:
        own = next((s for s in stations if s.id == setting.station_id), None)
        if own is not None:
            return own
    category = str(product.category_id) if product.category_id else None
    return next((s for s in stations if category and category in (s.category_ids or [])), None)


def groups_for(product, groups: list[ModifierGroup]) -> list[ModifierGroup]:
    pid, cid = str(product.id), str(product.category_id) if product.category_id else None
    return [g for g in groups if pid in (g.product_ids or []) or (cid and cid in (g.category_ids or []))]


def _line(product, *, package=None, variant=None, quantity: float = 1):
    """A line to price. The product's own price is sent as a fallback: a price list row (branch or default) wins over it."""
    from app.modules.sales.schemas.order_item import OrderItemCreate
    if package is not None:
        sent = d(package.retail_price) if package.retail_price is not None else d(product.price) * d(package.units_per_package)
        return OrderItemCreate(product_id=product.id, product_name=product.name, unit_price=float(sent), quantity=quantity,
                               packaging_id=package.id, package_quantity=quantity, package_price=float(sent))
    if variant is not None:
        sent = d(variant.price) if variant.price else d(product.price)
        return OrderItemCreate(product_id=product.id, variant_id=variant.id, product_name=product.name, unit_price=float(sent), quantity=quantity)
    return OrderItemCreate(product_id=product.id, product_name=product.name, unit_price=float(d(product.price)), quantity=quantity)


async def menu(db: AsyncSession, tenant_id, branch_id: uuid.UUID) -> dict:
    """Every sellable product with its price now (and its serving sizes and variants), station, choices and availability."""
    from app.modules.inventory.models.category import Category
    from app.modules.inventory.models.packaging import ProductPackaging
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.models.variant import ProductVariant
    from app.modules.inventory.schemas.product import SALEABLE_ITEM_TYPES
    from app.modules.sales.service.order import till_prices

    products = list((await db.execute(select(Product).where(
        Product.tenant_id == tenant_id, Product.is_active.is_(True),
        func.coalesce(Product.item_type, "finished_good").in_(sorted(SALEABLE_ITEM_TYPES))).order_by(Product.name).limit(2000))).scalars())
    ids = [p.id for p in products]
    packs = list((await db.execute(select(ProductPackaging).where(ProductPackaging.product_id.in_(ids), ProductPackaging.is_active.is_(True),
                                                                  ProductPackaging.can_sell.is_(True)))).scalars()) if ids else []
    variants = list((await db.execute(select(ProductVariant).where(ProductVariant.product_id.in_(ids)))).scalars()) if ids else []
    by_id = {p.id: p for p in products}
    lines, keys = [], []
    for p in products:
        if not p.has_variants:
            lines.append(_line(p))
            keys.append(("p", p.id))
    for pk in packs:
        lines.append(_line(by_id[pk.product_id], package=pk))
        keys.append(("k", pk.id))
    for v in variants:
        lines.append(_line(by_id[v.product_id], variant=v))
        keys.append(("v", v.id))
    priced = await till_prices(db, tenant_id, branch_id, lines) if lines else []
    price = {key: float(line.package_price if key[0] == "k" else line.unit_price) for key, line in zip(keys, priced, strict=True)}

    settings, stations, groups = await _settings(db, tenant_id)
    categories = {c.id: c for c in (await db.execute(select(Category).where(Category.tenant_id == tenant_id))).scalars()}
    by_product_packs: dict = {}
    for pk in packs:
        by_product_packs.setdefault(pk.product_id, []).append(pk)
    by_product_variants: dict = {}
    for v in variants:
        by_product_variants.setdefault(v.product_id, []).append(v)
    items = []
    for p in products:
        setting = settings.get(p.id)
        station = station_for(p, setting, stations)
        category = categories.get(p.category_id)
        items.append({
            "id": str(p.id), "name": p.name, "description": p.description, "image_url": p.image_url,
            "category_id": str(p.category_id) if p.category_id else None, "category": category.name if category else None,
            "price": price.get(("p", p.id)), "available": setting.available if setting else True,
            "station_id": str(station.id) if station else None, "station": station.name if station else None,
            "station_kind": station.kind if station else None,
            "sizes": [{"id": str(pk.id), "name": pk.name, "price": price.get(("k", pk.id))} for pk in by_product_packs.get(p.id, [])],
            "variants": [{"id": str(v.id), "name": " / ".join(str(x) for x in (v.attributes or {}).values()) or (v.sku or "Variant"),
                          "price": price.get(("v", v.id))} for v in by_product_variants.get(p.id, [])],
            "modifier_group_ids": [str(g.id) for g in groups_for(p, groups)],
        })
    return {"items": items, "modifier_groups": [_group_out(g) for g in groups], "stations": [_station_out(s) for s in stations],
            "categories": sorted({i["category"] for i in items if i["category"]})}


# ── Open orders ─────────────────────────────────────────────────────────────

def _remaining(i: HospitalityOrderItem) -> Decimal:
    return Decimal(0) if i.status == "cancelled" else d(i.quantity) - d(i.paid_quantity)


def _item_price(i: HospitalityOrderItem) -> Decimal:
    """One unit of the item with its choices."""
    return d(i.unit_price) + sum((d(m.get("price")) for m in (i.modifiers or [])), Decimal(0))


def _item_out(i: HospitalityOrderItem, stations: dict) -> dict:
    station = stations.get(i.station_id)
    return {"id": str(i.id), "product_id": str(i.product_id) if i.product_id else None, "name": i.name, "size_name": i.size_name,
            "variant_id": str(i.variant_id) if i.variant_id else None, "packaging_id": str(i.packaging_id) if i.packaging_id else None,
            "quantity": float(i.quantity), "paid_quantity": float(i.paid_quantity), "unit_price": float(i.unit_price),
            "modifiers": i.modifiers or [], "notes": i.notes, "status": i.status,
            "station_id": str(i.station_id) if i.station_id else None, "station": station.name if station else None,
            "line_total": float(money(_item_price(i) * d(i.quantity))) if i.status != "cancelled" else 0.0,
            "sent_at": i.sent_at, "ready_at": i.ready_at, "served_at": i.served_at, "cancel_reason": i.cancel_reason}


async def _names(db, ids) -> dict:
    from app.modules.tenants.models.user import User
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: (u.full_name or u.email) for u in (await db.execute(select(User).where(User.id.in_(ids)))).scalars()}


async def _order_out(db, o: HospitalityOrder, *, tables: dict | None = None, stations: dict | None = None, names: dict | None = None) -> dict:
    if tables is None:
        tables = {o.table_id: await db.get(DiningTable, o.table_id)} if o.table_id else {}
    if stations is None:
        stations = {s.id: s for s in (await db.execute(select(PrepStation).where(PrepStation.tenant_id == o.tenant_id))).scalars()}
    if names is None:
        names = await _names(db, [o.waiter_id])
    live = [i for i in o.items if i.status != "cancelled"]
    total = sum((money(_item_price(i) * d(i.quantity)) for i in live), Decimal(0))
    paid = sum((money(_item_price(i) * d(i.paid_quantity)) for i in live), Decimal(0))
    table = tables.get(o.table_id)
    return {
        "id": str(o.id), "number": o.number, "channel": o.channel, "channel_label": CHANNEL_LABELS.get(o.channel, o.channel),
        "status": o.status, "branch_id": str(o.branch_id), "table_id": str(o.table_id) if o.table_id else None,
        "table": table.name if table else None, "name": o.name, "guests": o.guests,
        "waiter_id": str(o.waiter_id) if o.waiter_id else None, "waiter": names.get(o.waiter_id),
        "customer_id": str(o.customer_id) if o.customer_id else None, "notes": o.notes,
        "opened_at": o.opened_at, "closed_at": o.closed_at, "bill_printed_at": o.bill_printed_at,
        "total": float(total), "paid": float(paid), "due": float(total - paid),
        "counts": {s: sum(1 for i in o.items if i.status == s) for s in ("new", "sent", "preparing", "ready", "served")},
        "items": [_item_out(i, stations) for i in o.items],
    }


async def _next_number(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"hospitality-order:{tenant_id}"})
    return int((await db.execute(select(func.coalesce(func.max(HospitalityOrder.number), 0)).where(HospitalityOrder.tenant_id == tenant_id))).scalar_one()) + 1


async def _check_staff(db, tenant_id, waiter_id, customer_id) -> None:
    if waiter_id:
        from app.modules.tenants.models.user import User
        user = await db.get(User, waiter_id)
        if user is None or user.tenant_id != tenant_id or not user.is_active:
            raise ValidationError("Choose a waiter from this business", field_errors={"waiter_id": ["Choose someone from the list"]})
    if customer_id:
        from app.modules.sales.models.customer import Customer
        customer = await db.get(Customer, customer_id)
        if customer is None or customer.tenant_id != tenant_id:
            raise ValidationError("Choose a customer of this business", field_errors={"customer_id": ["Choose a customer from the list"]})


async def open_order(db: AsyncSession, tenant_id, user, active, branch_ids, data: OpenIn) -> dict:
    await _check_staff(db, tenant_id, data.waiter_id, data.customer_id)
    if data.channel == "dine_in" and not data.table_id:
        raise ValidationError("Choose a table", field_errors={"table_id": ["Choose a table"]})
    if data.channel == "bar_tab" and not (data.name or "").strip() and not data.table_id:
        raise ValidationError("Give the tab a name", field_errors={"name": ["Whose tab is it?"]})
    table = None
    if data.table_id:
        table = await _get(db, DiningTable, tenant_id, data.table_id, "Table", lock=True)
        _check_branch(branch_ids, table.branch_id, "Table")
        if not table.is_active:
            raise ValidationError("This table is no longer used")
        if table.hold == "unavailable":
            raise ConflictError(f"Table {table.name} is marked unavailable.")
        existing = await _open_on_table(db, table.id)
        if existing is not None:
            raise ConflictError(f"Table {table.name} already has an open order (#{existing.number}). Open it instead.")
        branch_id = table.branch_id
    else:
        branch_id = await resolve_branch(db, tenant_id, user, active)
    order = HospitalityOrder(tenant_id=tenant_id, number=await _next_number(db, tenant_id), branch_id=branch_id, channel=data.channel,
                             table_id=table.id if table else None, name=(data.name or "").strip() or None, guests=data.guests,
                             waiter_id=data.waiter_id or user.id, customer_id=data.customer_id, notes=data.notes,
                             opened_by=user.id, opened_at=_now())
    db.add(order)
    if table is not None:
        table.hold = None  # a table being seated is no longer waiting to be cleaned
    try:
        await db.flush()
    except IntegrityError as exc:  # someone opened this table a moment ago
        await db.rollback()
        raise ConflictError("Someone just opened this table. Refresh and open their order.") from exc
    await _audit(db, tenant_id, user, "hospitality.order_opened", "hospitality_order", order.id,
                 f"Order #{order.number} opened" + (f" on table {table.name}" if table else ""))
    await db.commit()
    return await get_order(db, tenant_id, branch_ids, order.id)


async def _load(db: AsyncSession, tenant_id, branch_ids, order_id, *, lock: bool = False, open_only: bool = True) -> HospitalityOrder:
    order = await _get(db, HospitalityOrder, tenant_id, order_id, "Order", lock=lock)
    _check_branch(branch_ids, order.branch_id)
    await db.refresh(order, ["items"])  # never a list cached earlier in this session
    if open_only and order.status != "open":
        raise ConflictError(f"Order #{order.number} is already {order.status}.")
    return order


async def get_order(db: AsyncSession, tenant_id, branch_ids, order_id) -> dict:
    order = await _load(db, tenant_id, branch_ids, order_id, open_only=False)
    out = await _order_out(db, order)
    payments = (await db.execute(select(HospitalityPayment).where(HospitalityPayment.order_id == order.id).order_by(HospitalityPayment.created_at))).scalars().all()
    from app.modules.sales.models.order import Order
    sale_ids = [p.sales_order_id for p in payments if p.sales_order_id]
    numbers = {o.id: o.order_number for o in (await db.execute(select(Order).where(Order.id.in_(sale_ids)))).scalars()} if sale_ids else {}
    out["payments"] = [{"id": str(p.id), "sales_order_id": str(p.sales_order_id) if p.sales_order_id else None,
                        "sale_number": numbers.get(p.sales_order_id), "total": float(p.total), "created_at": p.created_at} for p in payments]
    return out


async def update_order(db: AsyncSession, tenant_id, user, branch_ids, order_id, data: OrderPatch) -> dict:
    order = await _load(db, tenant_id, branch_ids, order_id, lock=True)
    sent = data.model_fields_set
    await _check_staff(db, tenant_id, data.waiter_id if "waiter_id" in sent else None, data.customer_id if "customer_id" in sent else None)
    for field in ("name", "guests", "waiter_id", "customer_id", "notes"):
        if field in sent:
            setattr(order, field, getattr(data, field))
    await _audit(db, tenant_id, user, "hospitality.order_updated", "hospitality_order", order.id, f"Order #{order.number} updated",
                 {k: str(getattr(data, k)) for k in sent})
    await db.commit()
    return await get_order(db, tenant_id, branch_ids, order.id)


async def add_items(db: AsyncSession, tenant_id, user, branch_ids, order_id, data: AddItemsIn) -> dict:
    from app.modules.inventory.models.product import Product
    from app.modules.sales.service.order import till_prices

    order = await _load(db, tenant_id, branch_ids, order_id, lock=True)
    products = {p.id: p for p in (await db.execute(select(Product).where(
        Product.tenant_id == tenant_id, Product.id.in_({i.product_id for i in data.items})))).scalars()}
    settings, stations, groups = await _settings(db, tenant_id)
    lines = []
    for i in data.items:
        product = products.get(i.product_id)
        if product is None or not product.is_active:
            raise ValidationError("An item is not on the menu any more. Refresh the menu.")
        if settings.get(product.id) is not None and not settings[product.id].available:
            raise ConflictError(f"{product.name} is sold out right now.")
        if product.has_variants and not i.variant_id:
            raise ValidationError(f"Choose which {product.name}")
        if i.packaging_id and d(i.quantity) != d(i.quantity).to_integral_value():
            raise ValidationError(f"{product.name}: order whole servings")
        package = variant = None
        if i.packaging_id:
            from app.modules.inventory.models.packaging import ProductPackaging
            package = await db.get(ProductPackaging, i.packaging_id)
            if package is None or package.product_id != product.id or not package.is_active or not package.can_sell:
                raise ValidationError(f"{product.name}: choose one of its serving sizes")
        if i.variant_id:
            from app.modules.inventory.models.variant import ProductVariant
            variant = await db.get(ProductVariant, i.variant_id)
            if variant is None or variant.product_id != product.id:
                raise ValidationError(f"{product.name}: choose one of its options")
        lines.append(_line(product, package=package, variant=variant, quantity=float(i.quantity)))
    priced = await till_prices(db, tenant_id, order.branch_id, lines)
    now = _now()
    line_no = max((i.line_no for i in order.items), default=0)
    for i, line in zip(data.items, priced, strict=True):
        product = products[i.product_id]
        allowed = groups_for(product, groups)
        options = {o.id: (g, o) for g in allowed for o in g.options if o.is_active}
        chosen = []
        for option_id in i.option_ids:
            if option_id not in options:
                raise ValidationError(f"{product.name}: a choice is not offered for it. Refresh the menu.")
            g, o = options[option_id]
            chosen.append({"option_id": str(o.id), "group": g.name, "name": o.name, "price": float(o.price),
                           "product_id": str(o.product_id) if o.product_id else None})
        for g in allowed:
            n = sum(1 for c in chosen if c["group"] == g.name)
            if n < g.min_choices:
                raise ValidationError(f"{product.name}: choose {g.name.lower()}")
            if n > g.max_choices:
                raise ValidationError(f"{product.name}: choose at most {g.max_choices} for {g.name.lower()}")
        size = line.unit_name if i.packaging_id else None
        if i.variant_id:
            from app.modules.inventory.models.variant import ProductVariant
            variant = await db.get(ProductVariant, i.variant_id)
            size = " / ".join(str(x) for x in (variant.attributes or {}).values()) or variant.sku
        station = station_for(product, settings.get(product.id), stations)
        status = "sent" if data.send else "new"
        if data.send and station is None:
            status = "served"  # nothing to prepare (a bottled soda handed over at once)
        line_no += 1
        item = HospitalityOrderItem(
            tenant_id=tenant_id, order_id=order.id, line_no=line_no, product_id=product.id, variant_id=i.variant_id, packaging_id=i.packaging_id,
            name=product.name, size_name=size, quantity=d(i.quantity).quantize(QTY),
            unit_price=money(line.package_price if i.packaging_id else line.unit_price), modifiers=chosen,
            notes=(i.notes or "").strip() or None, station_id=station.id if station else None, status=status, added_by=user.id,
            sent_at=now if data.send else None, served_at=now if status == "served" else None)
        db.add(item)
    await db.flush()
    await _audit(db, tenant_id, user, "hospitality.items_added", "hospitality_order", order.id,
                 f"{len(data.items)} item(s) added to order #{order.number}" + (" and sent" if data.send else ""))
    await db.commit()
    return await get_order(db, tenant_id, branch_ids, order.id)


async def send_items(db: AsyncSession, tenant_id, user, branch_ids, order_id) -> dict:
    order = await _load(db, tenant_id, branch_ids, order_id, lock=True)
    now, n = _now(), 0
    for item in order.items:
        if item.status == "new":
            item.status, item.sent_at = ("sent", now) if item.station_id else ("served", now)
            if item.status == "served":
                item.served_at = now
            n += 1
    if not n:
        raise ValidationError("There is nothing new to send.")
    await _audit(db, tenant_id, user, "hospitality.items_sent", "hospitality_order", order.id, f"{n} item(s) of order #{order.number} sent")
    await db.commit()
    return await get_order(db, tenant_id, branch_ids, order.id)


async def _item(db, tenant_id, branch_ids, item_id) -> tuple[HospitalityOrder, HospitalityOrderItem]:
    item = await _get(db, HospitalityOrderItem, tenant_id, item_id, "Item")
    order = await _load(db, tenant_id, branch_ids, item.order_id, lock=True)
    item = next(i for i in order.items if i.id == item_id)
    return order, item


async def update_item(db: AsyncSession, tenant_id, user, branch_ids, item_id, data: ItemPatch) -> dict:
    order, item = await _item(db, tenant_id, branch_ids, item_id)
    if item.status != "new":
        raise ConflictError("This item was already sent. Cancel it and add it again instead.")
    if data.quantity is not None:
        if item.packaging_id and d(data.quantity) != d(data.quantity).to_integral_value():
            raise ValidationError("Order whole servings")
        item.quantity = d(data.quantity).quantize(QTY)
    if "notes" in data.model_fields_set:
        item.notes = (data.notes or "").strip() or None
    await db.commit()
    return await get_order(db, tenant_id, branch_ids, order.id)


async def cancel_item(db: AsyncSession, tenant_id, user, branch_ids, item_id, reason: str | None, may_void: bool) -> dict:
    order, item = await _item(db, tenant_id, branch_ids, item_id)
    if item.status == "cancelled":
        raise ConflictError("This item is already cancelled.")
    if d(item.paid_quantity) > 0:
        raise ConflictError("Part of this item is already paid. Refund it from the sale instead.")
    if item.status != "new":
        if not may_void:
            raise ForbiddenError("This item was already sent to the kitchen or bar. A manager (hospitality approve permission) must cancel it.")
        if not (reason or "").strip():
            raise ValidationError("Say why it is cancelled", field_errors={"reason": ["Say why it is cancelled"]})
    was = item.status
    item.status, item.cancelled_at, item.cancelled_by, item.cancel_reason = "cancelled", _now(), user.id, (reason or "").strip() or None
    await _audit(db, tenant_id, user, "hospitality.item_cancelled", "hospitality_order", order.id,
                 f"{item.name} cancelled on order #{order.number}", {"item_id": str(item.id), "was": was, "reason": item.cancel_reason,
                                                                      "quantity": str(item.quantity)})
    await _close_if_done(db, order)
    await db.commit()
    return await get_order(db, tenant_id, branch_ids, order.id)


async def set_status(db: AsyncSession, tenant_id, user, branch_ids, item_ids: list[uuid.UUID], status: str) -> dict:
    """The kitchen, bar or waiter moves items on (or one step back to undo). Items of closed orders can still be marked served."""
    items = list((await db.execute(select(HospitalityOrderItem).where(HospitalityOrderItem.tenant_id == tenant_id,
                                                                       HospitalityOrderItem.id.in_(item_ids)).with_for_update())).scalars())
    if len(items) != len(set(item_ids)):
        raise NotFoundError("An item was not found. Refresh the screen.")
    orders = {o.id: o for o in (await db.execute(select(HospitalityOrder).where(HospitalityOrder.id.in_({i.order_id for i in items})))).scalars()}
    now, changed = _now(), 0
    for item in items:
        _check_branch(branch_ids, orders[item.order_id].branch_id, "Item")
        if item.status == status:
            continue
        if status not in NEXT.get(item.status, set()):
            raise ConflictError(f"{item.name} is {item.status}: it can't be marked {status}. Refresh the screen.")
        item.status = status
        if status == "preparing":
            item.started_at = item.started_at or now
        elif status == "ready":
            item.ready_at = now
        elif status == "served":
            item.served_at = now
        changed += 1
    await db.commit()
    return {"changed": changed}


async def move_order(db: AsyncSession, tenant_id, user, branch_ids, order_id, table_id) -> dict:
    order = await _load(db, tenant_id, branch_ids, order_id, lock=True)
    table = await _get(db, DiningTable, tenant_id, table_id, "Table", lock=True)
    if table.branch_id != order.branch_id:
        raise ValidationError("Move it to a table in the same branch")
    if table.hold == "unavailable" or not table.is_active:
        raise ConflictError(f"Table {table.name} can't be used right now.")
    busy = await _open_on_table(db, table.id)
    if busy is not None and busy.id != order.id:
        raise ConflictError(f"Table {table.name} already has order #{busy.number}. Merge the orders instead.")
    before = order.table_id
    order.table_id, table.hold = table.id, None
    if order.channel != "bar_tab":
        order.channel = "dine_in"
    await _flush_unique(db, "table_id", "Someone just opened that table. Refresh and try again.")
    await _audit(db, tenant_id, user, "hospitality.order_moved", "hospitality_order", order.id, f"Order #{order.number} moved to table {table.name}",
                 {"from": str(before) if before else None, "to": str(table.id)})
    await db.commit()
    return await get_order(db, tenant_id, branch_ids, order.id)


async def merge_orders(db: AsyncSession, tenant_id, user, branch_ids, order_id, into_id) -> dict:
    if order_id == into_id:
        raise ValidationError("Choose another order to merge into")
    first, second = sorted([order_id, into_id])  # lock in a fixed order so two merges can't wait on each other
    a = await _load(db, tenant_id, branch_ids, first, lock=True)
    b = await _load(db, tenant_id, branch_ids, second, lock=True)
    source, target = (a, b) if a.id == order_id else (b, a)
    if source.branch_id != target.branch_id:
        raise ValidationError("Merge orders of the same branch")
    if any(d(i.paid_quantity) > 0 for i in source.items):
        raise ConflictError(f"Order #{source.number} is partly paid. Pay the rest of it on its own.")
    start = max((i.line_no for i in target.items), default=0)
    for n, item in enumerate(source.items, 1):
        item.order_id, item.line_no = target.id, start + n
    source.status, source.closed_at, source.cancel_reason = "cancelled", _now(), f"Merged into order #{target.number}"
    source.table_id = None
    if target.guests and source.guests:
        target.guests += source.guests
    await _audit(db, tenant_id, user, "hospitality.orders_merged", "hospitality_order", target.id,
                 f"Order #{source.number} merged into #{target.number}", {"from": str(source.id)})
    await db.commit()
    return await get_order(db, tenant_id, branch_ids, target.id)


async def cancel_order(db: AsyncSession, tenant_id, user, branch_ids, order_id, reason: str | None, may_void: bool) -> dict:
    order = await _load(db, tenant_id, branch_ids, order_id, lock=True)
    if any(d(i.paid_quantity) > 0 for i in order.items):
        raise ConflictError("Part of this order is paid. Cancel the remaining items one by one.")
    sent = [i for i in order.items if i.status not in ("new", "cancelled")]
    if sent and not may_void:
        raise ForbiddenError("Items were already sent to the kitchen or bar. A manager must cancel this order.")
    if sent and not (reason or "").strip():
        raise ValidationError("Say why it is cancelled", field_errors={"reason": ["Say why it is cancelled"]})
    now = _now()
    for item in order.items:
        if item.status != "cancelled":
            item.status, item.cancelled_at, item.cancelled_by, item.cancel_reason = "cancelled", now, user.id, (reason or "").strip() or None
    order.status, order.closed_at, order.cancel_reason = "cancelled", now, (reason or "").strip() or None
    await _audit(db, tenant_id, user, "hospitality.order_cancelled", "hospitality_order", order.id, f"Order #{order.number} cancelled",
                 {"reason": order.cancel_reason, "sent_items": len(sent)})
    await db.commit()
    return await get_order(db, tenant_id, branch_ids, order.id)


async def _close_if_done(db: AsyncSession, order: HospitalityOrder) -> None:
    live = [i for i in order.items if i.status != "cancelled"]
    if all(_remaining(i) <= 0 for i in live):
        order.status, order.closed_at = ("closed" if any(d(i.paid_quantity) > 0 for i in live) else "cancelled"), _now()
        if not live:
            order.cancel_reason = order.cancel_reason or "Every item was cancelled"


async def mark_bill(db: AsyncSession, tenant_id, user, branch_ids, order_id) -> dict:
    order = await _load(db, tenant_id, branch_ids, order_id, lock=True)
    order.bill_printed_at = _now()
    await db.commit()
    return await get_order(db, tenant_id, branch_ids, order.id)


async def pay(db: AsyncSession, tenant_id, user, branch_ids, order_id, data: PayIn, *, can_sell_credit: bool, can_approve_credit: bool,
              can_approve_sale: bool) -> dict:
    """Pay all or part of the bill: one ordinary Completed sale for the items and quantities chosen, at the prices they were ordered at."""
    from app.modules.sales.schemas.order import OrderCreate
    from app.modules.sales.schemas.order_item import OrderItemCreate
    from app.modules.sales.service.order import create_order

    done = (await db.execute(select(HospitalityPayment).where(HospitalityPayment.tenant_id == tenant_id,
                                                              HospitalityPayment.request_key == data.request_key))).scalar_one_or_none()
    if done is not None and done.sales_order_id is not None:  # a retry of a payment already recorded
        return {"order": await get_order(db, tenant_id, branch_ids, done.order_id), "sales_order_id": str(done.sales_order_id), "repeated": True}
    order = await _load(db, tenant_id, branch_ids, order_id, lock=True)
    items = {i.id: i for i in order.items}
    wanted = data.lines or [type("L", (), {"item_id": i.id, "quantity": float(_remaining(i))})() for i in order.items if _remaining(i) > 0]
    if not wanted:
        raise ValidationError("There is nothing left to pay on this order.")
    picked: list[tuple[HospitalityOrderItem, Decimal]] = []
    for line in wanted:
        item = items.get(line.item_id)
        if item is None or item.status == "cancelled":
            raise ValidationError("An item to pay is not on this order. Refresh the bill.")
        qty = d(line.quantity).quantize(QTY)
        if qty > _remaining(item):
            raise ConflictError(f"{item.name}: only {_remaining(item).normalize():f} left to pay. Refresh the bill.")
        if item.packaging_id and qty != qty.to_integral_value():
            raise ValidationError(f"{item.name}: pay whole servings")
        picked.append((item, qty))

    table = await db.get(DiningTable, order.table_id) if order.table_id else None
    where = f"Table {table.name}" if table else (order.name or CHANNEL_LABELS.get(order.channel, ""))
    sale_lines: list[OrderItemCreate] = []
    total = Decimal(0)
    for item, qty in picked:
        free_choices = [m["name"] for m in (item.modifiers or []) if not d(m.get("price")) and not m.get("product_id")]
        label = item.name + (f" ({item.size_name})" if item.size_name and not item.packaging_id else "") + (f" — {', '.join(free_choices)}" if free_choices else "")
        if item.packaging_id:
            sale_lines.append(OrderItemCreate(product_id=item.product_id, product_name=label, unit_price=float(item.unit_price), quantity=float(qty),
                                              packaging_id=item.packaging_id, package_quantity=float(qty), package_price=float(item.unit_price)))
        else:
            sale_lines.append(OrderItemCreate(product_id=item.product_id, variant_id=item.variant_id, product_name=label,
                                              unit_price=float(item.unit_price), quantity=float(qty)))
        for m in item.modifiers or []:
            if d(m.get("price")) or m.get("product_id"):
                sale_lines.append(OrderItemCreate(product_id=uuid.UUID(m["product_id"]) if m.get("product_id") else None,
                                                  product_name=f"{item.name}: {m['name']}", unit_price=float(d(m.get("price"))), quantity=float(qty)))
        total += money(_item_price(item) * qty)

    # Written first, in the same transaction the sale commits: two tills can't pay the same items twice.
    now = _now()
    for item, qty in picked:
        item.paid_quantity = d(item.paid_quantity) + qty
        if item.status == "new":  # paid before it was sent (a counter or takeaway order): it goes to the kitchen now
            item.sent_at = now
            item.status = "sent" if item.station_id else "served"
            if item.status == "served":
                item.served_at = now
    record = HospitalityPayment(tenant_id=tenant_id, order_id=order.id, request_key=data.request_key,
                                lines=[{"item_id": str(i.id), "quantity": str(q)} for i, q in picked], total=total, paid_by=user.id)
    db.add(record)
    await _close_if_done(db, order)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError("This payment is already being recorded. Refresh the bill.") from exc

    sale = OrderCreate(
        status="Completed", pricing_channel="pos", branch_id=order.branch_id, customer_id=data.customer_id or order.customer_id,
        salesperson_id=order.waiter_id, notes=f"{where} · order #{order.number}", client_order_id=f"hospitality:{data.request_key}",
        payments=data.payments, payment_method=data.payment_method if not data.payments else None,
        amount_paid=data.amount_paid if not data.payments else None, amount_tendered=data.amount_tendered if not data.payments else None,
        payment_reference=data.payment_reference if not data.payments else None, due_date=data.due_date, items=sale_lines)
    try:
        created = await create_order(db, tenant_id, user.id, sale, order.branch_id, can_approve_credit=can_approve_credit,
                                     can_sell_credit=can_sell_credit, can_approve_sale=can_approve_sale,
                                     preserve_quotation_prices=True, can_override_price=False)
    except Exception:
        await db.rollback()
        raise
    record = await db.get(HospitalityPayment, record.id)
    record.sales_order_id = created.id
    await _audit(db, tenant_id, user, "hospitality.paid", "hospitality_order", order.id,
                 f"Order #{order.number}: {money(total)} paid as sale {created.order_number}", {"sales_order_id": str(created.id)})
    await db.commit()
    # A sale the business holds for a manager (approval rules, credit over the limit) stays linked: the items count as billed and
    # the manager completes or rejects it in Sales, as any till sale.
    return {"order": await get_order(db, tenant_id, branch_ids, order.id), "sales_order_id": str(created.id),
            "sale_number": created.order_number, "sale_status": created.status, "outstanding": created.outstanding_balance,
            "repeated": False}


# ── Floor view and the kitchen / bar display ─────────────────────────────────

async def floor(db: AsyncSession, tenant_id, branch_ids) -> dict:
    """Areas and tables with what is happening on each, plus the open orders not on a table (tabs, takeaway, counter)."""
    setup_data = await setup(db, tenant_id, branch_ids)
    orders = list((await db.execute(select(HospitalityOrder).where(HospitalityOrder.tenant_id == tenant_id, HospitalityOrder.status == "open",
                                                                    _visible(branch_ids, HospitalityOrder)).order_by(HospitalityOrder.opened_at))).scalars())
    stations = {s.id: s for s in (await db.execute(select(PrepStation).where(PrepStation.tenant_id == tenant_id))).scalars()}
    tables = {t.id: t for t in (await db.execute(select(DiningTable).where(DiningTable.tenant_id == tenant_id, _visible(branch_ids, DiningTable)))).scalars()}
    names = await _names(db, [o.waiter_id for o in orders])
    outs = [await _order_out(db, o, tables=tables, stations=stations, names=names) for o in orders]
    by_table = {o["table_id"]: o for o in outs if o["table_id"]}
    from app.modules.hospitality.extras import upcoming
    booked = await upcoming(db, tenant_id, branch_ids)
    for t in setup_data["tables"]:
        o = by_table.get(t["id"])
        t["reservation"] = booked.get(t["id"])
        t["status"] = "occupied" if o else (t["hold"] or "available")
        t["order"] = {k: o[k] for k in ("id", "number", "guests", "waiter", "opened_at", "total", "due", "counts")} if o else None
    return {"areas": setup_data["areas"], "tables": [t for t in setup_data["tables"] if t["is_active"]],
            "orders": [{k: v for k, v in o.items() if k != "items"} for o in outs]}


async def kitchen(db: AsyncSession, tenant_id, branch_ids, station_id: uuid.UUID | None, kind: str | None) -> dict:
    """Tickets for the kitchen or bar: per order, the items sent, being prepared and ready (oldest first), and items just cancelled."""
    stations = {s.id: s for s in (await db.execute(select(PrepStation).where(PrepStation.tenant_id == tenant_id))).scalars()}
    wanted = {s.id for s in stations.values() if (station_id is None or s.id == station_id) and (kind is None or s.kind == kind)}
    if not wanted:
        return {"tickets": [], "stations": [_station_out(s) for s in stations.values()]}
    since = _now().timestamp() - 15 * 60
    stmt = (select(HospitalityOrderItem, HospitalityOrder).join(HospitalityOrder, HospitalityOrder.id == HospitalityOrderItem.order_id)
            .where(HospitalityOrderItem.tenant_id == tenant_id, HospitalityOrderItem.station_id.in_(wanted),
                   HospitalityOrderItem.status.in_(("sent", "preparing", "ready", "cancelled")), _visible(branch_ids, HospitalityOrder))
            .order_by(HospitalityOrderItem.sent_at))
    tables = {t.id: t for t in (await db.execute(select(DiningTable).where(DiningTable.tenant_id == tenant_id))).scalars()}
    tickets: dict = {}
    now = _now()
    for item, order in (await db.execute(stmt)).all():
        if item.status == "cancelled" and (item.sent_at is None or item.cancelled_at is None or item.cancelled_at.timestamp() < since):
            continue
        station = stations[item.station_id]
        key = (order.id, station.id)
        if key not in tickets:
            table = tables.get(order.table_id)
            tickets[key] = {"order_id": str(order.id), "number": order.number, "station_id": str(station.id), "station": station.name,
                            "kind": station.kind, "channel": order.channel, "channel_label": CHANNEL_LABELS.get(order.channel),
                            "table": table.name if table else None, "name": order.name, "sent_at": item.sent_at, "items": [],
                            "late_after_minutes": station.late_after_minutes}
        minutes = int((now - item.sent_at).total_seconds() // 60) if item.sent_at else 0
        tickets[key]["items"].append({"id": str(item.id), "name": item.name, "size_name": item.size_name, "quantity": float(item.quantity),
                                      "modifiers": [m["name"] for m in item.modifiers or []], "notes": item.notes, "status": item.status,
                                      "minutes": minutes, "cancel_reason": item.cancel_reason})
    out = []
    for t in tickets.values():
        active = [i for i in t["items"] if i["status"] != "cancelled"]
        if not active and not t["items"]:
            continue
        t["minutes"] = max((i["minutes"] for i in active), default=0)
        t["late"] = any(i["status"] in ("sent", "preparing") and i["minutes"] >= t["late_after_minutes"] for i in active)
        t["all_ready"] = bool(active) and all(i["status"] == "ready" for i in active)
        out.append(t)
    out.sort(key=lambda t: (t["all_ready"], t["sent_at"] or now))
    return {"tickets": out, "stations": [_station_out(s) for s in stations.values() if s.is_active]}


async def summary(db: AsyncSession, tenant_id, branch_ids) -> dict:
    """Counts for the workspace header: open orders, tables in use, items waiting in the kitchen and bar, items ready to serve."""
    open_orders = (await db.execute(select(func.count()).select_from(HospitalityOrder).where(
        HospitalityOrder.tenant_id == tenant_id, HospitalityOrder.status == "open", _visible(branch_ids, HospitalityOrder)))).scalar_one()
    rows = (await db.execute(select(PrepStation.kind, HospitalityOrderItem.status, func.count())
                             .join(PrepStation, PrepStation.id == HospitalityOrderItem.station_id)
                             .join(HospitalityOrder, HospitalityOrder.id == HospitalityOrderItem.order_id)
                             .where(HospitalityOrderItem.tenant_id == tenant_id, HospitalityOrderItem.status.in_(("sent", "preparing", "ready")),
                                    _visible(branch_ids, HospitalityOrder))
                             .group_by(PrepStation.kind, HospitalityOrderItem.status))).all()
    waiting = {"kitchen": 0, "bar": 0}
    ready = 0
    for kind, status, n in rows:
        if status == "ready":
            ready += n
        else:
            waiting[kind] = waiting.get(kind, 0) + n
    tables = (await db.execute(select(func.count()).select_from(DiningTable).where(
        DiningTable.tenant_id == tenant_id, DiningTable.is_active.is_(True), _visible(branch_ids, DiningTable)))).scalar_one()
    used = (await db.execute(select(func.count()).select_from(HospitalityOrder).where(
        HospitalityOrder.tenant_id == tenant_id, HospitalityOrder.status == "open", HospitalityOrder.table_id.is_not(None),
        _visible(branch_ids, HospitalityOrder)))).scalar_one()
    return {"open_orders": open_orders, "tables": tables, "tables_in_use": used, "kitchen_waiting": waiting["kitchen"],
            "bar_waiting": waiting["bar"], "ready_to_serve": ready}
