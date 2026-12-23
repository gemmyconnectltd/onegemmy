"""Sale options: one manufactured product sold several ways (e.g. 20 L water as a Refill, or with a New container).

- The product stays one product: its stock, cost, tax and recipe are untouched. An option adds its own price and the materials taken from
  the sale's warehouse with each unit sold (a cap and seal for a refill; a new jerrycan, cap and seal for a new container).
- Selling with an option: the product leaves stock as before (credited to Inventory 1200 at its cost), and the option's materials leave as
  "used_at_sale" movements linked to the sale line through the made-when-sold engine (credited to Raw Materials 1210). The line keeps a
  snapshot: the option's name and type, the materials and their cost, so later changes never rewrite a past sale.
- Manufacturing businesses only, checked on the server.
"""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.sale_option import (
    SALE_OPTION_KINDS,
    ManufacturingSaleOption,
    ManufacturingSaleOptionMaterial,
)

ZERO = Decimal(0)
# The option's materials move against the sale line under their own reference, apart from a made-when-sold recipe's ("order_item").
OPTION_REF = "order_item_option"
KIND_LABELS = {"refill": "Refill", "new_container": "New container"}
# Materials an option may take: stock items. Not a service, and not a returnable asset (lent out and owed back, tracked as containers).
MATERIAL_TYPES = ("raw_material", "packaging", "finished_good")
# The average cost of the stock on hand counts as blended when it is this far from what the approved recipe makes it for today.
BLEND_GAP = Decimal("0.10")


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


async def manufacturing_on(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    """Sale options work only where Manufacturing is on and Pesaa switched sale options on (Tenant.sale_options)."""
    from app.modules.tenants.models import Tenant
    from app.modules.tenants.service.feature import module_status
    if not (await db.execute(select(Tenant.sale_options).where(Tenant.id == tenant_id))).scalar_one_or_none():
        return False
    return await module_status(db, tenant_id, "manufacturing") == "enabled"


async def require_manufacturing(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    if not await manufacturing_on(db, tenant_id):
        raise ForbiddenError("Sale options (Refill / New container) aren't switched on for this business. "
                             "They need Manufacturing and are switched on by Pesaa; contact support.")


async def _product(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    product = await db.get(Product, product_id)
    if product is None or product.tenant_id != tenant_id:
        raise NotFoundError("Product not found")
    if (product.item_type or "finished_good") != "finished_good":
        raise ValidationError(f"'{product.name}' is not a finished product, so it has no sale options")
    if product.has_variants:
        raise ValidationError(f"'{product.name}' has variants. Sale options are for products without variants.")
    return product


async def _option(db: AsyncSession, tenant_id: uuid.UUID, option_id: uuid.UUID) -> ManufacturingSaleOption:
    option = await db.get(ManufacturingSaleOption, option_id)
    if option is None or option.tenant_id != tenant_id:
        raise NotFoundError("Sale option not found")
    return option


async def _check_materials(db: AsyncSession, tenant_id: uuid.UUID, product: Product, rows: list[dict]) -> list[tuple[Product, Decimal, bool]]:
    """(material, quantity per unit, comes_back). A material that comes back (the customer's empty container in an exchange) is received
    into stock at its own cost, so it must be packaging or a raw material."""
    from app.modules.manufacturing.service.batches import is_tracked
    out: list[tuple[Product, Decimal, bool]] = []
    seen: set[uuid.UUID] = set()
    for row in rows:
        material_id = row.get("material_id")
        quantity = _d(row.get("quantity"))
        if not material_id:
            raise ValidationError("Choose the material for each line")
        material_id = uuid.UUID(str(material_id))
        if material_id in seen:
            raise ValidationError("Each material appears once: add the quantities together instead")
        seen.add(material_id)
        if quantity <= 0:
            raise ValidationError("Each material needs a quantity above 0")
        material = await db.get(Product, material_id)
        if material is None or material.tenant_id != tenant_id or not material.is_active:
            raise ValidationError("A material was not found in this business")
        if material.id == product.id:
            raise ValidationError(f"'{product.name}' is the product itself: it is always taken. List only the packaging and consumables.")
        if (material.item_type or "finished_good") not in MATERIAL_TYPES:
            raise ValidationError(f"'{material.name}' is a {(material.item_type or '').replace('_', ' ')} item, so it can't be a material of a sale option")
        if material.has_variants:
            raise ValidationError(f"'{material.name}' has variants. Choose a material without variants.")
        if await is_tracked(db, tenant_id, material.id):
            raise ValidationError(f"'{material.name}' is tracked in batches, so it can't be taken at the sale")
        comes_back = bool(row.get("comes_back"))
        if comes_back and (material.item_type or "finished_good") not in ("packaging", "raw_material"):
            raise ValidationError(f"'{material.name}' comes back from the customer, so it must be a packaging item (for example an empty bottle)")
        out.append((material, quantity, comes_back))
    return out


def _clean(data: dict, partial: bool) -> dict:
    out: dict = {}
    if "name" in data or not partial:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("Name the sale option (for example 20 L Refill)")
        out["name"] = name[:120]
    if "kind" in data or not partial:
        kind = str(data.get("kind") or "").strip()
        if kind not in SALE_OPTION_KINDS:
            raise ValidationError("Choose Refill or New container")
        out["kind"] = kind
    if "price" in data or not partial:
        price = _d(data.get("price"))
        if price < 0:
            raise ValidationError("The price can't be below 0")
        out["price"] = price.quantize(Decimal("0.01"))
    if "sort_order" in data:
        out["sort_order"] = int(data.get("sort_order") or 0)
    if "is_active" in data:
        out["is_active"] = bool(data.get("is_active"))
    return out


async def _name_taken(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, name: str, skip: uuid.UUID | None) -> bool:
    stmt = select(ManufacturingSaleOption.id).where(
        ManufacturingSaleOption.tenant_id == tenant_id, ManufacturingSaleOption.product_id == product_id,
        func.lower(ManufacturingSaleOption.name) == name.lower(), ManufacturingSaleOption.is_active.is_(True))
    if skip is not None:
        stmt = stmt.where(ManufacturingSaleOption.id != skip)
    return (await db.execute(stmt.limit(1))).first() is not None


# ── Cost ─────────────────────────────────────────────────────────────────────

async def product_cost(db: AsyncSession, tenant_id: uuid.UUID, product: Product) -> dict:
    """What one unit of the product itself costs, and on what basis.

    made_at_sale: its recipe's materials at today's cost (that is what a sale takes). Otherwise the average cost of the stock on hand (what a
    sale credits to Inventory), flagged as blended when it is far from what the approved recipe makes it for today: stock made or bought
    earlier at a different cost is still being sold."""
    from app.modules.manufacturing.service.at_sale import at_sale_ids, recipe
    from app.modules.manufacturing.service.bom_engine import approved_for, cost_estimate
    if product.id in await at_sale_ids(db, tenant_id, [product.id]):
        try:
            needs = await recipe(db, tenant_id, product.id, product.name)
        except ValidationError as exc:
            return {"unit_cost": ZERO, "basis": "made_at_sale", "estimated": True, "recipe_unit_cost": None, "note": str(getattr(exc, "detail", exc))}
        cost = sum((n.per_unit * _d(n.product.cost) for n in needs), ZERO)
        return {"unit_cost": cost, "basis": "made_at_sale", "estimated": False, "recipe_unit_cost": cost,
                "note": "Made when sold: its recipe's materials at today's cost."}
    average = _d(product.cost)
    recipe_cost = None
    bom = await approved_for(db, tenant_id, product.id)
    if bom is not None:
        estimate = await cost_estimate(db, tenant_id, bom)
        recipe_cost = _d(estimate.get("cost_per_good_unit") or estimate.get("unit_cost"))
    blended = recipe_cost is not None and recipe_cost > 0 and abs(average - recipe_cost) > recipe_cost * BLEND_GAP
    note = "Average cost of the stock on hand."
    if blended:
        note = (f"Blended: the stock on hand averages {average.normalize():,f} a unit, while the approved recipe makes it for "
                f"{recipe_cost.quantize(Decimal('0.01')).normalize():,f} today. Sales use the average until the older stock is sold.")
    return {"unit_cost": average, "basis": "average", "estimated": blended, "recipe_unit_cost": recipe_cost, "note": note}


async def materials_unit_costs(db: AsyncSession, tenant_id: uuid.UUID, option_ids) -> dict[uuid.UUID, Decimal]:
    """Per option: its materials' cost per unit sold, at each material's current (moving-average) cost; what comes back (an exchanged
    empty container) counts against it, so this can be negative."""
    ids = [o for o in option_ids if o]
    if not ids:
        return {}
    rows = (await db.execute(select(ManufacturingSaleOptionMaterial.option_id, ManufacturingSaleOptionMaterial.quantity, Product.cost,
                                    ManufacturingSaleOptionMaterial.comes_back)
                             .join(Product, Product.id == ManufacturingSaleOptionMaterial.material_id)
                             .where(ManufacturingSaleOptionMaterial.tenant_id == tenant_id, ManufacturingSaleOptionMaterial.option_id.in_(ids)))).all()
    out = dict.fromkeys(ids, ZERO)
    for option_id, quantity, cost, comes_back in rows:
        out[option_id] = out.get(option_id, ZERO) + (-1 if comes_back else 1) * _d(quantity) * _d(cost)
    return out


async def _describe(db: AsyncSession, tenant_id: uuid.UUID, product: Product, options: list[ManufacturingSaleOption],
                    warehouse_id: uuid.UUID | None = None) -> list[dict]:
    base = await product_cost(db, tenant_id, product)
    material_ids = {m.material_id for o in options for m in o.materials}
    materials = {p.id: p for p in (await db.execute(select(Product).where(Product.id.in_(material_ids)))).scalars().all()} if material_ids else {}
    on_hand = None
    if warehouse_id is not None and material_ids:
        from app.modules.inventory.service.branch_stock import stock_in
        on_hand = await stock_in(db, tenant_id, {warehouse_id})
    out = []
    for o in sorted(options, key=lambda x: (not x.is_active, x.sort_order, x.name.lower())):
        rows, materials_cost, available, limiting = [], ZERO, None, None
        for m in o.materials:
            p = materials.get(m.material_id)
            unit = _d(p.cost) if p is not None else ZERO
            qty = _d(m.quantity)
            sign = -1 if m.comes_back else 1
            materials_cost += sign * unit * qty
            have = (on_hand.get((m.material_id, None), ZERO) if on_hand is not None else _d(p.stock if p is not None else 0))
            can = int(max(have, ZERO) / qty) if qty > 0 and not m.comes_back else None  # what comes back never limits a sale
            if can is not None and (available is None or can < available):
                available, limiting = can, p.name if p is not None else None
            rows.append({"id": m.id, "material_id": m.material_id, "name": p.name if p is not None else "", "sku": p.sku if p is not None else None,
                         "item_type": p.item_type if p is not None else None, "quantity": float(qty), "unit_cost": float(unit),
                         "cost": float((sign * unit * qty).quantize(Decimal("0.01"))), "on_hand": float(have), "comes_back": m.comes_back})
        cost = base["unit_cost"] + materials_cost
        price = _d(o.price)
        margin = price - cost
        out.append({
            "id": o.id, "product_id": o.product_id, "name": o.name, "kind": o.kind, "kind_label": KIND_LABELS.get(o.kind, o.kind),
            "price": float(price), "sort_order": o.sort_order, "is_active": o.is_active, "materials": rows,
            "materials_cost": float(materials_cost.quantize(Decimal("0.01"))), "product_cost": float(base["unit_cost"].quantize(Decimal("0.01"))),
            "cost": float(cost.quantize(Decimal("0.01"))), "margin": float(margin.quantize(Decimal("0.01"))),
            "margin_pct": float((margin / price * 100).quantize(Decimal("0.1"))) if price > 0 else None,
            "cost_basis": base["basis"], "cost_estimated": base["estimated"], "cost_note": base["note"],
            "recipe_unit_cost": float(base["recipe_unit_cost"].quantize(Decimal("0.01"))) if base["recipe_unit_cost"] is not None else None,
            "materials_available": available, "limiting_material": limiting,
        })
    return out


# ── Managing options ─────────────────────────────────────────────────────────

async def list_for_product(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> dict:
    await require_manufacturing(db, tenant_id)
    product = await _product(db, tenant_id, product_id)
    options = list((await db.execute(select(ManufacturingSaleOption).where(
        ManufacturingSaleOption.tenant_id == tenant_id, ManufacturingSaleOption.product_id == product_id))).scalars().all())
    return {"product_id": product.id, "product_name": product.name, "cost": await _cost_summary(db, tenant_id, product),
            "items": await _describe(db, tenant_id, product, options)}


async def _cost_summary(db: AsyncSession, tenant_id: uuid.UUID, product: Product) -> dict:
    base = await product_cost(db, tenant_id, product)
    return {"unit_cost": float(base["unit_cost"]), "basis": base["basis"], "estimated": base["estimated"], "note": base["note"],
            "recipe_unit_cost": float(base["recipe_unit_cost"]) if base["recipe_unit_cost"] is not None else None}


async def _audit(db: AsyncSession, user, action: str, option: ManufacturingSaleOption, summary: str, changes: dict | None = None) -> None:
    from app.modules.audit.service import record_audit
    await record_audit(db, tenant_id=user.tenant_id, actor_user_id=user.id, actor_name=getattr(user, "full_name", None), action=action,
                       entity_type="manufacturing_sale_option", entity_id=str(option.id), summary=summary, changes=changes)


def _snapshot(option: ManufacturingSaleOption) -> dict:
    return {"name": option.name, "kind": option.kind, "price": str(option.price), "is_active": option.is_active,
            "materials": [{"material_id": str(m.material_id), "quantity": str(m.quantity), "comes_back": m.comes_back} for m in option.materials]}


async def create_option(db: AsyncSession, user, product_id: uuid.UUID, data: dict) -> dict:
    tenant_id = user.tenant_id
    await require_manufacturing(db, tenant_id)
    product = await _product(db, tenant_id, product_id)
    fields = _clean(data, partial=False)
    if await _name_taken(db, tenant_id, product.id, fields["name"], None):
        raise ValidationError(f"'{product.name}' already has a sale option named '{fields['name']}'")
    materials = await _check_materials(db, tenant_id, product, list(data.get("materials") or []))
    if "sort_order" not in fields:
        fields["sort_order"] = int((await db.execute(select(func.count(ManufacturingSaleOption.id)).where(
            ManufacturingSaleOption.tenant_id == tenant_id, ManufacturingSaleOption.product_id == product.id))).scalar_one())
    option = ManufacturingSaleOption(id=uuid.uuid4(), tenant_id=tenant_id, product_id=product.id, **fields)
    option.materials = [ManufacturingSaleOptionMaterial(id=uuid.uuid4(), tenant_id=tenant_id, material_id=m.id, quantity=q, comes_back=back) for m, q, back in materials]
    db.add(option)
    await db.flush()
    await _audit(db, user, "manufacturing.sale_option.create", option, f"Added sale option '{option.name}' to {product.name}",
                 {"after": _snapshot(option)})
    await db.commit()
    return await list_for_product(db, tenant_id, product.id)


async def update_option(db: AsyncSession, user, option_id: uuid.UUID, data: dict) -> dict:
    """Changes apply to sales from now on: past sales keep their own snapshot."""
    tenant_id = user.tenant_id
    await require_manufacturing(db, tenant_id)
    option = await _option(db, tenant_id, option_id)
    product = await _product(db, tenant_id, option.product_id)
    before = _snapshot(option)
    fields = _clean(data, partial=True)
    name = fields.get("name", option.name)
    if (fields.get("is_active", option.is_active)) and await _name_taken(db, tenant_id, product.id, name, option.id):
        raise ValidationError(f"'{product.name}' already has a sale option named '{name}'")
    for key, value in fields.items():
        setattr(option, key, value)
    if "materials" in data:
        materials = await _check_materials(db, tenant_id, product, list(data.get("materials") or []))
        option.materials.clear()
        await db.flush()
        option.materials.extend(ManufacturingSaleOptionMaterial(id=uuid.uuid4(), tenant_id=tenant_id, material_id=m.id, quantity=q, comes_back=back) for m, q, back in materials)
    await db.flush()
    await _audit(db, user, "manufacturing.sale_option.update", option, f"Changed sale option '{option.name}' of {product.name}",
                 {"before": before, "after": _snapshot(option)})
    await db.commit()
    return await list_for_product(db, tenant_id, product.id)


async def delete_option(db: AsyncSession, user, option_id: uuid.UUID) -> dict:
    """Never sold: deleted. Sold before: archived (its sales keep their snapshot), so it can be switched back on."""
    from app.modules.sales.models.order_item import OrderItem
    tenant_id = user.tenant_id
    await require_manufacturing(db, tenant_id)
    option = await _option(db, tenant_id, option_id)
    product_id = option.product_id
    sold = (await db.execute(select(OrderItem.id).where(OrderItem.sale_option_id == option.id).limit(1))).first() is not None
    if sold:
        option.is_active = False
        outcome = "archived"
    else:
        await db.delete(option)
        outcome = "deleted"
    await db.flush()
    await _audit(db, user, f"manufacturing.sale_option.{'archive' if sold else 'delete'}", option,
                 f"{'Archived' if sold else 'Deleted'} sale option '{option.name}'", {"before": _snapshot(option) if sold else None})
    await db.commit()
    result = await list_for_product(db, tenant_id, product_id)
    result["outcome"] = outcome
    return result


# ── The till ─────────────────────────────────────────────────────────────────

async def for_till(db: AsyncSession, tenant_id: uuid.UUID, warehouse_id: uuid.UUID | None) -> list[dict]:
    """Every product with active sale options, with each option's price and how many its materials allow in this warehouse.
    Empty for a business without Manufacturing (the till then works exactly as before)."""
    if not await manufacturing_on(db, tenant_id):
        return []
    options = list((await db.execute(select(ManufacturingSaleOption).where(
        ManufacturingSaleOption.tenant_id == tenant_id, ManufacturingSaleOption.is_active.is_(True)))).scalars().all())
    by_product: dict[uuid.UUID, list] = {}
    for o in options:
        by_product.setdefault(o.product_id, []).append(o)
    products = {p.id: p for p in (await db.execute(select(Product).where(Product.id.in_(by_product), Product.is_active.is_(True)))).scalars().all()} \
        if by_product else {}
    out = []
    for pid, opts in by_product.items():
        product = products.get(pid)
        if product is None:
            continue
        rows = await _describe(db, tenant_id, product, opts, warehouse_id)
        out.append({"product_id": pid, "product_name": product.name,
                    "options": [{k: r[k] for k in ("id", "name", "kind", "kind_label", "price", "cost", "materials_available", "limiting_material")}
                                for r in rows]})
    return out


# ── Selling ──────────────────────────────────────────────────────────────────

async def for_lines(db: AsyncSession, tenant_id: uuid.UUID, lines) -> dict[uuid.UUID, ManufacturingSaleOption]:
    """The options named on these sale lines, checked: Manufacturing on, the option this business's, active, and for the line's product
    (loose units, no variant, no package). Lines without an option are not touched."""
    wanted = {getattr(i, "sale_option_id", None) for i in lines} - {None}
    if not wanted:
        return {}
    await require_manufacturing(db, tenant_id)
    found = {o.id: o for o in (await db.execute(select(ManufacturingSaleOption).where(
        ManufacturingSaleOption.tenant_id == tenant_id, ManufacturingSaleOption.id.in_(wanted)))).scalars().all()}
    for line in lines:
        option_id = getattr(line, "sale_option_id", None)
        if option_id is None:
            continue
        option = found.get(option_id)
        name = getattr(line, "product_name", "") or "This item"
        if option is None:
            raise ValidationError(f"{name}: its sale option was not found in this business")
        if not option.is_active:
            raise ValidationError(f"{name}: the sale option '{option.name}' is switched off. Choose another option.")
        if getattr(line, "product_id", None) != option.product_id or getattr(line, "variant_id", None):
            raise ValidationError(f"{name}: '{option.name}' is a sale option of another product")
        if getattr(line, "packaging_id", None):
            raise ValidationError(f"{name}: a sale option is sold by the unit, not by the package")
    return found


async def lock_materials(db: AsyncSession, tenant_id: uuid.UUID, option_ids) -> None:
    """Lock the materials of the options being sold (two tills can't both sell the last jerrycan)."""
    from app.modules.inventory.repository.product import ProductRepository
    ids = [o for o in option_ids if o]
    if not ids:
        return
    materials = set((await db.execute(select(ManufacturingSaleOptionMaterial.material_id).where(  # taken and received alike
        ManufacturingSaleOptionMaterial.tenant_id == tenant_id, ManufacturingSaleOptionMaterial.option_id.in_(ids)))).scalars().all())
    if materials:
        await ProductRepository(db).lock_stock(tenant_id, materials, set())


async def issue(db: AsyncSession, tenant_id: uuid.UUID, item, quantity: float, order, stock, made_at_sale: bool) -> Decimal:
    """Take the option's materials for `quantity` units of this sale line (after the product itself was taken), snapshot them on the line and
    add their cost to its cost_at_sale. What comes back (the customer's empty container in an exchange) is received into the same warehouse
    at its own cost and counts against the cost. Returns the net (credited to Raw Materials 1210 when above 0, debited to it when below).
    The option as it is now applies."""
    from app.core.stock_context import set_reason
    from app.modules.manufacturing.service.at_sale import RETURNED, Need, take
    option = await _option(db, tenant_id, item.sale_option_id)
    qty = _d(quantity)
    needs, back = [], []
    for m in option.materials:
        product = await db.get(Product, m.material_id)
        if product is None or product.tenant_id != tenant_id:
            raise ValidationError(f"A material of the sale option '{option.name}' is no longer in this business. Update the option.")
        (back if m.comes_back else needs).append(Need(product, _d(m.quantity)))
    label = f"{item.product_name} ({option.name})"
    snap = [{"product_id": str(n.product.id), "name": n.product.name, "quantity": str(n.per_unit), "unit_cost": str(_d(n.product.cost))} for n in needs]
    cost = await take(db, needs, qty, item, order, stock, label, reference_type=OPTION_REF) if needs else ZERO
    for n in back:
        unit = _d(n.product.cost)
        set_reason(RETURNED, reference_type=OPTION_REF, reference_id=item.id, reference_number=getattr(order, "order_number", None),
                   note=f"Received in exchange: {label}", warehouse_id=getattr(stock, "warehouse_id", None))
        n.product.stock = _d(n.product.stock) + n.per_unit * qty
        await db.flush()
        cost -= n.per_unit * qty * unit
        snap.append({"product_id": str(n.product.id), "name": n.product.name, "quantity": str(n.per_unit), "unit_cost": str(unit), "comes_back": True})
    per_unit = (cost / qty) if qty else ZERO
    item.sale_option_name, item.sale_option_kind = option.name, option.kind
    item.sale_option_materials = {"made_at_sale": made_at_sale, "price": str(option.price), "returned": "0", "materials": snap}
    item.materials_cost_at_sale = per_unit.quantize(Decimal("0.01"))
    item.cost_at_sale = float(_d(item.cost_at_sale) + per_unit)
    return cost


def restocks_product(item) -> bool:
    """A sale line whose product itself left stock (made ahead) as well as its option's materials."""
    snap = getattr(item, "sale_option_materials", None) or {}
    return getattr(item, "sale_option_id", None) is not None and not snap.get("made_at_sale", False)


async def put_back(db: AsyncSession, tenant_id: uuid.UUID, item, units, note: str, warehouse_id: uuid.UUID | None = None,
                   reference_number: str | None = None) -> None:
    """Put back the option's materials for `units` of this sale line (a void or correction: all of it; a return: what came back), from the
    line's own snapshot, never more than the line took. The product itself is put back by the caller as for any line."""
    from app.core.stock_context import set_reason
    from app.modules.manufacturing.service.at_sale import RETURNED, USED
    snap = dict(getattr(item, "sale_option_materials", None) or {})
    if not snap.get("materials"):
        return
    returned = _d(snap.get("returned"))
    units = min(_d(units), _d(item.quantity) - returned)
    if units <= 0:
        return
    for m in snap["materials"]:
        product = await db.get(Product, uuid.UUID(m["product_id"]))
        if product is None or product.tenant_id != tenant_id:
            continue
        if m.get("comes_back"):  # the exchanged empty container goes back to the customer with the full one
            set_reason(USED, reference_type=OPTION_REF, reference_id=item.id, reference_number=reference_number,
                       note=f"{note} (exchanged container given back)", warehouse_id=warehouse_id)
            product.stock = _d(product.stock) - _d(m["quantity"]) * units
        else:
            set_reason(RETURNED, reference_type=OPTION_REF, reference_id=item.id, reference_number=reference_number, note=note, warehouse_id=warehouse_id)
            product.stock = _d(product.stock) + _d(m["quantity"]) * units
        await db.flush()
    snap["returned"] = str(returned + units)
    item.sale_option_materials = snap  # a new dict, so the change is saved
    await db.flush()


def cost_split(item, quantity) -> tuple[Decimal, Decimal]:
    """(finished goods, raw materials) parts of `quantity` units of a line sold with an option, at the cost recorded when it was sold. The
    materials part is below 0 when an exchanged container came back worth more than what the option took."""
    qty = _d(quantity)
    total = qty * _d(item.cost_at_sale)
    materials = qty * _d(item.materials_cost_at_sale)
    if not restocks_product(item):  # the product was made when sold: all of it came from raw materials
        return ZERO, total
    return total - materials, materials
