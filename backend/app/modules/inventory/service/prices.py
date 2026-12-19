"""Selling prices (inventory_prices): kept in step with the product, variant, package and branch-setting columns, written for
branch package prices, read by the one resolver (sales/service/unit_price.py), and audited.

How rows come to be:
- The business default prices and a branch's loose-unit prices mirror existing columns (Product.price / wholesale_price,
  ProductVariant.*, ProductPackaging.retail_price / wholesale_price, ProductBranchSetting.* and VariantBranchSetting.*). A
  listener on every flush brings the rows in step with those columns, so every existing screen and import keeps working and
  the resolver always sees the same prices.
- A branch price for a package has no column: set_price() writes it here directly.
Every amount that changes writes an InventoryPriceChange row (who, when, branch, old, new).

Legacy rule kept: with a package size (Product.conversion_factor ≠ 1) the product's own wholesale price is per package (it lives
on that package), so the loose unit gets no wholesale row from it.
"""
from __future__ import annotations

import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, event, inspect, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core import stock_context
from app.core.currency import decimal_places
from app.core.exceptions import ForbiddenError, ValidationError
from app.modules.inventory.models.branch_setting import ProductBranchSetting, VariantBranchSetting
from app.modules.inventory.models.packaging import ProductPackaging
from app.modules.inventory.models.price import PRICE_MODES, InventoryPrice, InventoryPriceChange
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.variant import ProductVariant

Key = tuple  # (product_id, variant_id, packaging_id, branch_id, mode)


def places_for(currency: str | None) -> int:
    try:
        return decimal_places(currency or "RWF")
    except Exception:  # noqa: BLE001 - an unknown code keeps two decimals, as the columns do
        return 2


def to_minor(value, places: int) -> int | None:
    if value is None:
        return None
    return int((Decimal(str(value)) * (Decimal(10) ** places)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def from_minor(amount: int | None, places: int) -> Decimal | None:
    return None if amount is None else (Decimal(amount) / (Decimal(10) ** places)).quantize(Decimal(1).scaleb(-places))


# ── what the columns say ─────────────────────────────────────────────────────────────────────────────────────────────────
def _loose_wholesale_allowed(conn, product_id) -> bool:
    factor = conn.execute(select(Product.conversion_factor).where(Product.id == product_id)).scalar()
    return Decimal(str(factor or 1)) == 1


def _product_min(conn, product_id):
    return conn.execute(select(Product.wholesale_min_qty).where(Product.id == product_id)).scalar()


def wanted_rows(conn, obj, deleted: bool = False) -> list[tuple[Key, object, object]]:
    """[(key, price value or None, wholesale minimum)] the object's columns ask for. None = no row."""
    if isinstance(obj, Product):
        loose = Decimal(str(obj.conversion_factor or 1)) == 1
        return [((obj.id, None, None, None, "retail"), None if deleted else obj.price, None),
                ((obj.id, None, None, None, "wholesale"), None if deleted or not loose else obj.wholesale_price, obj.wholesale_min_qty)]
    if isinstance(obj, ProductVariant):
        loose = _loose_wholesale_allowed(conn, obj.product_id)
        return [((obj.product_id, obj.id, None, None, "retail"), None if deleted else obj.price, None),
                ((obj.product_id, obj.id, None, None, "wholesale"), None if deleted or not loose else obj.wholesale_price, obj.wholesale_min_qty)]
    if isinstance(obj, ProductPackaging):
        return [((obj.product_id, None, obj.id, None, "retail"), None if deleted else obj.retail_price, None),
                ((obj.product_id, None, obj.id, None, "wholesale"), None if deleted else obj.wholesale_price, obj.wholesale_min_qty)]
    if isinstance(obj, ProductBranchSetting):
        loose = _loose_wholesale_allowed(conn, obj.product_id)
        return [((obj.product_id, None, None, obj.branch_id, "retail"), None if deleted else obj.price, None),
                ((obj.product_id, None, None, obj.branch_id, "wholesale"), None if deleted or not loose else obj.wholesale_price,
                 _product_min(conn, obj.product_id))]
    if isinstance(obj, VariantBranchSetting):
        loose = _loose_wholesale_allowed(conn, obj.product_id)
        return [((obj.product_id, obj.variant_id, None, obj.branch_id, "retail"), None if deleted else obj.price, None),
                ((obj.product_id, obj.variant_id, None, obj.branch_id, "wholesale"), None if deleted or not loose else obj.wholesale_price, None)]
    return []


_TRACKED = (Product, ProductVariant, ProductPackaging, ProductBranchSetting, VariantBranchSetting)
_PRICE_FIELDS = {"price", "wholesale_price", "wholesale_min_qty", "retail_price", "conversion_factor"}


def _changed(obj) -> bool:
    state = inspect(obj)
    return any(state.attrs[f].history.has_changes() for f in _PRICE_FIELDS if f in state.attrs)


def _key_clause(key: Key):
    product_id, variant_id, packaging_id, branch_id, mode = key
    col = InventoryPrice
    return and_(col.product_id == product_id,
                col.variant_id.is_(None) if variant_id is None else col.variant_id == variant_id,
                col.packaging_id.is_(None) if packaging_id is None else col.packaging_id == packaging_id,
                col.branch_id.is_(None) if branch_id is None else col.branch_id == branch_id,
                col.mode == mode)


def apply_row(conn, tenant_id, key: Key, amount: int | None, minimum, actor=None, valid_from=None, valid_to=None) -> bool:
    """Bring one price row to `amount` (None removes it) and audit the change. Returns whether anything changed."""
    existing = conn.execute(select(InventoryPrice.id, InventoryPrice.amount, InventoryPrice.wholesale_min_qty).where(_key_clause(key))).first()
    old = existing.amount if existing else None
    minimum = None if minimum is None else Decimal(str(minimum))
    same_min = existing is not None and (existing.wholesale_min_qty is None and minimum is None
                                         or existing.wholesale_min_qty is not None and minimum is not None and Decimal(existing.wholesale_min_qty) == minimum)
    if old == amount and (amount is None or same_min):
        return False
    product_id, variant_id, packaging_id, branch_id, mode = key
    actor = actor or stock_context.current_user_id.get()
    if amount is None:
        conn.execute(InventoryPrice.__table__.delete().where(InventoryPrice.__table__.c.id == existing.id))
    else:
        stmt = pg_insert(InventoryPrice.__table__).values(
            id=uuid.uuid4(), tenant_id=tenant_id, product_id=product_id, variant_id=variant_id, packaging_id=packaging_id, branch_id=branch_id,
            mode=mode, amount=amount, wholesale_min_qty=minimum if mode == "wholesale" else None, valid_from=valid_from, valid_to=valid_to,
            updated_by=actor)
        conn.execute(stmt.on_conflict_do_update(constraint="uq_inventory_price_key", set_={
            "amount": stmt.excluded.amount, "wholesale_min_qty": stmt.excluded.wholesale_min_qty, "updated_by": stmt.excluded.updated_by,
            "valid_from": stmt.excluded.valid_from, "valid_to": stmt.excluded.valid_to}))
    if old != amount:
        conn.execute(InventoryPriceChange.__table__.insert().values(
            id=uuid.uuid4(), tenant_id=tenant_id, product_id=product_id, variant_id=variant_id, packaging_id=packaging_id, branch_id=branch_id,
            mode=mode, old_amount=old, new_amount=amount, changed_by=actor))
    return True


def _currency_places(conn, tenant_id, cache: dict) -> int:
    if tenant_id not in cache:
        from app.modules.tenants.models import Tenant
        cache[tenant_id] = places_for(conn.execute(select(Tenant.currency).where(Tenant.id == tenant_id)).scalar())
    return cache[tenant_id]


def _sync_after_flush(session: Session, _context) -> None:
    work = [(o, False) for o in session.new if isinstance(o, _TRACKED)]
    work += [(o, False) for o in session.dirty if isinstance(o, _TRACKED) and _changed(o)]
    work += [(o, True) for o in session.deleted if isinstance(o, (ProductBranchSetting, VariantBranchSetting))]
    if not work:
        return
    conn = session.connection()
    places: dict = {}
    for obj, deleted in work:
        tenant_id = obj.tenant_id if not isinstance(obj, ProductVariant) else \
            conn.execute(select(Product.tenant_id).where(Product.id == obj.product_id)).scalar()
        if tenant_id is None:
            continue
        p = _currency_places(conn, tenant_id, places)
        for key, value, minimum in wanted_rows(conn, obj, deleted):
            amount = to_minor(value, p)
            apply_row(conn, tenant_id, key, amount if amount is not None and amount > 0 else None, minimum)  # 0 = no price


def install() -> None:
    if not event.contains(Session, "after_flush", _sync_after_flush):
        event.listen(Session, "after_flush", _sync_after_flush)


install()


# ── reading and writing prices ───────────────────────────────────────────────────────────────────────────────────────────
async def rows_for(db, tenant_id: uuid.UUID, product_ids, branch_id: uuid.UUID | None) -> list[InventoryPrice]:
    """The default rows and this branch's rows for some products (what the resolver needs to price them in that branch)."""
    from sqlalchemy import or_
    ids = list(product_ids)
    if not ids:
        return []
    branch = InventoryPrice.branch_id.is_(None) if branch_id is None else or_(InventoryPrice.branch_id.is_(None), InventoryPrice.branch_id == branch_id)
    return list((await db.execute(select(InventoryPrice).where(InventoryPrice.tenant_id == tenant_id, InventoryPrice.product_id.in_(ids), branch))).scalars())


def may_edit(user, branch_id: uuid.UUID | None) -> bool:
    """Owners and administrators edit every price; branch_prices:manage edits a branch's prices (only one's own branches when
    limited to some); pricing:update edits the business defaults."""
    if getattr(user, "is_superuser", False) or getattr(user, "role", None) in ("owner", "admin", "owner/ceo"):
        return True
    granted = set(getattr(user, "permissions_names", ()) or ())
    if branch_id is None:
        return "pricing:update" in granted
    if "branch_prices:manage" not in granted:
        return False
    from app.modules.inventory.service.branch_stock import restricted_branches
    allowed = restricted_branches(user)
    return allowed is None or branch_id in allowed


async def set_price(db, tenant_id: uuid.UUID, user, *, product_id: uuid.UUID, variant_id: uuid.UUID | None = None,
                    packaging_id: uuid.UUID | None = None, branch_id: uuid.UUID | None = None, mode: str = "retail",
                    amount: int | None, wholesale_min_qty=None) -> None:
    """Set (or clear, amount None) one price in minor units. A price with a column is written there (the listener mirrors it);
    a branch price for a package is written here. Permission and tenant checked; audited."""
    if mode not in PRICE_MODES:
        raise ValidationError("Choose retail or wholesale")
    if amount is not None and amount <= 0:
        raise ValidationError("A price must be more than zero")
    if not may_edit(user, branch_id):
        raise ForbiddenError("You can't change prices in this branch" if branch_id else "You can't change the default prices")
    product = await db.get(Product, product_id)
    if product is None or product.tenant_id != tenant_id:
        raise ValidationError("That product isn't in this business")
    from app.modules.tenants.models import Branch, Tenant
    if branch_id is not None:
        branch = await db.get(Branch, branch_id)
        if branch is None or branch.tenant_id != tenant_id:
            raise ValidationError("That branch isn't in this business")
    places = places_for((await db.get(Tenant, tenant_id)).currency)
    value = from_minor(amount, places)
    pack = None
    if packaging_id is not None:
        pack = await db.get(ProductPackaging, packaging_id)
        if pack is None or pack.product_id != product_id:
            raise ValidationError("That package isn't one of this product's")
    if variant_id is not None:
        variant = await db.get(ProductVariant, variant_id)
        if variant is None or variant.product_id != product_id:
            raise ValidationError("That variant isn't one of this product's")
    # With a package size, wholesale is sold by the package only: a wholesale price for one base unit would never be used (and
    # would overwrite the product's per-package figure), so it is refused rather than silently dropped.
    if mode == "wholesale" and pack is None and variant_id is None and Decimal(str(product.conversion_factor or 1)) != 1 and amount is not None:
        raise ValidationError(f"{product.name} is sold at wholesale by the package: set the wholesale price on the package line, not per single unit")
    if branch_id is None and pack is not None:          # default package price: the package's own columns
        setattr(pack, "retail_price" if mode == "retail" else "wholesale_price", value)
        if mode == "wholesale":
            pack.wholesale_min_qty = wholesale_min_qty
            if pack.is_purchase_default and Decimal(str(product.conversion_factor or 1)) != 1:
                # The product keeps its default package's wholesale price too (the products list and older screens read it).
                product.wholesale_price, product.wholesale_min_qty = value, wholesale_min_qty
    elif branch_id is None and variant_id is not None:  # default variant price
        variant = await db.get(ProductVariant, variant_id)
        if mode == "retail":
            if value is None:
                raise ValidationError("A variant always has a retail price")
            variant.price = value
        else:
            variant.wholesale_price, variant.wholesale_min_qty = value, wholesale_min_qty
    elif branch_id is None:                             # default product price
        if mode == "retail":
            if value is None:
                raise ValidationError("A product always has a retail price")
            product.price = value
        else:
            product.wholesale_price, product.wholesale_min_qty = value, wholesale_min_qty
    elif pack is None:                                  # a branch's loose price: the branch settings it already has
        model = VariantBranchSetting if variant_id else ProductBranchSetting
        where = [model.tenant_id == tenant_id, model.branch_id == branch_id] + ([model.variant_id == variant_id] if variant_id else [model.product_id == product_id])
        row = (await db.execute(select(model).where(*where))).scalar_one_or_none()
        if row is None:
            row = model(tenant_id=tenant_id, product_id=product_id, branch_id=branch_id, is_available=True,
                        **({"variant_id": variant_id} if variant_id else {}))
            db.add(row)
        setattr(row, "price" if mode == "retail" else "wholesale_price", value)
        row.updated_by = user.id
        if row.is_available and row.price is None and row.wholesale_price is None:
            await db.delete(row)  # back to the defaults: no row, as before
    else:                                               # a branch's package price: only here
        await db.run_sync(lambda s: apply_row(s.connection(), tenant_id, (product_id, variant_id, packaging_id, branch_id, mode), amount,
                                              wholesale_min_qty if mode == "wholesale" else None, actor=user.id))
    await db.flush()


# ── the till, and Inventory > Price lists ────────────────────────────────────────────────────────────────────────────────────
def row_dict(row: InventoryPrice) -> dict:
    """A price row as the till reads it (amount in whole minor units; the till mirrors the resolver)."""
    return {"id": str(row.id), "mode": row.mode, "amount": int(row.amount), "variant_id": str(row.variant_id) if row.variant_id else None,
            "packaging_id": str(row.packaging_id) if row.packaging_id else None, "branch_id": str(row.branch_id) if row.branch_id else None,
            "wholesale_min_qty": float(row.wholesale_min_qty) if row.wholesale_min_qty is not None else None,
            "valid_from": row.valid_from.isoformat() if row.valid_from else None, "valid_to": row.valid_to.isoformat() if row.valid_to else None}


async def attach_rows(db, tenant_id: uuid.UUID, items, branch_id: uuid.UUID | None) -> None:
    """Give each product on the till its price rows (the defaults and this branch's)."""
    found: dict = {}
    for row in await rows_for(db, tenant_id, {i.id for i in items}, branch_id):
        found.setdefault(row.product_id, []).append(row_dict(row))
    for item in items:
        item.prices = found.get(item.id, [])


async def _tenant(db, tenant_id):
    from app.modules.tenants.models import Tenant
    return await db.get(Tenant, tenant_id)


def _editable_branches(user, branches) -> list:
    return [b for b in branches if may_edit(user, b.id)]


async def price_list(db, tenant_id: uuid.UUID, user, *, branch_id: uuid.UUID | None, search: str | None, offset: int, limit: int,
                     product_id: uuid.UUID | None = None) -> dict:
    """Effective prices in a branch (or the business defaults): one line per product and selling unit (the base unit, then each
    package), retail and wholesale, each with where it comes from (branch, default, derived) and this level's own price."""
    from sqlalchemy import func, or_

    from app.modules.inventory.models.unit import Unit
    from app.modules.sales.service.unit_price import PriceRow, resolve
    from app.modules.tenants.models import Branch
    tenant = await _tenant(db, tenant_id)
    places = places_for(tenant.currency)
    branches = list((await db.execute(select(Branch).where(Branch.tenant_id == tenant_id).order_by(Branch.is_main.desc(), Branch.name))).scalars())
    if branch_id is not None and branch_id not in {b.id for b in branches}:
        raise ValidationError("That branch isn't in this business")
    where = [Product.tenant_id == tenant_id, Product.is_active.is_(True), Product.has_variants.is_(False)]
    if product_id is not None:
        where.append(Product.id == product_id)
    if search:
        like = f"%{search.strip()}%"
        where.append(or_(Product.name.ilike(like), Product.sku.ilike(like), Product.barcode.ilike(like)))
    total = (await db.execute(select(func.count()).select_from(Product).where(*where))).scalar_one()
    products = list((await db.execute(select(Product).where(*where).order_by(Product.name).offset(offset).limit(limit))).unique().scalars())
    ids = [p.id for p in products]
    packs: dict = {}
    if ids:
        for k in (await db.execute(select(ProductPackaging).where(ProductPackaging.product_id.in_(ids), ProductPackaging.is_active.is_(True))
                                   .order_by(ProductPackaging.units_per_package))).unique().scalars():
            packs.setdefault(k.product_id, []).append(k)
    unit_ids = {p.unit_id for p in products if p.unit_id}
    units = {u.id: u.name for u in (await db.execute(select(Unit).where(Unit.id.in_(unit_ids)))).scalars()} if unit_ids else {}
    raw: dict = {}
    for row in await rows_for(db, tenant_id, ids, branch_id):
        raw.setdefault(row.product_id, []).append(row)
    by_branch = bool(tenant.branch_pricing)
    items = []
    for p in products:
        rows = [r for r in raw.get(p.id, []) if r.variant_id is None]
        priced = [PriceRow.of(r) for r in rows]
        modes = {r.id: r.mode for r in rows}
        base_unit = units.get(p.unit_id) or "Piece"
        for pack in [None, *packs.get(p.id, [])]:
            pack_id = pack.id if pack else None
            line = {"product_id": str(p.id), "sku": p.sku, "name": p.name, "base_unit": base_unit,
                    "packaging_id": str(pack_id) if pack_id else None, "unit_name": pack.name if pack else base_unit,
                    "units_per_package": float(pack.units_per_package) if pack else 1}
            for mode in PRICE_MODES:
                got = resolve(priced, mode=mode, qty=Decimal(10) ** 9, branch_id=branch_id, packaging_id=pack_id,
                              units_per_package=pack.units_per_package if pack else None, branch_prices=by_branch)
                if got is not None and mode == "wholesale" and got.source != "derived" and modes.get(got.price_id) != "wholesale":
                    got = None  # wholesale falls back to retail at the till; the list shows only real wholesale prices
                if mode == "wholesale" and got is not None and got.source == "derived":
                    got = None
                own = next((r for r in rows if r.packaging_id == pack_id and r.branch_id == branch_id and r.mode == mode), None)
                used = next((r for r in rows if got is not None and r.id == got.price_id), None)
                line[mode] = {"amount": float(from_minor(got.amount, places)) if got else None, "source": got.source if got else None,
                              "own": float(from_minor(own.amount, places)) if own else None,
                              "min": float(used.wholesale_min_qty) if used is not None and used.wholesale_min_qty is not None else None}
            items.append(line)
    editable = may_edit(user, branch_id)
    return {"items": items, "total": total, "currency": tenant.currency, "branch_pricing": by_branch, "editable": editable,
            "branches": [{"id": str(b.id), "name": b.name, "editable": may_edit(user, b.id)} for b in branches]}


async def product_grid(db, tenant_id: uuid.UUID, user, product_id: uuid.UUID) -> dict:
    """One product's prices in every column: the business default, then each branch (where branch prices are on). Lines are the
    base unit and each package; cells as in price_list."""
    first = await price_list(db, tenant_id, user, branch_id=None, search=None, offset=0, limit=1, product_id=product_id)
    if not first["items"]:
        raise ValidationError("That product isn't in this business, or it is sold by variant (set variant prices on the variant)")
    columns = [{"id": None, "name": "Default", "editable": first["editable"]}]
    cells = {None: first["items"]}
    if first["branch_pricing"]:
        from app.core.branches import sees_every_branch
        # Branch columns are for the Owner, Admins and the Operations Manager, who manage every branch; other staff see the
        # product's own (default and package) prices only.
        for b in (first["branches"] if sees_every_branch(user) else []):
            listed = await price_list(db, tenant_id, user, branch_id=uuid.UUID(b["id"]), search=None, offset=0, limit=1, product_id=product_id)
            columns.append({"id": b["id"], "name": b["name"], "editable": b["editable"]})
            cells[b["id"]] = listed["items"]
    product = await db.get(Product, product_id)
    lines = []
    for i, line in enumerate(first["items"]):
        lines.append({**{k: line[k] for k in ("packaging_id", "unit_name", "units_per_package", "base_unit")},
                      "cells": {str(c["id"]) if c["id"] else "default": {m: cells[c["id"]][i][m] for m in PRICE_MODES} for c in columns}})
    # With a package size, wholesale is priced on the packages only (the base-unit line has no wholesale price of its own).
    return {"currency": first["currency"], "branch_pricing": first["branch_pricing"], "columns": columns, "lines": lines,
            "loose_wholesale": Decimal(str(product.conversion_factor or 1)) == 1}


async def save_prices(db, tenant_id: uuid.UUID, user, changes: list[dict]) -> int:
    """Set several prices at once, all or nothing. Each change: product_id, packaging_id, branch_id, mode, amount (in the
    currency, None to clear), wholesale_min_qty."""
    tenant = await _tenant(db, tenant_id)
    places = places_for(tenant.currency)
    for change in changes:
        await set_price(db, tenant_id, user, product_id=change["product_id"], variant_id=change.get("variant_id"),
                        packaging_id=change.get("packaging_id"), branch_id=change.get("branch_id"), mode=change.get("mode", "retail"),
                        amount=to_minor(change.get("amount"), places), wholesale_min_qty=change.get("wholesale_min_qty"))
    return len(changes)


CSV_COLUMNS = ("sku", "package", "branch", "mode", "amount", "wholesale_min_qty")


async def export_csv(db, tenant_id: uuid.UUID) -> str:
    """Every price row (not the derived ones): sku, package (blank = the base unit), branch (blank = the default), mode, amount,
    wholesale_min_qty. Variant prices are left to the product page."""
    import csv
    import io

    from app.modules.tenants.models import Branch
    tenant = await _tenant(db, tenant_id)
    places = places_for(tenant.currency)
    stmt = (select(InventoryPrice, Product.sku, Product.name, ProductPackaging.name, Branch.name)
            .join(Product, Product.id == InventoryPrice.product_id)
            .outerjoin(ProductPackaging, ProductPackaging.id == InventoryPrice.packaging_id)
            .outerjoin(Branch, Branch.id == InventoryPrice.branch_id)
            .where(InventoryPrice.tenant_id == tenant_id, InventoryPrice.variant_id.is_(None))
            .order_by(Product.name, ProductPackaging.units_per_package.nulls_first(), Branch.name.nulls_first(), InventoryPrice.mode))
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for row, sku, _name, pack, branch in (await db.execute(stmt)).unique().all():
        writer.writerow([sku or "", pack or "", branch or "", row.mode, f"{from_minor(row.amount, places):f}",
                         "" if row.wholesale_min_qty is None else f"{Decimal(row.wholesale_min_qty).normalize():f}"])
    return out.getvalue()


async def import_csv(db, tenant_id: uuid.UUID, user, text: str, *, apply: bool) -> dict:
    """Read a price CSV (the export's columns). Every line is checked first; nothing is saved unless every line is right.
    An empty amount clears that price. `apply` False only checks."""
    import csv
    import io

    from app.modules.tenants.models import Branch
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if reader.fieldnames is None or not {"sku", "mode", "amount"} <= {f.strip().lower() for f in reader.fieldnames}:
        raise ValidationError("The file needs the columns sku, package, branch, mode, amount and wholesale_min_qty")
    products = {p.sku.strip().lower(): p for p in (await db.execute(select(Product).where(Product.tenant_id == tenant_id))).unique().scalars() if p.sku}
    branches = {b.name.strip().lower(): b for b in (await db.execute(select(Branch).where(Branch.tenant_id == tenant_id))).scalars()}
    packs: dict = {}
    for k in (await db.execute(select(ProductPackaging).where(ProductPackaging.tenant_id == tenant_id))).unique().scalars():
        packs[(k.product_id, k.name.strip().lower())] = k
    changes, errors = [], []
    for number, raw in enumerate(reader, start=2):
        line = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if not any(line.values()):
            continue
        problem = None
        product = products.get(line.get("sku", "").lower())
        pack = branch = None
        mode = line.get("mode", "").lower() or "retail"
        if product is None:
            problem = f"no product with SKU {line.get('sku') or '(blank)'}"
        elif line.get("package") and (pack := packs.get((product.id, line["package"].lower()))) is None:
            problem = f"{product.name} has no package called {line['package']}"
        elif line.get("branch") and (branch := branches.get(line["branch"].lower())) is None:
            problem = f"no branch called {line['branch']}"
        elif mode not in PRICE_MODES:
            problem = "mode must be retail or wholesale"
        amount = minimum = None
        if problem is None:
            try:
                amount = Decimal(line["amount"].replace(",", "")) if line.get("amount") else None
                minimum = Decimal(line["wholesale_min_qty"].replace(",", "")) if line.get("wholesale_min_qty") else None
            except ArithmeticError:
                problem = "amount and wholesale_min_qty must be numbers"
            else:
                if amount is not None and amount <= 0:
                    problem = "the amount must be more than zero (leave it empty to clear the price)"
                elif branch is not None and not may_edit(user, branch.id) or branch is None and not may_edit(user, None):
                    problem = f"you can't change prices in {branch.name if branch else 'the defaults'}"
        if problem:
            errors.append({"line": number, "error": problem})
            continue
        changes.append({"product_id": product.id, "packaging_id": pack.id if pack else None, "branch_id": branch.id if branch else None,
                        "mode": mode, "amount": amount, "wholesale_min_qty": minimum if mode == "wholesale" else None})
    if errors or not apply:
        return {"lines": len(changes) + len(errors), "valid": len(changes), "errors": errors, "saved": 0}
    saved = await save_prices(db, tenant_id, user, changes)
    return {"lines": saved, "valid": saved, "errors": [], "saved": saved}
