"""Why does a product cost what it does? Read-only: prints its cost and stock now, every recorded change of its cost (who, when, from
what to what), how its stock came in (production, purchases, adjustments, typed stock), and what its approved recipe makes it for today.

On the VPS (inside the backend container):
  docker exec <backend-container> uv run python -m scripts.cost_history --business "Fly Investment" --product "18.9 Litre"
Locally:
  cd backend && .venv/bin/python -m scripts.cost_history --business "Fly Investment" --product "18.9 Litre"

The transaction is read-only (enforced by the database): nothing is changed.
"""
import argparse
import asyncio
from decimal import Decimal

from sqlalchemy import func, select, text

import app.main  # noqa: F401 — register models without starting the server
from app.core.database import AsyncSessionLocal, engine
from app.modules.audit.models.audit import AuditLog
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.warehouse import StockMovement
from app.modules.tenants.models import Tenant


async def main(business: str, product_name: str) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        tenants = (await db.execute(select(Tenant).where(Tenant.name.ilike(f"%{business}%")))).scalars().all()
        if len(tenants) != 1:
            print(f"{len(tenants)} businesses match {business!r}: {[t.name for t in tenants]}. Give a more exact name.")
            return
        tenant = tenants[0]
        products = (await db.execute(select(Product).where(Product.tenant_id == tenant.id, Product.name.ilike(f"%{product_name}%")))).scalars().all()
        if not products:
            print(f"No product like {product_name!r} in {tenant.name}.")
            return
        for p in products:
            print(f"\n=== {tenant.name} › {p.name} ({p.sku}) — type {p.item_type}")
            print(f"Cost now {Decimal(str(p.cost)):,} · selling price {Decimal(str(p.price)):,} · stock {Decimal(str(p.stock)):,}"
                  f" · stock value {Decimal(str(p.cost)) * Decimal(str(p.stock)):,.2f}")
            print("\n-- Cost changes recorded (created / price changes):")
            audits = (await db.execute(select(AuditLog).where(AuditLog.tenant_id == tenant.id, AuditLog.entity_type == "product",
                                                              AuditLog.entity_id == str(p.id),
                                                              AuditLog.action.in_(("product.created", "product.price", "product.adjusted")))
                                       .order_by(AuditLog.created_at))).scalars().all()
            for a in audits:
                ch = a.changes or {}
                before, after = (ch.get("before") or {}), (ch.get("after") or {})
                if a.action == "product.created" or "cost" in after or "stock" in after:
                    print(f"  {a.created_at:%Y-%m-%d %H:%M} {a.action:17} by {a.actor_name or '?':20} "
                          f"cost {before.get('cost', '—')} → {after.get('cost', '—')} · stock {before.get('stock', '—')} → {after.get('stock', '—')}")
            if not audits:
                print("  none recorded")
            print("\n-- How stock came in and went out (by movement type):")
            rows = (await db.execute(select(StockMovement.movement_type, StockMovement.reference_type, func.count(), func.sum(StockMovement.quantity),
                                            func.min(StockMovement.created_at), func.max(StockMovement.created_at))
                                     .where(StockMovement.tenant_id == tenant.id, StockMovement.product_id == p.id)
                                     .group_by(StockMovement.movement_type, StockMovement.reference_type)
                                     .order_by(func.min(StockMovement.created_at)))).all()
            for kind, ref, n, qty, first, last in rows:
                print(f"  {kind:16} {ref or '':16} {n:5} movements · {Decimal(str(qty or 0)):>12,} units · {first:%Y-%m-%d} → {last:%Y-%m-%d}")
            if not rows:
                print("  no movements recorded (stock was typed in, before the stock ledger was opened)")
            try:
                from app.modules.manufacturing.service.bom_engine import approved_for, cost_estimate
                bom = await approved_for(db, tenant.id, p.id)
                if bom is not None:
                    est = await cost_estimate(db, tenant.id, bom)
                    print(f"\n-- Approved recipe '{bom.name}' v{bom.version} makes one unit for "
                          f"{est.get('cost_per_good_unit') or est.get('unit_cost')} today (materials at their current cost).")
                else:
                    print("\n-- No approved recipe: the cost was typed in or comes from purchases.")
            except Exception as exc:  # noqa: BLE001 — the report still prints the rest
                print(f"\n-- Recipe cost could not be read: {exc}")
    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--business", required=True)
    parser.add_argument("--product", required=True)
    args = parser.parse_args()
    asyncio.run(main(args.business, args.product))
