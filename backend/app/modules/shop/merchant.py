"""Business side of Pesaa Shop (ERP › Business Settings › Online shop): the shop's settings, and which products it sells and features.
Products, prices and stock are still managed in Inventory; this only says what the shop shows. Pesaa opens the shop (Super Admin)."""
import uuid
from decimal import Decimal

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.modules.shop.models import ShopSettings
from app.modules.shop.service import SHOP_FEATURE, shop_settings

FIELDS = ("is_visible", "description", "banner_title", "banner_text", "contact_phone", "contact_email", "contact_address",
          "delivery_enabled", "delivery_fee", "delivery_note", "pickup_enabled", "pickup_branch_id", "pickup_note", "policies")


def _out(conf: ShopSettings, tenant, branches: list) -> dict:
    return {
        "opened_by_pesaa": bool((tenant.features or {}).get(SHOP_FEATURE)), "slug": tenant.slug,
        **{f: (float(getattr(conf, f) or 0) if f == "delivery_fee" else str(getattr(conf, f)) if f == "pickup_branch_id" and getattr(conf, f) else getattr(conf, f))
           for f in FIELDS},
        "branches": [{"id": str(b.id), "name": b.name} for b in branches],
        "defaults": {"phone": tenant.phone, "email": tenant.email, "address": ", ".join(filter(None, [tenant.address, tenant.city])) or None},
    }


async def _branches(db: AsyncSession, tenant_id: uuid.UUID) -> list:
    from app.modules.tenants.models import Branch
    return list((await db.execute(select(Branch).where(Branch.tenant_id == tenant_id, Branch.status == "active")
                                  .order_by(Branch.is_main.desc(), Branch.name))).scalars())


async def get_settings(db: AsyncSession, tenant) -> dict:
    return _out(await shop_settings(db, tenant.id), tenant, await _branches(db, tenant.id))


async def save_settings(db: AsyncSession, tenant, user_id: uuid.UUID, data) -> dict:
    branches = await _branches(db, tenant.id)
    updates = data.model_dump(exclude_unset=True)
    if updates.get("pickup_branch_id") and updates["pickup_branch_id"] not in {b.id for b in branches}:
        raise ValidationError("Choose one of your active branches for pickup")
    if "delivery_fee" in updates and (updates["delivery_fee"] is None or Decimal(str(updates["delivery_fee"])) < 0):
        raise ValidationError("The delivery fee can't be negative")
    if any(key in updates and updates[key] is None for key in ("is_visible", "delivery_enabled", "pickup_enabled")):
        raise ValidationError("Switch it on or off")
    current = await shop_settings(db, tenant.id)
    if not updates.get("delivery_enabled", current.delivery_enabled) and not updates.get("pickup_enabled", current.pickup_enabled):
        raise ValidationError("Offer delivery, pickup or both, so customers can receive their orders")
    conf = await db.get(ShopSettings, tenant.id)
    if conf is None:
        conf = ShopSettings(tenant_id=tenant.id, is_visible=True, delivery_enabled=True, delivery_fee=Decimal(0), pickup_enabled=False)
        db.add(conf)
    for key, value in updates.items():
        setattr(conf, key, (value.strip() or None) if isinstance(value, str) else value)
    conf.updated_by = user_id
    await db.commit()
    return _out(conf, tenant, branches)


async def list_products(db: AsyncSession, tenant_id: uuid.UUID, *, q: str | None, only: str | None, offset: int, limit: int) -> tuple[list[dict], int]:
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.schemas.product import SALEABLE_ITEM_TYPES
    where = [Product.tenant_id == tenant_id, Product.is_active.is_(True), Product.item_type.in_(SALEABLE_ITEM_TYPES)]
    if q and q.strip():
        term = f"%{q.strip()}%"
        where.append(or_(Product.name.ilike(term), Product.sku.ilike(term), Product.barcode.ilike(term)))
    if only == "online":
        where.append(Product.sell_online.is_(True))
    elif only == "hidden":
        where.append(Product.sell_online.is_(False))
    elif only == "featured":
        where.append(Product.featured_online.is_(True))
    total = (await db.execute(select(func.count(Product.id)).where(*where))).scalar_one()
    rows = (await db.execute(select(Product).where(*where).order_by(Product.name).offset(offset).limit(limit))).unique().scalars().all()
    return [{"id": str(p.id), "name": p.name, "sku": p.sku, "image_url": p.image_url, "price": float(p.price or 0),
             "category": p.category.name if p.category else None, "sell_online": p.sell_online, "featured_online": p.featured_online}
            for p in rows], total


async def set_products(db: AsyncSession, tenant_id: uuid.UUID, product_ids: list[uuid.UUID], sell_online: bool | None,
                       featured_online: bool | None) -> int:
    from app.modules.inventory.models.product import Product
    values: dict = {}
    if sell_online is not None:
        values["sell_online"] = sell_online
        if not sell_online:
            values["featured_online"] = False  # a product the shop doesn't sell isn't featured either
    if featured_online is not None:
        values["featured_online"] = featured_online
        if featured_online:
            values["sell_online"] = True
    if not values or not product_ids:
        raise ValidationError("Choose products and what to change")
    result = await db.execute(update(Product).where(Product.tenant_id == tenant_id, Product.id.in_(product_ids)).values(**values))
    await db.commit()
    return result.rowcount or 0
