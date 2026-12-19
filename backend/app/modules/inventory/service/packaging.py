"""Packaging: the packages a product is bought, sold and counted in, each converting to the product's base unit.

Rules, kept in one place for every caller (product form, Packaging & Units screen, POS, purchases, adjustments):
- Stock is only ever kept in the base unit. A package holds `units_per_package` base units: 1 Carton = 6 Pieces, 1 Bundle = 30 kg.
- Base quantity = package quantity × units per package. Lines keep the package, its size and its price as a snapshot.
- A package already used on a sale, purchase or adjustment keeps its size and unit: archive it and add a new one instead.
- Package prices are exact (1 Carton = RWF 5,700), never derived from a rounded unit price. With no package price, a package sells at
  its base units' price.
- The default purchase package is mirrored on the product (`purchase_unit_id`, `conversion_factor`) so older screens keep working.
"""
import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.inventory.models.packaging import ProductPackaging, StockAdjustment
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.unit import Unit

ZERO = Decimal(0)
CENT = Decimal("0.01")
PRICE_FIELDS = ("retail_price", "wholesale_price", "wholesale_min_qty")
SIZE_FIELDS = ("units_per_package", "unit_id")


def dec(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _plain(value: Decimal | None) -> str | None:
    return None if value is None else format(Decimal(value).normalize(), "f")


def can_price(user) -> bool:
    """Package prices are prices: the same permission as any other price change."""
    role = (getattr(user, "role", "") or "").lower()
    # Granted, not the everyone-may-edit baseline: changing prices is not for everyone.
    granted = getattr(user, "role_permissions_names", None)
    return bool(getattr(user, "is_superuser", False) or role in ("admin", "owner", "owner/ceo") or "pricing:update" in (granted if granted is not None else ()))


def to_dict(p: ProductPackaging, used: int = 0) -> dict:
    return {
        "id": p.id, "product_id": p.product_id, "unit_id": p.unit_id, "unit_name": p.unit.name if p.unit else None, "name": p.name,
        "units_per_package": float(p.units_per_package), "barcode": p.barcode,
        "retail_price": float(p.retail_price) if p.retail_price is not None else None,
        "wholesale_price": float(p.wholesale_price) if p.wholesale_price is not None else None,
        "wholesale_min_qty": float(p.wholesale_min_qty) if p.wholesale_min_qty is not None else None,
        "is_purchase_default": p.is_purchase_default, "can_sell": p.can_sell, "can_purchase": p.can_purchase, "is_active": p.is_active,
        "sort_order": p.sort_order, "used_on": used, "locked": used > 0,
    }


# ── Reading ────────────────────────────────────────────────────────────────────

async def packages_for(db: AsyncSession, tenant_id: uuid.UUID, product_ids: set[uuid.UUID] | list[uuid.UUID], *, active_only: bool = True) -> dict[uuid.UUID, list[ProductPackaging]]:
    if not product_ids:
        return {}
    stmt = select(ProductPackaging).where(ProductPackaging.tenant_id == tenant_id, ProductPackaging.product_id.in_(set(product_ids)))
    if active_only:
        stmt = stmt.where(ProductPackaging.is_active.is_(True))
    out: dict[uuid.UUID, list[ProductPackaging]] = {}
    for p in (await db.execute(stmt.order_by(ProductPackaging.units_per_package.desc(), ProductPackaging.name))).unique().scalars():
        out.setdefault(p.product_id, []).append(p)
    return out


async def usage(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, int]:
    """How many sale, purchase and adjustment lines used each package (those freeze its size)."""
    if not ids:
        return {}
    from app.modules.procurement.models.purchase_item import PurchaseItem
    from app.modules.sales.models.order_item import OrderItem
    counts: dict[uuid.UUID, int] = dict.fromkeys(ids, 0)
    for col in (OrderItem.packaging_id, PurchaseItem.packaging_id, StockAdjustment.packaging_id):
        for pid, n in (await db.execute(select(col, func.count()).where(col.in_(ids)).group_by(col))).all():
            counts[pid] = counts.get(pid, 0) + n
    return counts


async def _product(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, lock: bool = False) -> Product:
    stmt = select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id)
    if lock:
        stmt = stmt.with_for_update(of=Product)
    product = (await db.execute(stmt)).unique().scalar_one_or_none()
    if product is None:
        raise NotFoundError("Product not found")
    return product


async def list_for_product(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, include_archived: bool = False) -> dict:
    product = await _product(db, tenant_id, product_id)
    rows = (await packages_for(db, tenant_id, [product_id], active_only=not include_archived)).get(product_id, [])
    used = await usage(db, {p.id for p in rows})
    return {"product_id": product.id, "product_name": product.name, "base_unit": product.unit.name if product.unit else None,
            "base_unit_id": product.unit_id, "price": float(product.price or 0), "cost": float(product.cost or 0),
            "wholesale_price": float(product.wholesale_price) if product.wholesale_price is not None else None,
            "stock": float(product.stock or 0), "stock_display": describe(product.stock, rows, product.unit.name if product.unit else None),
            "packages": [to_dict(p, used.get(p.id, 0)) for p in rows]}


async def overview(db: AsyncSession, tenant_id: uuid.UUID, *, search: str | None, offset: int, limit: int, only_packaged: bool = False) -> tuple[list[dict], int]:
    """Packaging & Units screen: every product with its base unit and packages."""
    stmt = select(Product).where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(Product.name.ilike(like) | Product.sku.ilike(like) | Product.barcode.ilike(like))
    if only_packaged:
        stmt = stmt.where(Product.id.in_(select(ProductPackaging.product_id).where(ProductPackaging.tenant_id == tenant_id, ProductPackaging.is_active.is_(True))))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    products = (await db.execute(stmt.order_by(Product.name, Product.id).offset(offset).limit(limit))).unique().scalars().all()
    packs = await packages_for(db, tenant_id, [p.id for p in products])
    used = await usage(db, {x.id for rows in packs.values() for x in rows})
    rows = []
    for p in products:
        mine = packs.get(p.id, [])
        unit = p.unit.name if p.unit else None
        rows.append({"product_id": p.id, "name": p.name, "sku": p.sku, "image_url": p.image_url, "base_unit": unit, "base_unit_id": p.unit_id,
                     "price": float(p.price or 0), "stock": float(p.stock or 0), "stock_display": describe(p.stock, mine, unit),
                     "packages": [to_dict(x, used.get(x.id, 0)) for x in mine]})
    return rows, total


def describe(quantity, packages: list[ProductPackaging] | list[dict], base_unit: str | None) -> str:
    """A base quantity as packages and loose units, largest package first, never losing the remainder:
    16 pieces with Carton = 6 → "2 Carton + 4 Piece". Only packages that hold more than one base unit split the quantity."""
    qty = dec(quantity)
    unit = base_unit or "unit"
    if qty <= 0:
        return f"{_plain(qty)} {unit}"
    sizes = []
    for p in packages:
        size = dec(p["units_per_package"] if isinstance(p, dict) else p.units_per_package)
        name = p["name"] if isinstance(p, dict) else p.name
        if size > 1 and (p.get("is_active", True) if isinstance(p, dict) else p.is_active):
            sizes.append((size, name))
    sizes.sort(key=lambda s: s[0], reverse=True)
    parts, left = [], qty
    for size, name in sizes:
        whole = (left / size).to_integral_value(rounding="ROUND_FLOOR")
        if whole > 0:
            parts.append(f"{_plain(whole)} {name}")
            left -= whole * size
    if left > 0 or not parts:
        parts.append(f"{_plain(left)} {unit}")
    return " + ".join(parts)


# ── Changing ───────────────────────────────────────────────────────────────────

async def _validate(db: AsyncSession, tenant_id: uuid.UUID, product: Product, values: dict, current: ProductPackaging | None) -> None:
    name = (values.get("name") or "").strip()
    if not name:
        raise ValidationError("Give the package a name, e.g. Carton")
    size = dec(values.get("units_per_package"))
    if size <= 0:
        raise ValidationError("Units per package must be greater than zero")
    if size != size.quantize(Decimal("0.001")):
        raise ValidationError("Units per package can have at most 3 decimal places")
    if size == 1 and (values.get("unit_id") in (None, product.unit_id)):
        raise ValidationError("A package of 1 is the base unit itself. Give the number of base units it holds, e.g. 6")
    if product.tracks_serials:
        raise ValidationError("A serial-numbered product is counted one by one, so it can't be packed")
    if product.has_variants:
        raise ValidationError("Packages are set on products without variants for now")
    if values.get("unit_id"):
        unit = (await db.execute(select(Unit).where(Unit.id == values["unit_id"], Unit.tenant_id == tenant_id))).scalar_one_or_none()
        if unit is None:
            raise ValidationError("That unit was not found in this business")
        if unit.id == product.unit_id:
            raise ValidationError("The package unit must differ from the product's base unit")
    for field, label in (("retail_price", "retail price"), ("wholesale_price", "wholesale price")):
        if values.get(field) is not None:
            price = dec(values[field])
            if price < 0:
                raise ValidationError(f"The package {label} can't be negative")
            if price != price.quantize(CENT):
                raise ValidationError(f"The package {label} can have at most 2 decimal places")
    if values.get("wholesale_min_qty") is not None and dec(values["wholesale_min_qty"]) <= 0:
        raise ValidationError("The wholesale minimum must be greater than zero")
    clash = select(ProductPackaging.id).where(ProductPackaging.product_id == product.id, ProductPackaging.is_active.is_(True),
                                              func.lower(func.btrim(ProductPackaging.name)) == name.lower())
    if current is not None:
        clash = clash.where(ProductPackaging.id != current.id)
    if (await db.execute(clash)).first():
        raise ConflictError(f"{product.name} already has a package called {name}")
    barcode = (values.get("barcode") or "").strip() or None
    if barcode:
        taken = select(ProductPackaging.id).where(ProductPackaging.tenant_id == tenant_id, ProductPackaging.is_active.is_(True), ProductPackaging.barcode == barcode)
        if current is not None:
            taken = taken.where(ProductPackaging.id != current.id)
        on_product = select(Product.id).where(Product.tenant_id == tenant_id, Product.barcode == barcode)
        if (await db.execute(taken)).first() or (await db.execute(on_product)).first():
            raise ConflictError(f"The barcode {barcode} is already used by another product or package")


def _clean(values: dict) -> dict:
    out = dict(values)
    out["name"] = (out.get("name") or "").strip()
    out["barcode"] = (out.get("barcode") or "").strip() or None
    return out


async def sync_product(db: AsyncSession, product: Product) -> None:
    """Mirror the default purchase package on the product, so purchase orders and older screens receive in it."""
    default = (await db.execute(select(ProductPackaging).where(ProductPackaging.product_id == product.id, ProductPackaging.is_active.is_(True),
                                                                ProductPackaging.is_purchase_default.is_(True)))).unique().scalar_one_or_none()
    if default is None:
        product.conversion_factor, product.purchase_unit_id = Decimal(1), None
        return
    product.conversion_factor, product.purchase_unit_id = default.units_per_package, default.unit_id


async def _make_only_default(db: AsyncSession, product_id: uuid.UUID, keep: uuid.UUID) -> None:
    for other in (await db.execute(select(ProductPackaging).where(ProductPackaging.product_id == product_id, ProductPackaging.id != keep,
                                                                   ProductPackaging.is_purchase_default.is_(True)))).unique().scalars():
        other.is_purchase_default = False


async def create(db: AsyncSession, tenant_id: uuid.UUID, user, product_id: uuid.UUID, values: dict, *, commit: bool = True) -> dict:
    product = await _product(db, tenant_id, product_id, lock=True)
    values = _clean(values)
    if any(values.get(f) is not None for f in ("retail_price", "wholesale_price")) and not can_price(user):
        raise ForbiddenError("Setting package prices needs the pricing permission (pricing:update)")
    await _validate(db, tenant_id, product, values, None)
    count = (await db.execute(select(func.count()).where(ProductPackaging.product_id == product.id, ProductPackaging.is_active.is_(True)))).scalar_one()
    pack = ProductPackaging(tenant_id=tenant_id, product_id=product.id, unit_id=values.get("unit_id"), name=values["name"],
                            units_per_package=dec(values["units_per_package"]), barcode=values["barcode"],
                            retail_price=values.get("retail_price"), wholesale_price=values.get("wholesale_price"),
                            wholesale_min_qty=values.get("wholesale_min_qty"), can_sell=values.get("can_sell", True),
                            can_purchase=values.get("can_purchase", True), sort_order=count + 1,
                            is_purchase_default=bool(values.get("is_purchase_default")) or count == 0)
    db.add(pack)
    await db.flush()
    if pack.is_purchase_default:
        await _make_only_default(db, product.id, pack.id)
    await sync_product(db, product)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="product.packaging.create", entity_type="product",
                       entity_id=str(product.id), summary=f"{product.name}: package {pack.name} = {_plain(pack.units_per_package)} added",
                       changes={"package": values | {"units_per_package": str(values["units_per_package"])}})
    if commit:
        await db.commit()
    return await list_for_product(db, tenant_id, product.id)


async def _get(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, packaging_id: uuid.UUID) -> ProductPackaging:
    pack = (await db.execute(select(ProductPackaging).where(ProductPackaging.id == packaging_id, ProductPackaging.tenant_id == tenant_id,
                                                             ProductPackaging.product_id == product_id).with_for_update(of=ProductPackaging))).unique().scalar_one_or_none()
    if pack is None:
        raise NotFoundError("Package not found")
    return pack


async def update(db: AsyncSession, tenant_id: uuid.UUID, user, product_id: uuid.UUID, packaging_id: uuid.UUID, changes: dict) -> dict:
    product = await _product(db, tenant_id, product_id, lock=True)
    pack = await _get(db, tenant_id, product_id, packaging_id)
    if not pack.is_active:
        raise ConflictError("This package is archived. Restore it first")
    before = to_dict(pack)
    merged = _clean({**{k: getattr(pack, k) for k in ("name", "unit_id", "units_per_package", "barcode", *PRICE_FIELDS, "can_sell", "can_purchase", "is_purchase_default")}, **changes})
    if any(f in changes and dec(changes[f]) != dec(getattr(pack, f)) for f in ("retail_price", "wholesale_price")
           if changes.get(f) is not None or getattr(pack, f) is not None) and not can_price(user):
        raise ForbiddenError("Changing package prices needs the pricing permission (pricing:update)")
    size_changed = dec(merged["units_per_package"]) != dec(pack.units_per_package) or merged.get("unit_id") != pack.unit_id
    if size_changed and (await usage(db, {pack.id})).get(pack.id):
        raise ConflictError(f"{pack.name} is already used on past sales, purchases or adjustments, so its size can't change. "
                            "Archive it and add a new package with the new size")
    await _validate(db, tenant_id, product, merged, pack)
    for field in ("name", "unit_id", "barcode", *PRICE_FIELDS, "can_sell", "can_purchase"):
        setattr(pack, field, merged.get(field))
    pack.units_per_package = dec(merged["units_per_package"])
    if merged.get("is_purchase_default"):
        pack.is_purchase_default = True
        await _make_only_default(db, product.id, pack.id)
    elif "is_purchase_default" in changes:
        pack.is_purchase_default = False
    await db.flush()
    await sync_product(db, product)
    after = to_dict(pack)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="product.packaging.update", entity_type="product",
                       entity_id=str(product.id), summary=f"{product.name}: package {pack.name} changed",
                       changes={k: {"from": before[k], "to": after[k]} for k in after if before[k] != after[k] and k not in ("used_on", "locked")})
    await db.commit()
    return await list_for_product(db, tenant_id, product.id)


async def set_active(db: AsyncSession, tenant_id: uuid.UUID, user, product_id: uuid.UUID, packaging_id: uuid.UUID, active: bool) -> dict:
    product = await _product(db, tenant_id, product_id, lock=True)
    pack = await _get(db, tenant_id, product_id, packaging_id)
    if pack.is_active == active:
        return await list_for_product(db, tenant_id, product.id, include_archived=True)
    if active:
        await _validate(db, tenant_id, product, _clean({k: getattr(pack, k) for k in ("name", "unit_id", "units_per_package", "barcode", *PRICE_FIELDS)}), pack)
    pack.is_active = active
    if not active and pack.is_purchase_default:
        pack.is_purchase_default = False
    await db.flush()
    await sync_product(db, product)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name,
                       action="product.packaging.restore" if active else "product.packaging.archive", entity_type="product", entity_id=str(product.id),
                       summary=f"{product.name}: package {pack.name} {'restored' if active else 'archived'}")
    await db.commit()
    return await list_for_product(db, tenant_id, product.id, include_archived=True)


async def delete(db: AsyncSession, tenant_id: uuid.UUID, user, product_id: uuid.UUID, packaging_id: uuid.UUID) -> dict:
    """Delete a package. One never used (no sale, purchase or stock adjustment line, no recipe line) is removed with its prices.
    One already used is archived instead, so the records that used it keep their size and price. Says which happened."""
    from app.modules.manufacturing.models.bom import BillOfMaterialItem
    product = await _product(db, tenant_id, product_id, lock=True)
    pack = await _get(db, tenant_id, product_id, packaging_id)
    used = (await usage(db, {pack.id})).get(pack.id, 0)
    used += (await db.execute(select(func.count()).select_from(BillOfMaterialItem).where(BillOfMaterialItem.packaging_id == pack.id))).scalar_one()
    name = pack.name
    if used:
        result = await set_active(db, tenant_id, user, product_id, packaging_id, False) if pack.is_active else await list_for_product(db, tenant_id, product.id, include_archived=True)
        return {**result, "outcome": "archived", "used": used}
    await db.delete(pack)
    await db.flush()
    await sync_product(db, product)
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name, action="product.packaging.delete",
                       entity_type="product", entity_id=str(product.id), summary=f"{product.name}: package {name} deleted")
    await db.commit()
    return {**await list_for_product(db, tenant_id, product.id, include_archived=True), "outcome": "deleted", "used": 0}


async def sync_from_product_form(db: AsyncSession, tenant_id: uuid.UUID, user, product: Product) -> None:
    """The product form still edits one package (purchase unit + units per package). Keep the packaging list in step: the default
    package takes the new size, or, when that package is already used on past lines, is archived and replaced, so history stays."""
    factor = dec(product.conversion_factor or 1)
    default = (await db.execute(select(ProductPackaging).where(ProductPackaging.product_id == product.id, ProductPackaging.is_active.is_(True),
                                                                ProductPackaging.is_purchase_default.is_(True)))).unique().scalar_one_or_none()
    if factor == 1:
        if default is not None:
            default.is_purchase_default = False  # no default package any more; the package itself stays for selling
        return
    if default is not None and dec(default.units_per_package) == factor and default.unit_id == product.purchase_unit_id:
        return
    unit = await db.get(Unit, product.purchase_unit_id) if product.purchase_unit_id else None
    name = (unit.name if unit else "Package").strip() or "Package"
    if default is not None and not (await usage(db, {default.id})).get(default.id):
        default.units_per_package, default.unit_id, default.name = factor, product.purchase_unit_id, name
        return
    if default is not None:
        default.is_active, default.is_purchase_default = False, False
        await db.flush()
    same = (await db.execute(select(ProductPackaging).where(ProductPackaging.product_id == product.id, ProductPackaging.is_active.is_(True),
                                                             func.lower(func.btrim(ProductPackaging.name)) == name.lower()))).unique().scalar_one_or_none()
    if same is not None:
        if dec(same.units_per_package) != factor and (await usage(db, {same.id})).get(same.id):
            same.is_active = False
            await db.flush()
        else:
            same.units_per_package, same.unit_id, same.is_purchase_default = factor, product.purchase_unit_id, True
            return
    db.add(ProductPackaging(tenant_id=tenant_id, product_id=product.id, unit_id=product.purchase_unit_id, name=name, units_per_package=factor,
                            wholesale_price=product.wholesale_price, wholesale_min_qty=product.wholesale_min_qty, is_purchase_default=True, sort_order=1))
    await db.flush()


# ── Using a package on a line ──────────────────────────────────────────────────

async def resolve(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, packaging_id: uuid.UUID, *, purpose: str) -> ProductPackaging:
    pack = (await db.execute(select(ProductPackaging).where(ProductPackaging.id == packaging_id, ProductPackaging.tenant_id == tenant_id,
                                                             ProductPackaging.product_id == product_id))).unique().scalar_one_or_none()
    if pack is None:
        raise ValidationError("That package doesn't belong to this product")
    if not pack.is_active:
        raise ValidationError(f"The package {pack.name} is archived")
    if purpose == "sale" and not pack.can_sell:
        raise ValidationError(f"{pack.name} is not sold as a package")
    if purpose == "purchase" and not pack.can_purchase:
        raise ValidationError(f"{pack.name} is not bought as a package")
    return pack


def package_price(pack: ProductPackaging, channel: str, unit_price: Decimal) -> tuple[Decimal, bool]:
    """The exact price of one package: its own price for the channel when set, else its base units at the base-unit price.
    Returns (price, explicit)."""
    own = pack.wholesale_price if channel == "wholesale" else pack.retail_price
    if own is not None:
        return dec(own), True
    return (dec(unit_price) * dec(pack.units_per_package)).quantize(CENT, rounding=ROUND_HALF_UP), False
