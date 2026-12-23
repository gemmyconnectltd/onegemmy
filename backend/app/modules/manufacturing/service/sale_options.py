"""Sale options: one manufactured product sold several ways (e.g. 18.9 L water as a Refill, an Exchange, or with a New container).

- The product stays one product: its stock, cost, tax and recipe are untouched. An option adds its own price and the materials taken from
  the sale's warehouse with each unit sold.
- Refill and Exchange sell the contents only (water, chlorine, cap, seal, label): the full product never leaves stock and its cost is never
  used, so the sale costs exactly its contents (Dr COGS / Cr Raw Materials & Packaging 1210, as a product made when sold). In an Exchange the
  customer's empty comes back into Containers › Awaiting inspection (counted, never valued): accepted it goes back to the empties, rejected
  it is a bottle loss.
- New container: the product leaves stock as before (credited to Inventory 1200 at its cost), plus the option's materials (1210).
- Materials leave as "used_at_sale" movements linked to the sale line under their own reference. The line keeps a snapshot (option name and
  type, the materials and their cost), so later changes never rewrite a past sale.
- A material showing short refuses the sale, unless the business allows refills when stock shows short (Manufacturing › Settings): then
  the stock may go below zero and the line is flagged, and listed on the short-stock report.
- Manufacturing businesses Pesaa switched sale options on for only, checked on the server.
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
KIND_LABELS = {"refill": "Refill", "exchange": "Exchange", "new_container": "New container"}
# Sold as contents only: the full product never leaves stock, the sale costs only its materials.
CONTENTS_KINDS = ("refill", "exchange")
EXCHANGE_REASON = "Exchange (sale option)"  # container ledger rows written by an exchange sale
SHORT_SWITCH = "refills_allow_short"


def contents_only(item) -> bool:
    """A sale line sold as a Refill or an Exchange: only its contents left stock (never the full product)."""
    snap = getattr(item, "sale_option_materials", None) or {}
    return bool(snap.get("contents_only")) or (getattr(item, "sale_option_id", None) is not None
                                              and getattr(item, "sale_option_kind", None) in CONTENTS_KINDS and not snap)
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
        if row.get("comes_back"):
            raise ValidationError("An empty bottle no longer comes back on a material line: choose the Exchange type, and list only what goes "
                                  "into the bottle (water, chlorine, cap, seal, label). The customer's empty is then counted in Containers.")
        out.append((material, quantity, False))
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
            raise ValidationError("Choose Refill, Exchange or New container")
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
    """Per option: its materials' cost per unit sold, at each material's current (moving-average) cost. Lines saved earlier as "comes back"
    are no longer used (an Exchange counts the empty in Containers instead) and count for nothing."""
    ids = [o for o in option_ids if o]
    if not ids:
        return {}
    rows = (await db.execute(select(ManufacturingSaleOptionMaterial.option_id, ManufacturingSaleOptionMaterial.quantity, Product.cost,
                                    ManufacturingSaleOptionMaterial.comes_back)
                             .join(Product, Product.id == ManufacturingSaleOptionMaterial.material_id)
                             .where(ManufacturingSaleOptionMaterial.tenant_id == tenant_id, ManufacturingSaleOptionMaterial.option_id.in_(ids)))).all()
    out = dict.fromkeys(ids, ZERO)
    for option_id, quantity, cost, comes_back in rows:
        if not comes_back:
            out[option_id] = out.get(option_id, ZERO) + _d(quantity) * _d(cost)
    return out


async def contents_only_ids(db: AsyncSession, tenant_id: uuid.UUID, option_ids) -> set[uuid.UUID]:
    """Of these options, the Refills and Exchanges (sold as contents only: the product's own cost doesn't count)."""
    ids = [o for o in option_ids if o]
    if not ids:
        return set()
    return set((await db.execute(select(ManufacturingSaleOption.id).where(
        ManufacturingSaleOption.tenant_id == tenant_id, ManufacturingSaleOption.id.in_(ids),
        ManufacturingSaleOption.kind.in_(CONTENTS_KINDS)))).scalars().all())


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
            sign = 0 if m.comes_back else 1  # a line saved as "comes back" earlier is no longer used
            materials_cost += sign * unit * qty
            have = (on_hand.get((m.material_id, None), ZERO) if on_hand is not None else _d(p.stock if p is not None else 0))
            # How many units this material allows: what is on hand ÷ what each unit takes; the smallest is the option's limit.
            can = int(max(have, ZERO) / qty) if qty > 0 and not m.comes_back else None
            if can is not None and (available is None or can < available):
                available, limiting = can, p.name if p is not None else None
            rows.append({"id": m.id, "material_id": m.material_id, "name": p.name if p is not None else "", "sku": p.sku if p is not None else None,
                         "item_type": p.item_type if p is not None else None, "quantity": float(qty), "unit_cost": float(unit),
                         "cost": float((sign * unit * qty).quantize(Decimal("0.01"))), "on_hand": float(have), "comes_back": m.comes_back})
        contents = o.kind in CONTENTS_KINDS
        cost = materials_cost if contents else base["unit_cost"] + materials_cost
        price = _d(o.price)
        margin = price - cost
        out.append({
            "id": o.id, "product_id": o.product_id, "name": o.name, "kind": o.kind, "kind_label": KIND_LABELS.get(o.kind, o.kind),
            "price": float(price), "sort_order": o.sort_order, "is_active": o.is_active, "materials": rows,
            "materials_cost": float(materials_cost.quantize(Decimal("0.01"))), "contents_only": contents,
            "product_cost": 0.0 if contents else float(base["unit_cost"].quantize(Decimal("0.01"))),
            "cost": float(cost.quantize(Decimal("0.01"))), "margin": float(margin.quantize(Decimal("0.01"))),
            "margin_pct": float((margin / price * 100).quantize(Decimal("0.1"))) if price > 0 else None,
            "cost_basis": "contents" if contents else base["basis"], "cost_estimated": base["estimated"] and not contents, "cost_note": base["note"],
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


async def _container_type(db: AsyncSession, tenant_id: uuid.UUID, product_id) -> str:
    """The container an exchange swaps: the product's container type in its details (e.g. "18.9L Bottle"), else the product's name."""
    from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile
    asset = (await db.execute(select(ManufacturingSkuProfile.container_asset_type).where(
        ManufacturingSkuProfile.tenant_id == tenant_id, ManufacturingSkuProfile.product_id == product_id))).scalar_one_or_none()
    if asset and asset.strip():
        return asset.strip()[:60]
    product = await db.get(Product, product_id)
    return (product.name if product is not None else "Container")[:60]


async def _take(db: AsyncSession, tenant_id: uuid.UUID, needs, qty: Decimal, item, order, stock, label: str) -> tuple[Decimal, list[dict]]:
    """Take each material × `qty` from the sale's warehouse (or the business's stock without warehouses). Short: refused, naming the material
    and what is on hand, unless the business allows refills when stock shows short; then the stock may go below zero and the shortfall is
    returned so the line is flagged. Returns (cost at each material's moving-average cost, shortfalls)."""
    from app.core.stock_context import set_reason
    from app.modules.manufacturing.service.at_sale import USED
    from app.modules.manufacturing.service.settings import is_on
    warehouse_id = getattr(stock, "warehouse_id", None)
    in_warehouse = stock is not None and warehouse_id is not None
    allow_short: bool | None = None
    cost, short = ZERO, []
    for n in needs:
        need = n.per_unit * qty
        have = (stock.on_hand.get((n.product.id, None), ZERO) - stock.used.get((n.product.id, None), ZERO)) if in_warehouse else _d(n.product.stock)
        if have < need:
            if allow_short is None:
                allow_short = await is_on(db, tenant_id, SHORT_SWITCH)
            if not allow_short:
                u = getattr(n.product, "unit", None)
                unit = f" {(u.abbreviation or u.name).strip()}" if u is not None and (u.abbreviation or u.name) else ""
                can = int(max(have, ZERO) / n.per_unit) if n.per_unit > 0 else 0
                raise ValidationError(f"Not enough {n.product.name} — {float(max(have, ZERO)):g}{unit} on hand, {float(need):g}{unit} needed "
                                      f"for {float(qty):g} × {label} ({can} can be sold).")
            short.append({"product_id": str(n.product.id), "name": n.product.name, "needed": str(need), "on_hand": str(have), "short_by": str(need - have)})
        if in_warehouse:
            key = (n.product.id, None)
            stock.used[key] = stock.used.get(key, ZERO) + need  # counted even when short, so a second line sees it
        set_reason(USED, reference_type=OPTION_REF, reference_id=item.id, reference_number=getattr(order, "order_number", None),
                   note=f"Used at sale: {label}" + (" (sold short)" if short and short[-1]["product_id"] == str(n.product.id) else ""),
                   warehouse_id=warehouse_id)
        n.product.stock = _d(n.product.stock) - need
        await db.flush()
        cost += need * _d(n.product.cost)
    return cost, short


async def _exchange_in(db: AsyncSession, tenant_id: uuid.UUID, item, units: int, order) -> None:
    """An exchange: a full container went to the customer and their empty came back, waiting for inspection (accepted: back to the empties;
    rejected: a container loss). Counted in Containers, never valued in stock."""
    from app.modules.sales.models.container import ContainerLedgerEntry
    asset = await _container_type(db, tenant_id, item.product_id)
    common = {"tenant_id": tenant_id, "branch_id": getattr(order, "branch_id", None), "customer_id": getattr(order, "customer_id", None),
              "product_id": item.product_id, "asset_type": asset, "order_id": getattr(order, "id", None), "reason": EXCHANGE_REASON,
              "created_by": getattr(order, "user_id", None) or getattr(order, "created_by", None)}
    db.add_all([ContainerLedgerEntry(id=uuid.uuid4(), kind="supplied", quantity=units, status="approved", **common),
                ContainerLedgerEntry(id=uuid.uuid4(), kind="empty_returned", quantity=units, status="pending", **common)])
    await db.flush()


async def _exchange_back(db: AsyncSession, tenant_id: uuid.UUID, item, units: int) -> None:
    """Undo `units` of an exchange (a void, return or correction): the full container came back and the customer took their empty again.
    The ledger is never edited: opposite rows are added, as pending or graded as the empty is now."""
    from app.modules.sales.models.container import ContainerLedgerEntry
    E = ContainerLedgerEntry
    rows = (await db.execute(select(E).where(E.tenant_id == tenant_id, E.order_id == item.order_id, E.product_id == item.product_id,
                                             E.reason == EXCHANGE_REASON).order_by(E.created_at))).scalars().all()
    if not rows:
        return
    first = rows[0]
    common = {"tenant_id": tenant_id, "branch_id": first.branch_id, "customer_id": first.customer_id, "product_id": first.product_id,
              "asset_type": first.asset_type, "order_id": first.order_id, "reason": EXCHANGE_REASON}
    out = [ContainerLedgerEntry(id=uuid.uuid4(), kind="supplied", quantity=-units, status="approved", **common)]
    empty = next((r for r in rows if r.kind == "empty_returned" and r.quantity > 0), None)
    if empty is not None:
        out.append(ContainerLedgerEntry(id=uuid.uuid4(), kind="empty_returned", quantity=-units, status=empty.status, grade=empty.grade, **common))
    db.add_all(out)
    await db.flush()


async def issue(db: AsyncSession, tenant_id: uuid.UUID, item, quantity: float, order, stock, made_at_sale: bool) -> Decimal:
    """Take the option's materials for `quantity` units of this sale line, snapshot them on the line and add their cost to its cost_at_sale.
    Returns their cost (credited to Raw Materials & Packaging 1210). A Refill or an Exchange is its contents only: the caller never takes the
    product, so the line costs exactly these materials; an Exchange also counts the customer's empty in Containers. The option as it is now
    applies."""
    from app.modules.manufacturing.service.at_sale import Need
    option = await _option(db, tenant_id, item.sale_option_id)
    qty = _d(quantity)
    needs = []
    for m in option.materials:
        if m.comes_back:
            continue  # no longer used: an exchange counts the empty in Containers
        product = await db.get(Product, m.material_id)
        if product is None or product.tenant_id != tenant_id:
            raise ValidationError(f"A material of the sale option '{option.name}' is no longer in this business. Update the option.")
        needs.append(Need(product, _d(m.quantity)))
    label = f"{item.product_name} ({option.name})"
    contents = option.kind in CONTENTS_KINDS
    if contents:  # refills and exchanges follow the daily water check, like products made when sold
        from app.modules.manufacturing.service.at_sale import check_gate
        await check_gate(db, tenant_id, getattr(order, "branch_id", None))
    cost, short = await _take(db, tenant_id, needs, qty, item, order, stock, label) if needs else (ZERO, [])
    per_unit = (cost / qty) if qty else ZERO
    item.sale_option_name, item.sale_option_kind = option.name, option.kind
    snap = {"made_at_sale": made_at_sale, "contents_only": contents, "price": str(option.price), "returned": "0", "materials": [
        {"product_id": str(n.product.id), "name": n.product.name, "quantity": str(n.per_unit), "unit_cost": str(_d(n.product.cost))} for n in needs]}
    if short:
        snap["short"] = short
    item.sale_option_materials = snap
    item.materials_cost_at_sale = per_unit.quantize(Decimal("0.01"))
    item.cost_at_sale = float(per_unit if contents else _d(item.cost_at_sale) + per_unit)
    if option.kind == "exchange" and qty > 0:
        await _exchange_in(db, tenant_id, item, int(qty), order)
    return cost


def restocks_product(item) -> bool:
    """A sale line whose product itself left stock (a New container made ahead) as well as its option's materials."""
    snap = getattr(item, "sale_option_materials", None) or {}
    return getattr(item, "sale_option_id", None) is not None and not snap.get("made_at_sale", False) and not snap.get("contents_only", False)


async def put_back(db: AsyncSession, tenant_id: uuid.UUID, item, units, note: str, warehouse_id: uuid.UUID | None = None,
                   reference_number: str | None = None) -> bool:
    """Put back the option's materials for `units` of this sale line (a void or correction: all of it; a return: what came back), from the
    line's own snapshot, never more than the line took; an Exchange also gives the customer their empty again. Returns True when the line
    was contents only (a Refill or an Exchange): the product itself never left stock, so the caller must not put it back."""
    from app.core.stock_context import set_reason
    from app.modules.manufacturing.service.at_sale import RETURNED
    if getattr(item, "sale_option_id", None) is None:
        return False
    snap = dict(getattr(item, "sale_option_materials", None) or {})
    is_contents = bool(snap.get("contents_only"))
    returned = _d(snap.get("returned"))
    units = min(_d(units), _d(item.quantity) - returned)
    if units <= 0:
        return is_contents
    for m in snap.get("materials") or []:
        if m.get("comes_back"):
            continue
        product = await db.get(Product, uuid.UUID(m["product_id"]))
        if product is None or product.tenant_id != tenant_id:
            continue
        set_reason(RETURNED, reference_type=OPTION_REF, reference_id=item.id, reference_number=reference_number, note=note, warehouse_id=warehouse_id)
        product.stock = _d(product.stock) + _d(m["quantity"]) * units
        await db.flush()
    if getattr(item, "sale_option_kind", None) == "exchange":
        await _exchange_back(db, tenant_id, item, int(units))
    snap["returned"] = str(returned + units)
    item.sale_option_materials = snap  # a new dict, so the change is saved
    await db.flush()
    return is_contents


def cost_split(item, quantity) -> tuple[Decimal, Decimal]:
    """(finished goods, raw materials) parts of `quantity` units of a line sold with an option, at the cost recorded when it was sold."""
    qty = _d(quantity)
    total = qty * _d(item.cost_at_sale)
    materials = qty * _d(item.materials_cost_at_sale)
    if not restocks_product(item):  # made when sold, or a Refill / Exchange: all of it came from raw materials and packaging
        return ZERO, total
    return total - materials, materials


async def short_sales(db: AsyncSession, tenant_id: uuid.UUID, branches: list[uuid.UUID] | None = None, limit: int = 200) -> dict:
    """The short-stock report: refill and exchange lines sold while a material showed short (the business allowed it), and the materials whose
    stock is now below zero."""
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    stmt = (select(OrderItem, Order.order_number, Order.ordered_at, Order.status, Order.branch_id).join(Order, Order.id == OrderItem.order_id)
            .where(Order.tenant_id == tenant_id, OrderItem.sale_option_id.is_not(None))
            .order_by(Order.ordered_at.desc()).limit(2000))
    if branches is not None:
        stmt = stmt.where(Order.branch_id.in_(branches))
    lines = []
    for item, number, when, status, _branch in (await db.execute(stmt)).all():
        snap = item.sale_option_materials or {}
        if not snap.get("short"):
            continue
        lines.append({"order_id": item.order_id, "order_number": number, "ordered_at": when, "status": status, "product_name": item.product_name,
                      "option_name": item.sale_option_name, "quantity": float(item.quantity),
                      "short": [{"name": s["name"], "needed": float(s["needed"]), "on_hand": float(s["on_hand"]), "short_by": float(s["short_by"])}
                                for s in snap["short"]]})
        if len(lines) >= limit:
            break
    negative = (await db.execute(select(Product.id, Product.name, Product.sku, Product.stock).where(
        Product.tenant_id == tenant_id, Product.stock < 0).order_by(Product.stock))).all()
    return {"lines": lines, "negative_stock": [{"product_id": r[0], "name": r[1], "sku": r[2], "stock": float(r[3])} for r in negative]}
