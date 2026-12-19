"""Branch prices and availability (``Tenant.branch_pricing``).

Rules:
* Every product keeps one default price (``Product.price``). A branch either follows it or has its own price.
* A product can be hidden in a branch: that branch's till, search and barcode scan no longer find it and every sale there
  refuses it. Stock, history and reports are untouched, and stock can still be received or transferred there.
* Only differences are stored (``ProductBranchSetting``); setting a branch back to the default removes its row, so a
  business that never uses this has no rows and nothing changes for it. Switching the feature off keeps the rows: they
  apply again when it is switched back on.
* Products with variants get no product-level branch price: each variant has its own branch price and can be switched off
  in a branch on its own (``VariantBranchSetting``, same "only differences" rule). Hiding the whole product in a branch
  still hides every variant there.

Who may do what:
* Switching it on or off: Pesaa (Super Admin), or the business owner when Pesaa allows it (``branch_pricing_self_service``).
* Setting prices and hiding products: ``branch_prices:manage`` (owners and administrators always). Someone limited to some
  branches changes only those branches.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, delete, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.modules.inventory.models.branch_setting import ProductBranchSetting, VariantBranchSetting
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.variant import ProductVariant
from app.modules.tenants.models import Branch, Tenant

OFF_MESSAGE = "Branch prices are switched off for this business. The owner can switch them on in Business Settings → Sales & pricing."
NO_PERMISSION = "You don't have permission to manage branch prices. Ask the owner for the \"Manage branch prices\" permission."
VARIANTS = "'{name}' has variants: set each variant's price per branch in the product's Branch prices (Variants)."
PERMISSION = "branch_prices:manage"


# ── Who ──────────────────────────────────────────────────────────────────────

def can_manage(user: Any) -> bool:
    return bool(user.is_superuser or (user.role or "").lower() in ("admin", "owner")
                or PERMISSION in (getattr(user, "role_permissions_names", None) or user.permissions_names))


def require_manage(user: Any) -> None:
    if not can_manage(user):
        raise ForbiddenError(NO_PERMISSION)


def own_branches(user: Any) -> set[uuid.UUID] | None:
    """The branches this person may change prices in; None = every branch (owners and people not limited to branches)."""
    from app.core.branches import sees_every_branch
    if sees_every_branch(user):
        return None
    ids = getattr(user, "branch_ids", None)
    if ids is None:
        ids = [user.branch_id] if getattr(user, "branch_id", None) else None
    return None if ids is None else {uuid.UUID(str(i)) for i in ids if i}


# ── Switch ───────────────────────────────────────────────────────────────────

async def is_enabled(db: AsyncSession, tenant_id: uuid.UUID | None) -> bool:
    if tenant_id is None:
        return False
    return bool((await db.execute(select(Tenant.branch_pricing).where(Tenant.id == tenant_id))).scalar_one_or_none())


async def require_enabled(db: AsyncSession, tenant_id: uuid.UUID | None) -> None:
    if not await is_enabled(db, tenant_id):
        raise ForbiddenError(OFF_MESSAGE)


async def status(db: AsyncSession, user: Any) -> dict:
    """What this person sees in Business Settings and Inventory: is it on, may they switch it, may they edit, which branches."""
    tenant = await db.get(Tenant, user.tenant_id)
    mine = own_branches(user)
    branches = await _branches(db, user.tenant_id)
    return {
        "enabled": bool(tenant.branch_pricing), "self_service": bool(tenant.branch_pricing_self_service),
        "can_toggle": bool(user.is_superuser and tenant.branch_pricing_self_service),
        "can_manage": can_manage(user),
        "editable_branch_ids": [str(b.id) for b in branches if can_manage(user) and (mine is None or b.id in mine)],
    }


async def set_enabled(db: AsyncSession, user: Any, enabled: bool) -> dict:
    """The owner switches branch prices on or off. Saved prices and hidden products are kept either way."""
    if not user.is_superuser:
        raise ForbiddenError("Only the business owner can switch branch prices on or off")
    tenant = await db.get(Tenant, user.tenant_id, with_for_update=True)
    if not tenant.branch_pricing_self_service:
        raise ForbiddenError("Pesaa manages branch prices for this business. Contact Pesaa support to switch them on or off.")
    before = bool(tenant.branch_pricing)
    if before != enabled:
        tenant.branch_pricing = enabled
        from app.modules.audit.service import record_audit
        await record_audit(db, tenant_id=tenant.id, actor_user_id=user.id, actor_name=user.full_name, action="tenant.branch_pricing",
                           entity_type="tenant", entity_id=str(tenant.id),
                           summary=f"Branch prices switched {'on' if enabled else 'off'}",
                           changes={"before": {"branch_pricing": before}, "after": {"branch_pricing": enabled}})
        await db.commit()
    return await status(db, user)


# ── Reading ──────────────────────────────────────────────────────────────────

def not_hidden_at(tenant_id: uuid.UUID, branch_id: uuid.UUID):
    """A WHERE clause keeping products that are not hidden in ``branch_id``."""
    return ~exists().where(
        ProductBranchSetting.tenant_id == tenant_id, ProductBranchSetting.branch_id == branch_id,
        ProductBranchSetting.product_id == Product.id, ProductBranchSetting.is_available.is_(False),
    )


async def _branches(db: AsyncSession, tenant_id: uuid.UUID) -> list[Branch]:
    return list((await db.execute(
        select(Branch).where(Branch.tenant_id == tenant_id, Branch.status == "active")
        .order_by(Branch.is_main.desc(), Branch.name)
    )).scalars().all())


async def _settings(db: AsyncSession, tenant_id: uuid.UUID, product_ids: list[uuid.UUID],
                    branch_id: uuid.UUID | None = None) -> list[ProductBranchSetting]:
    if not product_ids:
        return []
    stmt = select(ProductBranchSetting).where(
        ProductBranchSetting.tenant_id == tenant_id, ProductBranchSetting.product_id.in_(product_ids))
    if branch_id is not None:
        stmt = stmt.where(ProductBranchSetting.branch_id == branch_id)
    return list((await db.execute(stmt)).scalars().all())


async def branch_prices(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None,
                        product_ids: set[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """{product: its own price in this branch}, only for products that have one (and only while the feature is on)."""
    if branch_id is None or not product_ids or not await is_enabled(db, tenant_id):
        return {}
    return {s.product_id: Decimal(str(s.price)) for s in await _settings(db, tenant_id, list(product_ids), branch_id) if s.price is not None}


async def branch_wholesale_prices(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None,
                                  product_ids: set[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """{product: its own wholesale price in this branch}, only where set (and only while branch prices are on)."""
    if branch_id is None or not product_ids or not await is_enabled(db, tenant_id):
        return {}
    return {s.product_id: Decimal(str(s.wholesale_price)) for s in await _settings(db, tenant_id, list(product_ids), branch_id) if s.wholesale_price is not None}


async def variant_branch_wholesale_prices(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None,
                                          variant_ids: set[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    if branch_id is None or not variant_ids or not await is_enabled(db, tenant_id):
        return {}
    return {s.variant_id: Decimal(str(s.wholesale_price)) for s in await _variant_settings(db, tenant_id, list(variant_ids), branch_id) if s.wholesale_price is not None}


async def apply_prices(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, items: list[Any]) -> None:
    """Give each listed product (ProductRead) the price it sells at in ``branch_id``. One query for the whole page."""
    own = await branch_prices(db, tenant_id, branch_id, {i.id for i in items})
    own_w = await branch_wholesale_prices(db, tenant_id, branch_id, {i.id for i in items})
    for item in items:
        item.default_price = item.price
        if item.id in own and not item.has_variants:
            item.price = float(own[item.id])
            item.branch_price = True
        if item.id in own_w and hasattr(item, "wholesale_price"):
            item.wholesale_price = float(own_w[item.id])
    # Variants: this branch's own price for each, and those switched off here are left out (the till can't offer them).
    variants = [v for i in items for v in (getattr(i, "variants", None) or [])]
    if not variants or branch_id is None or not await is_enabled(db, tenant_id):
        return
    settings = {s.variant_id: s for s in await _variant_settings(db, tenant_id, [v.id for v in variants], branch_id)}
    for item in items:
        if not getattr(item, "variants", None):
            continue
        kept = []
        for v in item.variants:
            setting = settings.get(v.id)
            if setting is not None and not setting.is_available:
                continue
            if setting is not None and setting.price is not None:
                v.price = float(setting.price)
            if setting is not None and setting.wholesale_price is not None and hasattr(v, "wholesale_price"):
                v.wholesale_price = float(setting.wholesale_price)
            kept.append(v)
        item.variants = kept


async def hidden_products(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None,
                          product_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """Which of ``product_ids`` are hidden in ``branch_id`` (none when the business does not use branch prices)."""
    if branch_id is None or not product_ids or not await is_enabled(db, tenant_id):
        return set()
    return {s.product_id for s in await _settings(db, tenant_id, list(product_ids), branch_id) if not s.is_available}


async def refuse_hidden(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, product_ids: set[uuid.UUID]) -> None:
    """Every sale path calls this: a product hidden in the branch can't be sold there."""
    hidden = await hidden_products(db, tenant_id, branch_id, {p for p in product_ids if p})
    if hidden:
        names = (await db.execute(select(Product.name).where(Product.tenant_id == tenant_id, Product.id.in_(hidden)))).scalars().all()
        raise ValidationError(f"Not sold in this branch: {', '.join(sorted(names))}. Remove it from the sale, or ask a manager to show it in this branch.")


def _row(branch: Branch, setting: ProductBranchSetting | None, default: Decimal, editable: bool, wholesale_default: Any = None) -> dict:
    own = setting.price if setting is not None else None
    own_w = setting.wholesale_price if setting is not None else None
    return {
        "wholesale_price": float(own_w) if own_w is not None else None,
        "effective_wholesale": float(own_w) if own_w is not None else (float(wholesale_default) if wholesale_default is not None else None),
        "branch_id": str(branch.id), "branch_name": branch.name, "is_main": branch.is_main,
        "is_available": setting.is_available if setting is not None else True,
        "price": float(own) if own is not None else None,
        "effective_price": float(own if own is not None else default),
        "updated_at": setting.updated_at.isoformat() if setting is not None and setting.updated_at else None,
        "editable": editable,
    }


async def _product(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    product = (await db.execute(
        select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id)
    )).scalar_one_or_none()
    if product is None:
        raise NotFoundError("Product not found")
    return product


def _editable(user: Any, branch_id: uuid.UUID) -> bool:
    mine = own_branches(user)
    return can_manage(user) and (mine is None or branch_id in mine)


async def product_branches(db: AsyncSession, user: Any, product_id: uuid.UUID) -> dict:
    from app.core.branches import sees_every_branch
    """The product's default price and cost and, for each active branch, whether it is sold there and at what price."""
    tenant_id = user.tenant_id
    await require_enabled(db, tenant_id)
    require_manage(user)
    product = await _product(db, tenant_id, product_id)
    by_branch = {s.branch_id: s for s in await _settings(db, tenant_id, [product.id])}
    from app.modules.currency.service import get_base_currency
    return {
        "product_id": str(product.id), "name": product.name, "default_price": float(product.price),
        "default_wholesale_price": float(product.wholesale_price) if product.wholesale_price is not None else None,
        "cost": float(product.cost), "has_variants": product.has_variants, "currency": await get_base_currency(db, tenant_id),
        # The Owner, Admins and the Operations Manager manage every branch; the product form shows "Sold in these branches" to them only.
        "all_branches": sees_every_branch(user),
        # Staff see their own branches only; the Owner and Operations Manager see every branch.
        "branches": [_row(b, by_branch.get(b.id), product.price, _editable(user, b.id), product.wholesale_price) for b in await _branches(db, tenant_id)
                     if (mine := own_branches(user)) is None or b.id in mine],
    }


# ── Changing ─────────────────────────────────────────────────────────────────

def _money(currency: str, value: Decimal) -> str:
    return f"{currency} {value:,.0f}" if value == value.to_integral_value() else f"{currency} {value:,.2f}"


async def _apply(db: AsyncSession, user: Any, product: Product, changes: list[Any], branches: dict[uuid.UUID, Branch],
                 existing: dict[uuid.UUID, ProductBranchSetting], currency: str) -> list[dict]:
    """Apply one product's changes; returns what changed (for History and the audit log). Caller commits."""
    out: list[dict] = []
    mine = own_branches(user)
    for change in changes:
        branch = branches.get(change.branch_id)
        if branch is None:
            raise ValidationError("Choose an active branch of this business")
        if mine is not None and branch.id not in mine:
            names = ", ".join(sorted(b.name for b in branches.values() if b.id in mine)) or "your own branches"
            raise ForbiddenError(f"You can only change prices for {names}")
        row = existing.get(branch.id)
        price = change.price
        if change.keep_price:
            price = row.price if row is not None else None
        elif price is not None:
            if product.has_variants:
                raise ValidationError(VARIANTS.format(name=product.name))
            price = Decimal(str(price)).quantize(Decimal("0.01"))
            if price <= 0:
                raise ValidationError(f"Price for {branch.name} must be more than {_money(currency, Decimal(0))}. Leave it empty to use the default price.")
            cost = Decimal(str(product.cost)).quantize(Decimal("0.01"))
            if price < cost:
                from app.core.cost_visibility import hiding_costs
                shown = "" if hiding_costs() else f" ({_money(currency, cost)})"  # the cost itself only for people who may see it
                raise ValidationError(f"Price for {branch.name} ({_money(currency, price)}) is below cost{shown}.")
            if price == Decimal(str(product.price)).quantize(Decimal("0.01")):
                price = None  # the same as the default: follow the default instead of copying it
        wholesale = None if product.has_variants else _wholesale_change(change, row, product.wholesale_price, product.cost, branch.name, currency)
        before = (row.is_available, row.price, row.wholesale_price) if row is not None else (True, None, None)
        after = (change.is_available, price, wholesale)
        if before == after:
            continue
        if after == (True, None, None):
            await db.execute(delete(ProductBranchSetting).where(ProductBranchSetting.id == row.id))
            existing.pop(branch.id, None)
        elif row is None:
            row = ProductBranchSetting(tenant_id=product.tenant_id, product_id=product.id, branch_id=branch.id,
                                       is_available=change.is_available, price=price, wholesale_price=wholesale, updated_by=user.id)
            db.add(row)
            existing[branch.id] = row
        else:
            row.is_available, row.price, row.wholesale_price, row.updated_by = change.is_available, price, wholesale, user.id
        out.append({"product_id": str(product.id), "product": product.name, "branch_id": str(branch.id), "branch": branch.name,
                    "before": {"sold": before[0], "price": _w(before[1]), "wholesale": _w(before[2])},
                    "after": {"sold": after[0], "price": _w(after[1]), "wholesale": _w(after[2])}})
    return out


def _wholesale_change(change: Any, row: Any, default: Any, cost: Any, where: str, currency: str) -> Decimal | None:
    """The branch's wholesale price after this change: left out of the request = as it was; empty = the product's own
    wholesale price (none = not sold at wholesale in this branch); otherwise above zero, not below cost, and the same as the default means "follow the default"."""
    if "wholesale_price" not in getattr(change, "model_fields_set", set()):
        return row.wholesale_price if row is not None else None
    value = change.wholesale_price
    if value is None:
        return None
    value = Decimal(str(value)).quantize(Decimal("0.01"))
    if value <= 0:
        raise ValidationError(f"The wholesale price in {where} must be more than {_money(currency, Decimal(0))}. Leave it empty to use the default.")
    floor = Decimal(str(cost)).quantize(Decimal("0.01"))
    if value < floor:
        from app.core.cost_visibility import hiding_costs
        raise ValidationError(f"The wholesale price in {where} ({_money(currency, value)}) is below cost{'' if hiding_costs() else f' ({_money(currency, floor)})'}.")
    # No product-wide wholesale price: this branch's own is the only one (wholesale is set per branch).
    return None if default is not None and value == Decimal(str(default)).quantize(Decimal("0.01")) else value


def _w(v: Any) -> Any:
    return float(v) if v is not None else "default"


def _describe(c: dict) -> str:
    parts = []
    if c["before"].get("wholesale") != c["after"].get("wholesale"):
        parts.append(f"wholesale {c['before'].get('wholesale')} → {c['after'].get('wholesale')}")
    if c["before"]["price"] != c["after"]["price"]:
        parts.append(f"price {c['before']['price']} → {c['after']['price']}")
    if c["before"]["sold"] != c["after"]["sold"]:
        parts.append("shown" if c["after"]["sold"] else "hidden")
    return f"{c['branch']}: {', '.join(parts)}"


SOURCES = {"inline": "Branch prices table", "bulk": "Bulk change", "product": "Product"}


async def _tell(db: AsyncSession, user: Any, product_id: str, product: str, rows: list[dict], source: str) -> None:
    """Branch price changes go to the people the business chose (in-app by default)."""
    from app.modules.notifications.engine import publish
    lines = "; ".join(f"{r['branch']}{' · ' + r['variant'] if r.get('variant') else ''}: {_describe(r).split(': ', 1)[-1]}" for r in rows)
    await publish(db, user.tenant_id, "pricing.branch_changed", title=f"Prices changed for {product}", body=lines[:300],
                  dedupe=f"price:{product_id}:{datetime.now(UTC).isoformat()}", link="/inventory/branch-prices",
                  branch_ids=[uuid.UUID(r["branch_id"]) for r in rows], reference=SOURCES.get(source, source),
                  details=[("Changed by", user.full_name or ""), ("Changes", lines[:300])], actor=user.id)


async def _history(db: AsyncSession, user: Any, changed: list[dict], source: str = "inline") -> None:
    """One entry per product in its History (and the audit log): who, when, which branch, old → new."""
    from app.modules.audit.service import record_audit
    by_product: dict[str, list[dict]] = {}
    for c in changed:
        by_product.setdefault(c["product_id"], []).append(c)
    for product_id, rows in by_product.items():
        await record_audit(db, tenant_id=user.tenant_id, actor_user_id=user.id, actor_name=user.full_name,
                           action="product.branch_price", entity_type="product", entity_id=product_id,
                           summary=f"Branch prices for {rows[0]['product']}: " + "; ".join(_describe(r) for r in rows)[:240],
                           changes={"source": source, "product": rows[0]["product"],
                                    "branches": [{k: r[k] for k in ("branch_id", "branch", "before", "after")} for r in rows]})
        await _tell(db, user, product_id, rows[0]["product"], rows, source)


async def _change(db: AsyncSession, user: Any, changes: list[Any], source: str = "inline", commit: bool = True) -> int:
    tenant_id = user.tenant_id
    await require_enabled(db, tenant_id)
    require_manage(user)
    ids = {c.product_id for c in changes}
    products = {p.id: p for p in (await db.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.id.in_(ids)).with_for_update(of=Product)
    )).scalars().all()}
    if set(products) != ids:
        raise NotFoundError("A product was not found in this business")
    branches = {b.id: b for b in await _branches(db, tenant_id)}
    existing: dict[uuid.UUID, dict[uuid.UUID, ProductBranchSetting]] = {}
    for s in await _settings(db, tenant_id, list(ids)):
        existing.setdefault(s.product_id, {})[s.branch_id] = s
    from app.modules.currency.service import get_base_currency
    currency = await get_base_currency(db, tenant_id)
    changed: list[dict] = []
    for pid, product in products.items():
        changed += await _apply(db, user, product, [c for c in changes if c.product_id == pid], branches, existing.setdefault(pid, {}), currency)
    await _history(db, user, changed, source)
    if commit:
        await db.commit()
    return len(changed)


async def set_product_branches(db: AsyncSession, user: Any, product_id: uuid.UUID, changes: list[Any]) -> dict:
    from app.modules.inventory.schemas.branch_pricing import BranchPriceChange
    await _change(db, user, [BranchPriceChange(product_id=product_id, **c.model_dump(exclude_unset=True)) for c in changes], source="product")
    return await product_branches(db, user, product_id)


async def bulk_set(db: AsyncSession, user: Any, changes: list[Any]) -> int:
    """Many products × branches at once (the price list). All or nothing. Returns how many cells changed."""
    return await _change(db, user, changes)


async def set_visibility(db: AsyncSession, user: Any, product_ids: list[uuid.UUID], branch_id: uuid.UUID, visible: bool) -> int:
    """Show or hide many products in one branch (the products list's bulk action). Their branch prices are kept."""
    from app.modules.inventory.schemas.branch_pricing import BranchPriceChange
    return await _change(db, user, [BranchPriceChange(product_id=p, branch_id=branch_id, is_available=visible, keep_price=True) for p in product_ids], source="bulk")


async def price_list(db: AsyncSession, user: Any, offset: int, limit: int, search: str | None, show: str,
                     category_id: uuid.UUID | None = None) -> dict:
    """Products × branches for the price list. ``show``: all | differences | hidden."""
    tenant_id = user.tenant_id
    await require_enabled(db, tenant_id)
    require_manage(user)
    branches = await _branches(db, tenant_id)
    # A product counts when it, or one of its variants, has a custom price or is switched off in some branch.
    def either(*extra):
        return or_(exists().where(ProductBranchSetting.tenant_id == tenant_id, ProductBranchSetting.product_id == Product.id, *extra[0]),
                   exists().where(VariantBranchSetting.tenant_id == tenant_id, VariantBranchSetting.product_id == Product.id, *extra[1]))
    differs = either((), ())
    hidden = either((ProductBranchSetting.is_available.is_(False),), (VariantBranchSetting.is_available.is_(False),))
    own = either((ProductBranchSetting.price.is_not(None),), (VariantBranchSetting.price.is_not(None),))
    where = [Product.tenant_id == tenant_id, Product.is_active.is_(True)]
    if search:
        like = f"%{search.strip()}%"
        where.append(or_(Product.name.ilike(like), Product.sku.ilike(like), Product.barcode.ilike(like)))
    if category_id is not None:
        where.append(Product.category_id == category_id)
    if show == "differences":
        where.append(differs)
    elif show == "hidden":
        where.append(hidden)
    total = (await db.execute(select(func.count()).select_from(Product).where(and_(*where)))).scalar_one()
    products = list((await db.execute(
        select(Product).where(and_(*where)).order_by(Product.name, Product.id).offset(offset).limit(limit)
    )).scalars().all())
    by_product: dict[uuid.UUID, dict[uuid.UUID, ProductBranchSetting]] = {}
    for s in await _settings(db, tenant_id, [p.id for p in products]):
        by_product.setdefault(s.product_id, {})[s.branch_id] = s
    # Products with variants: each variant and how each branch sells it (the row expands to them).
    variant_rows: dict[uuid.UUID, list[ProductVariant]] = {}
    for v in (await db.execute(select(ProductVariant).where(ProductVariant.product_id.in_([p.id for p in products if p.has_variants]))
                               .order_by(ProductVariant.created_at, ProductVariant.id))).scalars().all():
        variant_rows.setdefault(v.product_id, []).append(v)
    vsettings = {(x.variant_id, x.branch_id): x for x in await _variant_settings(db, tenant_id, [v.id for vs in variant_rows.values() for v in vs])}

    variant_parent_w = {p.id: p.wholesale_price for p in products}

    def vcell(v: ProductVariant, b: Branch) -> dict:
        x = vsettings.get((v.id, b.id))
        own = x.price if x is not None else None
        own_w = x.wholesale_price if x is not None else None
        dw = v.wholesale_price if v.wholesale_price is not None else variant_parent_w.get(v.product_id)
        return {"branch_id": str(b.id), "is_available": x.is_available if x is not None else True,
                "price": float(own) if own is not None else None, "effective_price": float(own if own is not None else v.price),
                "wholesale_price": float(own_w) if own_w is not None else None,
                "effective_wholesale": float(own_w) if own_w is not None else (float(dw) if dw is not None else None)}
    base = [Product.tenant_id == tenant_id, Product.is_active.is_(True)]

    def count(clause):
        return select(func.count()).select_from(Product).where(and_(*base, clause))
    from app.modules.currency.service import get_base_currency
    return {
        "branches": [{"id": str(b.id), "name": b.name, "is_main": b.is_main, "editable": _editable(user, b.id)} for b in branches],
        "currency": await get_base_currency(db, tenant_id),
        "summary": {
            "products": (await db.execute(count(Product.id.is_not(None)))).scalar_one(),
            "with_own_price": (await db.execute(count(own))).scalar_one(),
            "hidden_somewhere": (await db.execute(count(hidden))).scalar_one(),
        },
        "total": total,
        "items": [{
            "id": str(p.id), "name": p.name, "sku": p.sku, "default_price": float(p.price), "cost": float(p.cost),
            "default_wholesale_price": float(p.wholesale_price) if p.wholesale_price is not None else None,
            "has_variants": p.has_variants, "image_url": p.image_url, "category": p.category.name if p.category else None,
            "branches": [_row(b, by_product.get(p.id, {}).get(b.id), p.price, _editable(user, b.id), p.wholesale_price) for b in branches],
            "variants": [{"id": str(v.id), "label": variant_label(v), "sku": v.sku, "barcode": v.barcode, "attributes": v.attributes or {},
                          "price": float(v.price), "cost": float(v.cost), "is_active": v.is_active,
                          "wholesale_price": float(v.wholesale_price) if v.wholesale_price is not None else (float(p.wholesale_price) if p.wholesale_price is not None else None),
                          "branches": [vcell(v, b) for b in branches]} for v in variant_rows.get(p.id, [])],
        } for p in products],
    }



# ── Variants ─────────────────────────────────────────────────────────────────

def variant_label(variant: ProductVariant) -> str:
    """"M / Red" from the variant's attributes, else its SKU."""
    values = [str(v) for v in (variant.attributes or {}).values() if v not in (None, "")]
    return " / ".join(values) or variant.sku or "Variant"


async def _variant_settings(db: AsyncSession, tenant_id: uuid.UUID, variant_ids: list[uuid.UUID],
                            branch_id: uuid.UUID | None = None) -> list[VariantBranchSetting]:
    if not variant_ids:
        return []
    stmt = select(VariantBranchSetting).where(VariantBranchSetting.tenant_id == tenant_id, VariantBranchSetting.variant_id.in_(variant_ids))
    if branch_id is not None:
        stmt = stmt.where(VariantBranchSetting.branch_id == branch_id)
    return list((await db.execute(stmt)).scalars().all())


async def variant_branch_prices(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None,
                                variant_ids: set[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """{variant: its own price in this branch}, only for variants that have one (and only while the feature is on)."""
    if branch_id is None or not variant_ids or not await is_enabled(db, tenant_id):
        return {}
    return {s.variant_id: Decimal(str(s.price)) for s in await _variant_settings(db, tenant_id, list(variant_ids), branch_id) if s.price is not None}


async def hidden_variants(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, variant_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """Which of ``variant_ids`` are switched off in ``branch_id`` on their own (not counting a hidden product)."""
    if branch_id is None or not variant_ids or not await is_enabled(db, tenant_id):
        return set()
    return {s.variant_id for s in await _variant_settings(db, tenant_id, list(variant_ids), branch_id) if not s.is_available}


async def refuse_hidden_variants(db: AsyncSession, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, variant_ids: set[uuid.UUID]) -> None:
    """Every sale path calls this with the sale's variants: one switched off in the branch can't be sold there."""
    hidden = await hidden_variants(db, tenant_id, branch_id, {v for v in variant_ids if v})
    if hidden:
        rows = (await db.execute(select(ProductVariant, Product.name).join(Product, Product.id == ProductVariant.product_id)
                                 .where(Product.tenant_id == tenant_id, ProductVariant.id.in_(hidden)))).all()
        names = sorted(f"{name} ({variant_label(v)})" for v, name in rows)
        raise ValidationError(f"Not sold in this branch: {', '.join(names)}. Remove it from the sale, or ask a manager to switch it on in this branch.")


async def _variant_stock(db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID) -> dict[tuple[uuid.UUID | None, uuid.UUID], Decimal] | None:
    """{(variant, branch): on hand} from the stock ledger, or None when the business keeps one stock figure (no warehouses)."""
    from app.modules.inventory.models.warehouse import StockMovement, Warehouse
    if not (await db.execute(select(exists().where(Warehouse.tenant_id == tenant_id)))).scalar():
        return None
    rows = (await db.execute(
        select(StockMovement.variant_id, Warehouse.branch_id, func.sum(StockMovement.quantity))
        .join(Warehouse, Warehouse.id == StockMovement.warehouse_id)
        .where(StockMovement.tenant_id == tenant_id, StockMovement.product_id == product_id, Warehouse.branch_id.is_not(None))
        .group_by(StockMovement.variant_id, Warehouse.branch_id)
    )).all()
    return {(v, b): Decimal(str(q or 0)) for v, b, q in rows}


async def product_variant_branches(db: AsyncSession, user: Any, product_id: uuid.UUID) -> dict:
    """A product's variants against every branch: for each, whether it is sold there, its price there and its stock there.
    Global (the variant's own price, cost, SKU, attributes) and branch-specific values are kept apart in the answer."""
    tenant_id = user.tenant_id
    await require_enabled(db, tenant_id)
    require_manage(user)
    product = await _product(db, tenant_id, product_id)
    variants = list((await db.execute(
        select(ProductVariant).where(ProductVariant.product_id == product.id).order_by(ProductVariant.created_at, ProductVariant.id)
    )).scalars().all())
    branches = await _branches(db, tenant_id)
    product_rows = {s.branch_id: s for s in await _settings(db, tenant_id, [product.id])}
    settings = {(s.variant_id, s.branch_id): s for s in await _variant_settings(db, tenant_id, [v.id for v in variants])}
    stock = await _variant_stock(db, tenant_id, product.id)
    from app.modules.currency.service import get_base_currency

    def cell(v: ProductVariant, b: Branch) -> dict:
        s = settings.get((v.id, b.id))
        own = s.price if s is not None else None
        own_w = s.wholesale_price if s is not None else None
        dw = v.wholesale_price if v.wholesale_price is not None else product.wholesale_price
        return {
            "branch_id": str(b.id),
            "wholesale_price": float(own_w) if own_w is not None else None,
            "effective_wholesale": float(own_w) if own_w is not None else (float(dw) if dw is not None else None),
            "is_available": s.is_available if s is not None else True,
            "price": float(own) if own is not None else None,
            "effective_price": float(own if own is not None else v.price),
            "stock": float(stock.get((v.id, b.id), 0)) if stock is not None else None,
        }
    return {
        "product_id": str(product.id), "name": product.name, "currency": await get_base_currency(db, tenant_id),
        "branch_stock": stock is not None,
        "branches": [{"id": str(b.id), "name": b.name, "is_main": b.is_main, "editable": _editable(user, b.id),
                      "product_hidden": bool(product_rows.get(b.id) is not None and not product_rows[b.id].is_available)}
                     for b in branches],
        "variants": [{
            "id": str(v.id), "label": variant_label(v), "sku": v.sku, "barcode": v.barcode, "attributes": v.attributes or {},
            "price": float(v.price), "cost": float(v.cost), "is_active": v.is_active,
            "wholesale_price": float(v.wholesale_price) if v.wholesale_price is not None else (float(product.wholesale_price) if product.wholesale_price is not None else None),
            "stock": float(v.stock) if stock is None else float(sum((q for (vid, _), q in stock.items() if vid == v.id), Decimal(0))),
            "branches": [cell(v, b) for b in branches],
        } for v in variants],
    }


async def set_variant_branches(db: AsyncSession, user: Any, product_id: uuid.UUID, changes: list[Any], source: str = "product") -> dict:
    """Save variant × branch changes for one product, all or nothing. Prices are above zero and not below the variant's cost;
    the same as the variant's own price means "follow it". Only branches this person may change. Recorded in History."""
    await _variant_change(db, user, product_id, changes, source)
    await db.commit()
    return await product_variant_branches(db, user, product_id)


async def _variant_change(db: AsyncSession, user: Any, product_id: uuid.UUID, changes: list[Any], source: str) -> int:
    """Apply one product's variant × branch changes (checked) and record them; the caller commits."""
    tenant_id = user.tenant_id
    await require_enabled(db, tenant_id)
    require_manage(user)
    product = (await db.execute(
        select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id).with_for_update(of=Product)
    )).unique().scalar_one_or_none()
    if product is None:
        raise NotFoundError("Product not found")
    variants = {v.id: v for v in (await db.execute(select(ProductVariant).where(ProductVariant.product_id == product.id))).scalars().all()}
    if any(c.variant_id not in variants for c in changes):
        raise NotFoundError("A variant was not found on this product")
    branches = {b.id: b for b in await _branches(db, tenant_id)}
    existing = {(s.variant_id, s.branch_id): s for s in await _variant_settings(db, tenant_id, list(variants))}
    mine = own_branches(user)
    from app.modules.currency.service import get_base_currency
    currency = await get_base_currency(db, tenant_id)
    changed: list[dict] = []
    for change in changes:
        branch = branches.get(change.branch_id)
        if branch is None:
            raise ValidationError("Choose an active branch of this business")
        if mine is not None and branch.id not in mine:
            names = ", ".join(sorted(b.name for b in branches.values() if b.id in mine)) or "your own branches"
            raise ForbiddenError(f"You can only change prices for {names}")
        variant = variants[change.variant_id]
        name = f"{product.name} ({variant_label(variant)})"
        price = change.price
        if price is not None:
            price = Decimal(str(price)).quantize(Decimal("0.01"))
            if price <= 0:
                raise ValidationError(f"Price of {name} in {branch.name} must be more than {_money(currency, Decimal(0))}. Leave it empty to use the variant's price.")
            cost = Decimal(str(variant.cost)).quantize(Decimal("0.01"))
            if price < cost:
                from app.core.cost_visibility import hiding_costs
                shown = "" if hiding_costs() else f" ({_money(currency, cost)})"
                raise ValidationError(f"Price of {name} in {branch.name} ({_money(currency, price)}) is below cost{shown}.")
            if price == Decimal(str(variant.price)).quantize(Decimal("0.01")):
                price = None
        row = existing.get((variant.id, branch.id))
        wholesale = _wholesale_change(change, row, variant.wholesale_price if variant.wholesale_price is not None else product.wholesale_price,
                                      variant.cost, f"{name} in {branch.name}", currency)
        before = (row.is_available, row.price, row.wholesale_price) if row is not None else (True, None, None)
        after = (change.is_available, price, wholesale)
        if before == after:
            continue
        if after == (True, None, None):
            await db.execute(delete(VariantBranchSetting).where(VariantBranchSetting.id == row.id))
            existing.pop((variant.id, branch.id), None)
        elif row is None:
            row = VariantBranchSetting(tenant_id=tenant_id, product_id=product.id, variant_id=variant.id, branch_id=branch.id,
                                       is_available=change.is_available, price=price, wholesale_price=wholesale, updated_by=user.id)
            db.add(row)
            existing[(variant.id, branch.id)] = row
        else:
            row.is_available, row.price, row.wholesale_price, row.updated_by = change.is_available, price, wholesale, user.id
        changed.append({"variant_id": str(variant.id), "variant": variant_label(variant), "branch_id": str(branch.id), "branch": branch.name,
                        "before": {"sold": before[0], "price": _w(before[1]), "wholesale": _w(before[2])},
                        "after": {"sold": after[0], "price": _w(after[1]), "wholesale": _w(after[2])}})
    if changed:
        from app.modules.audit.service import record_audit
        await record_audit(db, tenant_id=tenant_id, actor_user_id=user.id, actor_name=user.full_name,
                           action="product.variant_branch_price", entity_type="product", entity_id=str(product.id),
                           summary=(f"Variant branch prices for {product.name}: "
                                    + "; ".join(f"{c['variant']} · {_describe(c)}" for c in changed))[:240],
                           changes={"source": source, "product": product.name, "variants": changed})
        await _tell(db, user, str(product.id), product.name, changed, source)
    return len(changed)



# ── Bulk changes ─────────────────────────────────────────────────────────────

def _round(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


async def bulk_change(db: AsyncSession, user: Any, request: Any) -> dict:
    """Many products and variants × chosen branches at once: a fixed price, up or down by a percentage or an amount, back to
    the default, or available / not available. ``preview`` lists every cell that would change (before → after, and why one
    can't) without saving; otherwise all of it is saved, or none of it if any cell can't be. Recorded in History as a bulk change."""
    tenant_id = user.tenant_id
    await require_enabled(db, tenant_id)
    require_manage(user)
    branches = {b.id: b for b in await _branches(db, tenant_id)}
    if any(b not in branches for b in request.branch_ids):
        raise ValidationError("Choose active branches of this business")
    targets_branches = [branches[b] for b in request.branch_ids]
    products = {p.id: p for p in (await db.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.id.in_(set(request.product_ids)))
    )).unique().scalars().all()}
    if len(products) != len(set(request.product_ids)):
        raise NotFoundError("A product was not found in this business")
    variants = list((await db.execute(
        select(ProductVariant).join(Product, Product.id == ProductVariant.product_id)
        .where(Product.tenant_id == tenant_id, or_(ProductVariant.id.in_(set(request.variant_ids)),
                                                   ProductVariant.product_id.in_([p.id for p in products.values() if p.has_variants])))
    )).scalars().all())
    if any(v not in {x.id for x in variants} for v in request.variant_ids):
        raise NotFoundError("A variant was not found in this business")
    picked = set(request.variant_ids)
    picked_parents = {v.product_id for v in variants if v.id in picked}
    # A product with variants means all its variants, unless some of its variants were picked: then only those.
    variants = [v for v in variants if v.id in picked or (v.product_id in products and v.product_id not in picked_parents)]
    parents = {p.id: p for p in (await db.execute(
        select(Product).where(Product.id.in_({v.product_id for v in variants} - set(products)))
    )).unique().scalars().all()} | products
    psettings = {(x.product_id, x.branch_id): x for x in await _settings(db, tenant_id, [p.id for p in products.values() if not p.has_variants])}
    vsettings = {(x.variant_id, x.branch_id): x for x in await _variant_settings(db, tenant_id, [v.id for v in variants])}
    from app.core.cost_visibility import hiding_costs
    from app.modules.currency.service import get_base_currency
    currency = await get_base_currency(db, tenant_id)
    action, value = request.action, request.value
    if action in ("set", "increase_pct", "decrease_pct", "increase_amount", "decrease_amount") and (value is None or value < 0):
        raise ValidationError("Enter a value of 0 or more")
    if action == "decrease_pct" and value >= 100:
        raise ValidationError("A decrease must be less than 100%")

    rows: list[dict] = []

    wholesale_list = getattr(request, "channel", "retail") == "wholesale"

    def plan(product: Product, variant: ProductVariant | None, branch: Branch, setting: Any) -> None:
        if wholesale_list:  # the wholesale price list: the branch's wholesale price over the product's (or variant's) own
            base = (variant.wholesale_price if variant is not None and variant.wholesale_price is not None else product.wholesale_price)
            own = setting.wholesale_price if setting is not None else None
            if base is None and own is None and action not in ("set", "available", "unavailable"):
                if action != "reset":
                    rows.append({"product_id": str(product.id), "product": product.name, "variant_id": str(variant.id) if variant else None,
                                 "variant": variant_label(variant) if variant else None, "branch_id": str(branch.id), "branch": branch.name,
                                 "before": {"price": 0, "own": False, "sold": True}, "after": {"price": 0, "own": False, "sold": True},
                                 "set_price": None, "retail_own": None, "error": "No wholesale price set on the product"})
                return
            default = Decimal(str(base)) if base is not None else None
        else:
            default = Decimal(str(variant.price if variant else product.price))
            own = setting.price if setting is not None else None
        cost = Decimal(str(variant.cost if variant else product.cost))
        available = setting.is_available if setting is not None else True
        current = Decimal(str(own)) if own is not None else (default if default is not None else Decimal(0))
        price, sold = own, available
        if action == "set":
            price = _round(value)
        elif action in ("increase_pct", "decrease_pct"):
            price = _round(current * (1 + (value if action == "increase_pct" else -value) / 100))
        elif action in ("increase_amount", "decrease_amount"):
            price = _round(current + (value if action == "increase_amount" else -value))
        elif action == "reset":
            price = None
        else:
            sold = action == "available"
        if price is not None and default is not None and price == _round(default):
            price = None  # the same as the default: follow it
        error = None
        if not _editable(user, branch.id):
            error = f"You can't change prices in {branch.name}"
        elif price is not None and price <= 0:
            error = "The price must be more than 0"
        elif price is not None and price < _round(cost):
            error = "Below cost" + ("" if hiding_costs() else f" ({_money(currency, _round(cost))})")
        if (own, available) == (price, sold) and error is None:
            return
        rows.append({"product_id": str(product.id), "product": product.name, "variant_id": str(variant.id) if variant else None,
                     "variant": variant_label(variant) if variant else None, "branch_id": str(branch.id), "branch": branch.name,
                     "before": {"price": float(current), "own": own is not None, "sold": available},
                     "after": {"price": float(price if price is not None else (default if default is not None else 0)), "own": price is not None, "sold": sold},
                     "set_price": float(price) if price is not None else None, "error": error,
                     "retail_own": float(setting.price) if wholesale_list and setting is not None and setting.price is not None else None})

    for p in products.values():
        if not p.has_variants:
            for b in targets_branches:
                plan(p, None, b, psettings.get((p.id, b.id)))
    for v in variants:
        for b in targets_branches:
            plan(parents[v.product_id], v, b, vsettings.get((v.id, b.id)))
    if len(rows) > 5000:
        raise ValidationError("That changes more than 5,000 prices at once. Choose fewer products or branches.")
    errors = [r for r in rows if r["error"]]
    result = {"rows": rows, "changes": len(rows), "errors": len(errors),
              "products": len({r["product_id"] for r in rows}), "branches": sorted({r["branch"] for r in rows})}
    if request.preview or not rows:
        return {**result, "saved": False}
    if errors:
        first = errors[0]
        raise ValidationError(f"{len(errors)} of the changes can't be saved, e.g. {first['product']}"
                              f"{' (' + first['variant'] + ')' if first['variant'] else ''} in {first['branch']}: {first['error']}. Nothing was saved.")
    from app.modules.inventory.schemas.branch_pricing import BranchPriceChange, VariantBranchChange
    def _set(r: dict) -> Decimal | None:
        return Decimal(str(r["set_price"])) if r["set_price"] is not None else None
    # Retail list: set the price, leave wholesale as it is. Wholesale list: set the wholesale price, keep the retail one.
    simple = [BranchPriceChange(product_id=uuid.UUID(r["product_id"]), branch_id=uuid.UUID(r["branch_id"]), is_available=r["after"]["sold"],
                                **({"keep_price": True, "wholesale_price": _set(r)} if wholesale_list else {"price": _set(r)}))
              for r in rows if r["variant_id"] is None]
    if simple:
        await _change(db, user, simple, source="bulk", commit=False)
    by_product: dict[uuid.UUID, list[Any]] = {}
    for r in rows:
        if r["variant_id"] is not None:
            by_product.setdefault(uuid.UUID(r["product_id"]), []).append(VariantBranchChange(
                variant_id=uuid.UUID(r["variant_id"]), branch_id=uuid.UUID(r["branch_id"]), is_available=r["after"]["sold"],
                **({"price": Decimal(str(r["retail_own"])) if r["retail_own"] is not None else None, "wholesale_price": _set(r)}
                   if wholesale_list else {"price": _set(r)})))
    for product_id, changes in by_product.items():
        await _variant_change(db, user, product_id, changes, "bulk")
    await db.commit()
    return {**result, "saved": True}


# ── History ──────────────────────────────────────────────────────────────────

async def price_history(db: AsyncSession, user: Any, product_id: uuid.UUID | None, offset: int, limit: int) -> dict:
    """Every branch price and availability change (products and variants), newest first: what, where, before → after, who,
    when and from where (the table, a bulk change, the product). Read from the audit log, which is never rewritten."""
    from app.modules.audit.models import AuditLog
    tenant_id = user.tenant_id
    await require_enabled(db, tenant_id)
    require_manage(user)
    where = [AuditLog.tenant_id == tenant_id, AuditLog.action.in_(("product.branch_price", "product.variant_branch_price"))]
    if product_id is not None:
        where.append(AuditLog.entity_id == str(product_id))
    total = (await db.execute(select(func.count()).select_from(AuditLog).where(*where))).scalar_one()
    logs = list((await db.execute(select(AuditLog).where(*where).order_by(AuditLog.created_at.desc()).offset(offset).limit(limit))).scalars().all())
    names = {str(p.id): p.name for p in (await db.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.id.in_([uuid.UUID(x.entity_id) for x in logs if x.entity_id]))
    )).unique().scalars().all()}
    items = []
    for log in logs:
        c = log.changes or {}
        cells = c.get("variants") or c.get("branches") or []
        items.append({
            "id": str(log.id), "at": log.created_at.isoformat() if log.created_at else None, "by": log.actor_name,
            "product_id": log.entity_id, "product": c.get("product") or names.get(log.entity_id or "", "Product"),
            "source": SOURCES.get(c.get("source") or "inline", "Branch prices table"),
            "changes": [{"variant": x.get("variant"), "branch": x.get("branch"), "before": x.get("before"), "after": x.get("after")} for x in cells],
        })
    return {"items": items, "total": total}
