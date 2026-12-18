"""Throwaway local business for checking the refill choice: water, 20 L jerrican (returnable) linked to a 20 L refill."""
import asyncio
import contextlib
import io
import json
import uuid

from tests.e2e import seed_industry_screens as seed


async def run():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        await seed.main("water")
    info = json.loads(buf.getvalue().strip().splitlines()[-1])
    from app.core.database import AsyncSessionLocal
    from app.modules.inventory.models.product import Product
    from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile
    from sqlalchemy import select
    tid = uuid.UUID(info["tenant_id"])
    async with AsyncSessionLocal() as db:
        full = Product(tenant_id=tid, name="Water 20 L jerrican", sku=f"W20-{uuid.uuid4().hex[:4]}", price=3000, cost=900, stock=12, item_type="finished_good")
        refill = Product(tenant_id=tid, name="Water 20 L refill", sku=f"W20R-{uuid.uuid4().hex[:4]}", price=800, cost=200, stock=30, item_type="finished_good")
        db.add_all([full, refill]); await db.flush()
        db.add(ManufacturingSkuProfile(tenant_id=tid, product_id=refill.id, container_model="customer_owned", is_returnable=False, batch_tracking=False,
                                       nominal_volume_ml=20000))
        db.add(ManufacturingSkuProfile(tenant_id=tid, product_id=full.id, container_model="returnable", is_returnable=True, batch_tracking=False,
                                       container_asset_type="Jerrican", nominal_volume_ml=20000, refill_product_id=refill.id))
        await db.commit()
    print(json.dumps(info))

if __name__ == "__main__":
    asyncio.run(run())
