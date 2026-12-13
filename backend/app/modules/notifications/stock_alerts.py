"""Low-stock and out-of-stock alerts, from a periodic check (never inside a sale). One summary per business per day for
each, naming the products, so a busy day never floods anyone; the reorder level is the product's own minimum."""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.inventory.models.product import Product
from app.modules.notifications.engine import publish
from app.modules.tenants.models import Tenant


async def check_tenant(db: AsyncSession, tenant_id) -> int:
    rows = (await db.execute(select(Product.name, Product.stock, Product.min_stock).where(
        Product.tenant_id == tenant_id, Product.is_active.is_(True), Product.min_stock > 0, Product.stock <= Product.min_stock)
        .order_by(Product.stock, Product.name).limit(200))).all()
    if not rows:
        return 0
    today = datetime.now(UTC).date().isoformat()
    out = [r for r in rows if float(r.stock) <= 0]
    low = [r for r in rows if float(r.stock) > 0]
    sent = 0
    for event, items, word, link in (("inventory.out_of_stock", out, "out of stock", "/inventory/reports?tab=alerts&status=out"),
                                     ("inventory.low_stock", low, "low on stock", "/inventory/reports?tab=alerts&status=low")):
        if items:
            names = ", ".join(r.name for r in items[:5]) + (f" and {len(items) - 5} more" if len(items) > 5 else "")
            sent += await publish(db, tenant_id, event, title=f"{len(items)} {'product is' if len(items) == 1 else 'products are'} {word}",
                                  body=names, dedupe=f"{event}:{today}", link=link,
                                  details=[("Products", str(len(items)))])
    return sent


async def check_all(db: AsyncSession) -> None:
    for tenant_id in (await db.execute(select(Tenant.id).where(Tenant.is_active.is_(True)))).scalars().all():
        await check_tenant(db, tenant_id)
    await db.commit()
