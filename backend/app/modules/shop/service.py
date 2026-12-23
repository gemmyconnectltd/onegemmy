"""Pesaa Shop: the public online shop of a business (ecommerce/ app).

- A shop is found by the business's URL name (Tenant.slug, or an old slug kept in TenantSlugAlias). It is open only when Pesaa has
  switched it on (Tenant.features["online_shop"]), the business has not hidden it (ShopSettings.is_visible) and the business is
  active, not suspended and not archived.
- The catalogue is the business's own active, saleable products marked "sell online", priced by the same rule as every sale
  (unit_price.resolve) for the shop's branch (the main branch), with that branch's stock (its selling warehouse; the business total
  without warehouses) less what open shop orders have already asked for, so the shop never offers the same unit twice.
- An order is an ordinary sales order (create_order) saved as Pending: prices and VAT are set by the server, no stock or money moves,
  and the business completes it in Sales when it is paid and handed over. client_order_id ("shop:<checkout id>") makes a repeated
  submit return the same order. How it reaches the customer (delivery or pickup) is kept in ShopOrder. A delivery fee is paid to the
  business on delivery, on top of the order: Pesaa sales have no delivery-charge line (a service line would need stock).
"""
import hashlib
import hmac
import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import NotFoundError, ValidationError
from app.modules.shop.models import ShopOrder, ShopSettings

SHOP_FEATURE = "online_shop"
CLIENT_PREFIX = "shop:"
OPEN_STATUSES = ("Pending", "Awaiting Approval")
MAX_SCAN = 2000  # products considered for one catalogue query (filtering and sorting by price happen after pricing)
SORTS = ("newest", "price_asc", "price_desc", "name")


def is_open(tenant) -> bool:
    return bool((tenant.features or {}).get(SHOP_FEATURE)) and bool(tenant.is_active) and tenant.archived_at is None and tenant.suspended_at is None


async def shop_settings(db: AsyncSession, tenant_id: uuid.UUID) -> ShopSettings:
    """The business's shop settings; the defaults (delivery on, no fee, pickup off) when none are saved yet. Never added to the session."""
    row = await db.get(ShopSettings, tenant_id)
    return row if row is not None else ShopSettings(tenant_id=tenant_id, is_visible=True, delivery_enabled=True, delivery_fee=Decimal(0),
                                                    pickup_enabled=False)


async def shop_tenant(db: AsyncSession, slug: str):
    from app.modules.tenants.models import Tenant, TenantSlugAlias
    key = (slug or "").strip().lower()
    tenant = (await db.execute(select(Tenant).where(Tenant.slug == key))).scalar_one_or_none()
    if tenant is None:
        owner = (await db.execute(select(TenantSlugAlias.tenant_id).where(TenantSlugAlias.slug == key))).scalar_one_or_none()
        tenant = await db.get(Tenant, owner) if owner else None
    if tenant is None or not is_open(tenant) or not (await shop_settings(db, tenant.id)).is_visible:
        raise NotFoundError("This shop doesn't exist or isn't open")
    return tenant


async def _branch_id(db: AsyncSession, tenant_id: uuid.UUID) -> uuid.UUID | None:
    from app.modules.tenants.models import Branch
    return (await db.execute(select(Branch.id).where(Branch.tenant_id == tenant_id, Branch.status == "active")
                             .order_by(Branch.is_main.desc(), Branch.created_at).limit(1))).scalar_one_or_none()


async def _pickup_branch(db: AsyncSession, tenant_id: uuid.UUID, conf: ShopSettings):
    from app.modules.tenants.models import Branch
    wanted = conf.pickup_branch_id or await _branch_id(db, tenant_id)
    branch = await db.get(Branch, wanted) if wanted else None
    return branch if branch is not None and branch.tenant_id == tenant_id and branch.status == "active" else None


async def business(db: AsyncSession, tenant) -> dict:
    conf = await shop_settings(db, tenant.id)
    pickup = await _pickup_branch(db, tenant.id, conf) if conf.pickup_enabled else None
    return {
        "name": tenant.name, "slug": tenant.slug, "logo_url": tenant.logo_url, "brand_color": tenant.brand_color,
        "description": conf.description, "banner": {"title": conf.banner_title, "text": conf.banner_text} if conf.banner_title else None,
        "phone": conf.contact_phone or tenant.phone, "email": conf.contact_email or tenant.email,
        "address": conf.contact_address or ", ".join(filter(None, [tenant.address, tenant.city])) or None,
        "city": tenant.city, "country": tenant.country, "industry": tenant.industry, "currency": tenant.currency,
        "policies": conf.policies,
        # Prices shown include VAT unless the business adds VAT on top (then checkout shows it).
        "vat_added": bool(tenant.vat_enabled) and tenant.vat_pricing_mode == "exclusive",
        "delivery": {"enabled": conf.delivery_enabled, "fee": float(conf.delivery_fee or 0), "note": conf.delivery_note},
        "pickup": {"enabled": pickup is not None, "branch": pickup.name if pickup else None,
                   "location": pickup.location if pickup else None, "note": conf.pickup_note},
    }


async def categories(db: AsyncSession, tenant) -> list[dict]:
    from app.modules.inventory.models.category import Category
    from app.modules.inventory.models.product import Product
    rows = (await db.execute(
        await _visible(db, tenant, select(Category.id, Category.name, func.count(Product.id)).join(Product, Product.category_id == Category.id)
                       .where(Category.tenant_id == tenant.id, *_saleable(tenant.id)).group_by(Category.id, Category.name).order_by(Category.name)))).all()
    return [{"id": str(i), "name": n, "products": c} for i, n, c in rows]


# ── Catalogue ───────────────────────────────────────────────────────────────────────────────────────────────────────

async def reserved(db: AsyncSession, tenant_id: uuid.UUID, product_ids, exclude_order: uuid.UUID | None = None) -> dict:
    """{(product, variant): base quantity} asked for by open shop orders: not yet sold, but no longer offered online."""
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    ids = list(product_ids)
    if not ids:
        return {}
    stmt = (select(OrderItem.product_id, OrderItem.variant_id, func.sum(OrderItem.quantity)).join(Order, Order.id == OrderItem.order_id)
            .where(Order.tenant_id == tenant_id, Order.client_order_id.startswith(CLIENT_PREFIX), Order.status.in_(OPEN_STATUSES),
                   Order.archived_at.is_(None), OrderItem.product_id.in_(ids))
            .group_by(OrderItem.product_id, OrderItem.variant_id))
    if exclude_order is not None:
        stmt = stmt.where(Order.id != exclude_order)
    return {(p, v): Decimal(str(q or 0)) for p, v, q in (await db.execute(stmt)).all()}


class _Catalogue:
    """Prices and online stock of some products in the shop's branch."""

    def __init__(self, tenant, branch_id, rows, stock, held, by_branch):
        self.tenant, self.branch_id, self.rows, self.stock, self.held, self.by_branch = tenant, branch_id, rows, stock, held, by_branch

    @classmethod
    async def load(cls, db: AsyncSession, tenant, products: list):
        from app.modules.inventory.service.branch_pricing import is_enabled
        from app.modules.inventory.service.branch_stock import (
            NoBranchWarehouse,
            selling_warehouse,
            stock_in,
        )
        from app.modules.inventory.service.prices import rows_for
        from app.modules.sales.service.unit_price import PriceRow
        branch_id = await _branch_id(db, tenant.id)
        ids = {p.id for p in products}
        rows: dict = {}
        for row in await rows_for(db, tenant.id, ids, branch_id):
            rows.setdefault(row.product_id, []).append(PriceRow.of(row))
        try:
            warehouse = await selling_warehouse(db, tenant.id, branch_id)
            stock = await stock_in(db, tenant.id, {warehouse}) if warehouse else None
        except NoBranchWarehouse:
            stock = {}
        return cls(tenant, branch_id, rows, stock, await reserved(db, tenant.id, ids), branch_id is not None and await is_enabled(db, tenant.id))

    def price(self, product, *, variant_id=None, packaging_id=None, units_per_package=None) -> Decimal | None:
        from app.modules.inventory.service.prices import places_for
        from app.modules.sales.service.unit_price import resolve
        got = resolve(self.rows.get(product.id, []), mode="retail", branch_id=self.branch_id, at=datetime.now(UTC),
                      branch_prices=self.by_branch, variant_id=variant_id, packaging_id=packaging_id, units_per_package=units_per_package)
        if got is None or got.amount <= 0:
            return None
        return Decimal(got.amount) / (Decimal(10) ** places_for(self.tenant.currency))

    def _have(self, product, variant) -> Decimal:
        key = (product.id, variant.id if variant else None)
        if self.stock is None:
            own = Decimal(str((variant or product).stock or 0))
        else:
            own = self.stock.get(key, Decimal(0))
        return own - self.held.get(key, Decimal(0))

    def on_hand(self, product, variant=None) -> float | None:
        """Units that can still be ordered online (services too: Pesaa counts their stock when a sale is completed)."""
        if variant is not None or not product.has_variants:
            return max(0.0, float(self._have(product, variant)))
        return max(0.0, float(sum((max(Decimal(0), self._have(product, v)) for v in product.variants if v.is_active), Decimal(0))))


def _num(value) -> float | None:
    return None if value is None else float(value)


def _variant_label(variant) -> str:
    return " / ".join(str(x) for x in (variant.attributes or {}).values()) or (variant.sku or "Option")


def _options(product, cat: _Catalogue) -> tuple[list[dict], list[dict]]:
    variants = []
    for v in product.variants:
        if v.is_active:
            variants.append({"id": str(v.id), "name": _variant_label(v), "sku": v.sku, "price": _num(cat.price(product, variant_id=v.id)),
                             "available": cat.on_hand(product, v), "image_url": v.image_url})
    packages = []
    if not product.has_variants:
        for p in product.packages:
            if p.can_sell and p.is_active:
                size = Decimal(str(p.units_per_package))
                packages.append({"id": str(p.id), "name": p.name, "units_per_package": float(size),
                                 "price": _num(cat.price(product, packaging_id=p.id, units_per_package=size))})
    return variants, packages


def _card(product, cat: _Catalogue, full: bool = False) -> dict:
    variants, packages = _options(product, cat)
    if product.has_variants:
        priced = [v for v in variants if v["price"] is not None]
        price = min((v["price"] for v in priced), default=None)
        counts = [v["available"] for v in priced]
        available = None if any(c is None for c in counts) else sum(counts)
    else:
        price = _num(cat.price(product))
        available = cat.on_hand(product)
    unit = product.sale_unit or product.unit
    priced_packs = [p for p in packages if p["price"] is not None]
    out = {"id": str(product.id), "name": product.name, "sku": product.sku, "price": price, "available": available,
           "purchasable": price is not None and (available is None or available > 0),
           "image_url": product.image_url or next((v["image_url"] for v in variants if v["image_url"]), None),
           "category": {"id": str(product.category_id), "name": product.category.name} if product.category else None,
           "has_variants": bool(product.has_variants and variants), "variant_count": len(variants), "unit": unit.name if unit else None,
           "packages": [f"{p['name']} of {p['units_per_package']:g}" for p in priced_packs], "featured": bool(product.featured_online),
           "whole_units": not product.sale_by_weight}
    if full:
        out |= {"description": product.description, "barcode": product.barcode, "images": _images(product), "variants": variants,
                "packages_detail": priced_packs}
    return out


def _images(product) -> list[str]:
    out = [product.image_url] if product.image_url else []
    for image in sorted(getattr(product, "_shop_images", []), key=lambda i: i.position):
        if image.url not in out:
            out.append(image.url)
    return out


def _saleable(tenant_id: uuid.UUID) -> list:
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.schemas.product import SALEABLE_ITEM_TYPES
    return [Product.tenant_id == tenant_id, Product.is_active.is_(True), Product.sell_online.is_(True), Product.item_type.in_(SALEABLE_ITEM_TYPES)]


async def _visible(db: AsyncSession, tenant, stmt):
    """Products hidden in the shop's branch (branch prices) are left out."""
    from app.modules.inventory.service.branch_pricing import is_enabled, not_hidden_at
    branch_id = await _branch_id(db, tenant.id)
    if branch_id is not None and await is_enabled(db, tenant.id):
        stmt = stmt.where(not_hidden_at(tenant.id, branch_id))
    return stmt


async def _rows(db: AsyncSession, tenant, *where, order=None, limit: int = MAX_SCAN) -> list:
    from app.modules.inventory.models.product import Product
    stmt = select(Product).where(*_saleable(tenant.id), *where).order_by(*(order or (Product.created_at.desc(), Product.name))).limit(limit)
    return list((await db.execute(await _visible(db, tenant, stmt))).unique().scalars().all())


async def products(db: AsyncSession, tenant, *, q: str | None = None, category_id: uuid.UUID | None = None, ids: list[uuid.UUID] | None = None,
                   min_price: float | None = None, max_price: float | None = None, in_stock: bool = False, featured: bool = False,
                   sort: str = "newest", offset: int = 0, limit: int = 24) -> tuple[list[dict], int]:
    """Search (name, SKU, barcode), filter (category, price range, in stock, featured), sort (newest, price, name) and page."""
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.models.variant import ProductVariant
    where = []
    if q and q.strip():
        term = f"%{q.strip()}%"
        # A variant's SKU or barcode finds its product (the product itself is still limited to this business below).
        variant_hit = select(ProductVariant.product_id).where(or_(ProductVariant.sku.ilike(term), ProductVariant.barcode.ilike(term)))
        where.append(or_(Product.name.ilike(term), Product.sku.ilike(term), Product.barcode.ilike(term), Product.id.in_(variant_hit)))
    if category_id:
        where.append(Product.category_id == category_id)
    if ids is not None:
        where.append(Product.id.in_(ids))
    if featured:
        where.append(Product.featured_online.is_(True))
    rows = await _rows(db, tenant, *where)
    cat = await _Catalogue.load(db, tenant, rows)
    cards = [_card(p, cat) for p in rows]
    if min_price is not None:
        cards = [c for c in cards if c["price"] is not None and c["price"] >= min_price]
    if max_price is not None:
        cards = [c for c in cards if c["price"] is not None and c["price"] <= max_price]
    if in_stock:
        cards = [c for c in cards if c["purchasable"]]
    if sort == "name":
        cards.sort(key=lambda c: c["name"].lower())
    elif sort in ("price_asc", "price_desc"):
        priced = sorted((c for c in cards if c["price"] is not None), key=lambda c: c["price"], reverse=sort == "price_desc")
        cards = priced + [c for c in cards if c["price"] is None]
    else:  # newest first, with what can be bought ahead of what is out of stock
        cards.sort(key=lambda c: not c["purchasable"])
    return cards[offset:offset + limit], len(cards)


async def best_sellers(db: AsyncSession, tenant, limit: int = 8) -> list[dict]:
    """Most sold (completed sales, last 90 days) among what the shop sells now. Empty when there is no sales history."""
    from app.modules.inventory.models.product import Product
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    since = datetime.now(UTC) - timedelta(days=90)
    top = (await db.execute(select(OrderItem.product_id, func.sum(OrderItem.quantity).label("sold")).join(Order, Order.id == OrderItem.order_id)
                            .where(Order.tenant_id == tenant.id, Order.status == "Completed", Order.ordered_at >= since,
                                   OrderItem.product_id.is_not(None))
                            .group_by(OrderItem.product_id).order_by(func.sum(OrderItem.quantity).desc()).limit(limit * 3))).all()
    if not top:
        return []
    rank = {pid: n for n, (pid, _) in enumerate(top)}
    rows = await _rows(db, tenant, Product.id.in_(list(rank)))
    cat = await _Catalogue.load(db, tenant, rows)
    cards = sorted((_card(p, cat) for p in rows), key=lambda c: rank[uuid.UUID(c["id"])])
    return [c for c in cards if c["purchasable"]][:limit]


async def related(db: AsyncSession, tenant, product_ids: list[uuid.UUID], limit: int = 8) -> list[dict]:
    """Other products from the same categories as these (a product page's "related", a cart's "recommended")."""
    from app.modules.inventory.models.product import Product
    cats = (await db.execute(select(Product.category_id).where(Product.id.in_(product_ids), Product.tenant_id == tenant.id,
                                                               Product.category_id.is_not(None)).distinct())).scalars().all()
    if not cats:
        return []
    rows = await _rows(db, tenant, Product.category_id.in_(cats), Product.id.not_in(product_ids), limit=limit * 3)
    cat = await _Catalogue.load(db, tenant, rows)
    return [c for c in (_card(p, cat) for p in rows) if c["purchasable"]][:limit]


async def home(db: AsyncSession, tenant) -> dict:
    featured, _ = await products(db, tenant, featured=True, in_stock=True, limit=8)
    latest, _ = await products(db, tenant, in_stock=True, limit=8)
    return {"featured": featured, "best_sellers": await best_sellers(db, tenant), "latest": latest}


async def product(db: AsyncSession, tenant, product_id: uuid.UUID) -> dict:
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.models.product_image import ProductImage
    rows = await _rows(db, tenant, Product.id == product_id, limit=1)
    if not rows:
        raise NotFoundError("This product isn't in the shop")
    row = rows[0]
    row._shop_images = list((await db.execute(select(ProductImage).where(ProductImage.product_id == row.id))).scalars())
    out = _card(row, await _Catalogue.load(db, tenant, [row]), full=True)
    out["related"] = await related(db, tenant, [row.id], limit=4)
    return out


# ── Pricing a cart (quote) and placing an order ─────────────────────────────────────────────────────────────────────

def _clean_phone(value: str) -> str:
    phone = re.sub(r"[\s\-().]", "", value or "")
    if not re.fullmatch(r"\+?\d{7,15}", phone):
        raise ValidationError("Enter a valid phone number")
    return phone


async def _lines(db: AsyncSession, tenant, cart) -> list:
    """The cart as order lines, each checked (sold here, option, whole units, stock left online) and priced by the server."""
    from app.modules.inventory.models.product import Product
    from app.modules.sales.schemas.order_item import OrderItemCreate
    wanted = {line.product_id for line in cart}
    found = {p.id: p for p in await _rows(db, tenant, Product.id.in_(wanted))}
    if set(found) != wanted:
        raise ValidationError("Some items in your cart are no longer sold here. Remove them and try again.")
    cat = await _Catalogue.load(db, tenant, list(found.values()))
    seen: set = set()
    used: dict = {}
    items = []
    for line in cart:
        key = (line.product_id, line.variant_id, line.packaging_id)
        if key in seen:
            raise ValidationError("Your cart lists the same item twice. Refresh the cart and try again.")
        seen.add(key)
        product = found[line.product_id]
        variant = None
        if line.variant_id:
            variant = next((v for v in product.variants if v.id == line.variant_id and v.is_active), None)
            if variant is None:
                raise ValidationError(f"{product.name}: the option you chose is no longer sold")
        elif product.has_variants and any(v.is_active for v in product.variants):
            raise ValidationError(f"{product.name}: choose an option")
        pack = None
        if line.packaging_id:
            pack = next((p for p in product.packages if p.id == line.packaging_id and p.can_sell and p.is_active), None)
            if pack is None or variant is not None:
                raise ValidationError(f"{product.name}: that package is no longer sold")
        size = Decimal(str(pack.units_per_package)) if pack else Decimal(1)
        price = cat.price(product, variant_id=variant.id if variant else None, packaging_id=pack.id if pack else None,
                          units_per_package=size if pack else None)
        if price is None:
            raise ValidationError(f"{product.name} isn't for sale online right now")
        qty = Decimal(str(line.quantity))
        if (pack or not product.sale_by_weight) and qty != qty.to_integral_value():
            raise ValidationError(f"{product.name}: order whole units")
        have = cat.on_hand(product, variant)
        stock_key = (product.id, variant.id if variant else None)
        used[stock_key] = used.get(stock_key, Decimal(0)) + qty * size
        if have is not None and Decimal(str(have)) < used[stock_key]:
            left = Decimal(str(have)) - (used[stock_key] - qty * size)
            raise ValidationError(f"{product.name}: only {float(left / size):g} left" if left >= size else f"{product.name} is out of stock")
        name = product.name + (f" ({_variant_label(variant)})" if variant else "")
        items.append(OrderItemCreate(product_id=product.id, variant_id=variant.id if variant else None, product_name=name,
                                     variant_attributes=variant.attributes if variant else None, unit_price=float(price),
                                     quantity=float(qty), packaging_id=pack.id if pack else None,
                                     package_quantity=float(qty) if pack else None))
    return items


async def _method(db: AsyncSession, tenant, method: str) -> tuple[ShopSettings, Decimal]:
    conf = await shop_settings(db, tenant.id)
    if method == "pickup":
        if not conf.pickup_enabled or await _pickup_branch(db, tenant.id, conf) is None:
            raise ValidationError("Pickup isn't offered by this shop. Choose delivery.")
        return conf, Decimal(0)
    if not conf.delivery_enabled:
        raise ValidationError("This shop doesn't deliver. Choose pickup.")
    return conf, Decimal(str(conf.delivery_fee or 0))


async def quote(db: AsyncSession, tenant, cart, method: str) -> dict:
    """What the order will come to, priced and taxed by the server exactly as placing it does (automatic discounts aside)."""
    from app.modules.sales.service.order import _price_vat
    _, fee = await _method(db, tenant, method)
    items = await _lines(db, tenant, cart)
    tax, total, _, _ = await _price_vat(db, tenant.id, items, 0)
    subtotal = sum((Decimal(str(i.unit_price)) * Decimal(str(i.quantity)) for i in items), Decimal(0))
    return {"lines": [{"product_id": str(i.product_id), "variant_id": str(i.variant_id) if i.variant_id else None,
                       "packaging_id": str(i.packaging_id) if i.packaging_id else None, "name": i.product_name,
                       "quantity": i.quantity, "unit_price": i.unit_price,
                       "line_total": float(Decimal(str(i.unit_price)) * Decimal(str(i.quantity)))} for i in items],
            # The delivery fee is paid to the business on delivery, on top of the order (Pesaa sales have no delivery charge line).
            "subtotal": float(subtotal), "delivery_fee": float(fee), "tax": tax, "total": total, "total_payable": float(Decimal(str(total)) + fee),
            "vat_added": bool(tenant.vat_enabled) and tenant.vat_pricing_mode == "exclusive"}


def order_token(tenant_id: uuid.UUID, order_id: uuid.UUID) -> str:
    """Opens this one order's page (order ids can't be guessed or swapped)."""
    return hmac.new(settings.SECRET_KEY.encode(), f"shop-order:{tenant_id}:{order_id}".encode(), hashlib.sha256).hexdigest()[:32]


async def _entered_by(db: AsyncSession, tenant_id: uuid.UUID) -> uuid.UUID:
    """Shop orders are recorded under the business owner (else an administrator): create_order needs an active member."""
    from app.modules.tenants.models import User
    rank = func.lower(func.coalesce(User.role, ""))
    user_id = (await db.execute(select(User.id).where(User.tenant_id == tenant_id, User.is_active.is_(True))
                                .order_by((rank == "owner").desc(), (rank == "admin").desc(), User.created_at).limit(1))).scalar_one_or_none()
    if user_id is None:
        raise ValidationError("This shop can't take orders right now. Contact the business.")
    return user_id


async def customer_for(db: AsyncSession, tenant_id: uuid.UUID, name: str, phone: str, email: str | None, address: str | None):
    """The business's Customer for this phone: an existing one is reused (nothing of theirs is changed), else one is created."""
    from app.modules.sales.models.customer import Customer
    found = (await db.execute(select(Customer).where(Customer.tenant_id == tenant_id, Customer.phone == phone,
                                                     Customer.archived_at.is_(None)).limit(1))).scalar_one_or_none()
    if found is not None:
        return found
    customer = Customer(tenant_id=tenant_id, name=name, phone=phone, email=email, address=address, customer_type="individual")
    db.add(customer)
    await db.flush()
    return customer


async def place_order(db: AsyncSession, tenant, data, account=None) -> dict:
    from app.modules.sales.repository.order import OrderRepository
    from app.modules.sales.schemas.order import OrderCreate
    from app.modules.sales.service.order import create_order

    repo = OrderRepository(db)
    client_id = f"{CLIENT_PREFIX}{data.checkout_id}"
    existing = await repo.find_by_client_order_id(tenant.id, client_id)
    if existing is not None:  # the same checkout sent twice: the order already placed
        return await order_view(db, tenant, existing.id)
    # One shop order at a time per business (the lock every sale takes), so two customers can't both take the last unit.
    await repo.lock_financial_writes(tenant.id)
    existing = await repo.find_by_client_order_id(tenant.id, client_id)
    if existing is not None:
        return await order_view(db, tenant, existing.id)

    phone = _clean_phone(data.phone)
    conf, fee = await _method(db, tenant, data.method)
    if data.method == "delivery" and not (data.delivery_address and data.city):
        raise ValidationError("Enter the delivery address and city")
    items = await _lines(db, tenant, data.items)
    if account is not None and account.customer_id:
        from app.modules.sales.models.customer import Customer
        customer = await db.get(Customer, account.customer_id)
        if customer is None or customer.tenant_id != tenant.id:
            customer = await customer_for(db, tenant.id, data.full_name, phone, data.email, None)
    else:
        address = f"{data.delivery_address}, {data.city}" if data.method == "delivery" else None
        customer = await customer_for(db, tenant.id, data.full_name, phone, data.email, address)
    if account is not None and account.customer_id is None:
        account.customer_id = customer.id
    pickup = await _pickup_branch(db, tenant.id, conf) if data.method == "pickup" else None
    note = [f"Online shop order (Pesaa Shop): {'pickup at ' + pickup.name if pickup else 'delivery'}.",
            f"Customer: {data.full_name}, {phone}" + (f", {data.email}" if data.email else "")]
    if data.method == "delivery":
        note.append(f"Deliver to: {data.delivery_address}, {data.city}.")
    if fee > 0:
        note.append(f"Delivery fee to collect on delivery: {fee.normalize():f} {tenant.currency} (not included in this order's total).")
    if data.instructions:
        note.append(f"Instructions: {data.instructions}")
    lines_total = sum((Decimal(str(i.unit_price)) * Decimal(str(i.quantity)) for i in items), Decimal(0))
    # Priced by the server (pricing_channel pos + expected total): a price that changed since the quote refuses the order (409).
    order = await create_order(db, tenant.id, await _entered_by(db, tenant.id), OrderCreate(
        pricing_channel="pos", expected_lines_total=float(lines_total), status="Pending", customer_id=customer.id,
        branch_id=pickup.id if pickup else await _branch_id(db, tenant.id), notes="\n".join(note), client_order_id=client_id,
        for_delivery=data.method == "delivery", items=items), can_sell_credit=False, can_override_price=False)
    db.add(ShopOrder(order_id=order.id, tenant_id=tenant.id, account_id=account.id if account else None, method=data.method,
                     contact_name=data.full_name, contact_phone=phone, contact_email=data.email,
                     address=data.delivery_address if data.method == "delivery" else None, city=data.city if data.method == "delivery" else None,
                     instructions=data.instructions, pickup_branch_id=pickup.id if pickup else None, delivery_fee=fee))
    await db.commit()
    return await order_view(db, tenant, order.id)


# ── Orders: confirmation, tracking, history ─────────────────────────────────────────────────────────────────────────

def _payment(order) -> str:
    total, paid = float(order.total), float(order.amount_paid or 0)
    if paid <= 0.005:
        return "Unpaid"
    return "Paid" if paid >= total - 0.005 else "Partly paid"


def _timeline(order, shop: ShopOrder | None, delivery) -> list[dict]:
    """Only what has happened, from the order and its delivery records: never an invented step."""
    steps = [{"key": "placed", "label": "Order placed", "at": order.ordered_at, "done": True}]
    if order.status == "Cancelled":
        steps.append({"key": "cancelled", "label": "Cancelled", "at": None, "done": True})
        return steps
    confirmed = order.status == "Completed"
    steps.append({"key": "confirmed", "label": "Confirmed by the business", "at": None, "done": confirmed})
    if shop is not None and shop.method == "pickup":
        steps.append({"key": "ready", "label": "Collected", "at": None, "done": confirmed})
        return steps
    if delivery is not None:
        steps.append({"key": "dispatched", "label": "Out for delivery", "at": delivery.dispatched_at, "done": delivery.dispatched_at is not None})
        steps.append({"key": "delivered", "label": "Delivered" if delivery.status != "exception" else "Delivery problem: the business will contact you",
                      "at": delivery.delivered_at, "done": delivery.delivered_at is not None})
    else:
        steps.append({"key": "dispatched", "label": "Out for delivery", "at": None, "done": False})
        steps.append({"key": "delivered", "label": "Delivered", "at": None, "done": False})
    return steps


def _status(order, delivery) -> str:
    if order.status == "Cancelled":
        return "Cancelled"
    if order.status != "Completed":
        return "Waiting for confirmation"
    if delivery is None:
        return "Confirmed"
    return {"planned": "Preparing", "loaded": "Preparing", "dispatched": "Out for delivery", "delivered": "Delivered",
            "exception": "Delivery problem", "cancelled": "Confirmed"}.get(delivery.status, "Confirmed")


async def order_view(db: AsyncSession, tenant, order_id: uuid.UUID) -> dict:
    from app.modules.sales.models.delivery import Delivery
    from app.modules.sales.models.order import Order
    from app.modules.sales.models.order_item import OrderItem
    from app.modules.tenants.models import Branch
    order = (await db.execute(select(Order).where(Order.id == order_id, Order.tenant_id == tenant.id,
                                                  Order.client_order_id.startswith(CLIENT_PREFIX)))).unique().scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found")
    shop = await db.get(ShopOrder, order.id)
    lines = (await db.execute(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.created_at))).scalars().all()
    delivery = (await db.execute(select(Delivery).where(Delivery.order_id == order.id, Delivery.status != "cancelled")
                                 .order_by(Delivery.created_at.desc()).limit(1))).scalar_one_or_none()
    pickup = await db.get(Branch, shop.pickup_branch_id) if shop and shop.pickup_branch_id else None
    items = list(lines)
    return {
        "id": str(order.id), "token": order_token(tenant.id, order.id), "reference": order.order_number, "status": _status(order, delivery),
        "order_status": order.status, "payment_status": _payment(order),
        "placed_at": order.ordered_at.isoformat() if order.ordered_at else None, "currency": order.currency_code or tenant.currency,
        "business": {"name": tenant.name, "phone": tenant.phone, "slug": tenant.slug},
        "items": [{"name": i.product_name, "product_id": str(i.product_id) if i.product_id else None, "option": " / ".join(filter(None, [
                       _variant_label_from(i.variant_attributes),
                       f"{i.unit_name} of {float(i.units_per_package):g}" if i.unit_name and i.units_per_package else i.unit_name])) or None,
                   "quantity": float(i.package_quantity or i.quantity),
                   "unit_price": float(i.package_price if i.package_price is not None else i.unit_price), "line_total": float(i.line_total)}
                  for i in items],
        "subtotal": float(sum((Decimal(str(i.line_total)) for i in items), Decimal(0))),
        "delivery_fee": float(shop.delivery_fee) if shop else 0.0, "discount": float(order.discount), "tax": float(order.tax),
        "total": float(order.total), "paid": float(order.amount_paid or 0),
        "total_payable": float(Decimal(str(order.total)) + (Decimal(str(shop.delivery_fee)) if shop else Decimal(0))),
        "fulfilment": {"method": shop.method if shop else "delivery", "name": shop.contact_name if shop else None,
                       "phone": shop.contact_phone if shop else None, "email": shop.contact_email if shop else None,
                       "address": shop.address if shop else None, "city": shop.city if shop else None,
                       "instructions": shop.instructions if shop else None,
                       "pickup": {"branch": pickup.name, "location": pickup.location} if pickup else None},
        "timeline": [{**s, "at": s["at"].isoformat() if s["at"] else None} for s in _timeline(order, shop, delivery)],
    }


def _variant_label_from(attributes) -> str | None:
    return " / ".join(str(x) for x in (attributes or {}).values()) or None


async def account_orders(db: AsyncSession, tenant, account_id: uuid.UUID) -> list[dict]:
    from app.modules.sales.models.order import Order
    rows = (await db.execute(select(Order).join(ShopOrder, ShopOrder.order_id == Order.id)
                             .where(ShopOrder.tenant_id == tenant.id, ShopOrder.account_id == account_id, Order.tenant_id == tenant.id)
                             .order_by(Order.ordered_at.desc()).limit(100))).unique().scalars().all()
    return [{"id": str(o.id), "token": order_token(tenant.id, o.id), "reference": o.order_number, "placed_at": o.ordered_at.isoformat(),
             "status": _status(o, None) if o.status != "Completed" else "Confirmed", "payment_status": _payment(o), "total": float(o.total),
             "currency": o.currency_code or tenant.currency} for o in rows]
