"""LOCAL DEVELOPMENT ONLY: give the demo pharmacy's stock its batches and expiry dates, so Batch and Expiry management have data to show.

    python -m scripts.seed_pharmacy_batches

Nothing is deleted and no stock figure changes: only stock that has no batch yet is given one, except a few damaged sachets that go to
quarantine. Safe to run again: a medicine that already has a batch is left alone. Expiry dates count from today. Refuses anywhere but a
local database.
"""
import asyncio
from datetime import timedelta
from decimal import Decimal

SLUG = "kigali-care-pharmacy"
NOT_MEDICINE = ("PHR-GLV100", "PHR-THERMO01", "PHR-DIA-M")  # no batch or expiry to follow
# SKU: (batch number, share of the stock, days until it expires, days since it was received). The last batch takes what is left.
BATCHES = {
    "PHR-PAR500": [("PCM-2401", "0.3", 20, 200), ("PCM-2402", "1", 400, 40)],
    "PHR-AMX500": [("AMX-1177", "0.4", 45, 180), ("AMX-1180", "1", 300, 30)],
    "PHR-MET500": [("MET-0611", "0.5", 80, 150), ("MET-0702", "1", 540, 25)],
    "PHR-COUGH100": [("CS-0906", "0.2", -6, 300), ("CS-1010", "1", 420, 35)],
    "PHR-VITC1000": [("VTC-0101", "1", -2, 320)],
    "PHR-INS100": [("INS-0312", "0.4", 12, 90), ("INS-0420", "1", 210, 20)],
    "PHR-SAL100": [("SAL-0575", "1", 75, 160)],
    "PHR-ORS001": [("ORS-0833", "1", 600, 45)],
    "PHR-ANT500": [("ANT-0288", "1", 365, 60)],
}
DAMAGED = ("ORS-0833", Decimal(5), "Sachets torn in the store")


async def main() -> None:
    from app.core.config import settings
    if settings.ENVIRONMENT != "local" or not any(h in str(settings.DATABASE_URL) for h in ("@localhost", "@127.0.0.1", "@[::1]")):
        raise SystemExit("Refusing: this only runs with ENVIRONMENT=local against a database on this computer.")
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    import app.main  # noqa: F401 - registers every model
    from app.core.database import AsyncSessionLocal
    from app.modules.inventory.models.batch import InventoryBatch
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.models.supplier import Supplier
    from app.modules.inventory.schemas.batch import LotInput
    from app.modules.inventory.service import lot_control, lots
    from app.modules.tenants.models import Role, Tenant, User
    async with AsyncSessionLocal() as db:
        tenant = (await db.execute(select(Tenant).where(Tenant.slug == SLUG))).scalar_one_or_none()
        if tenant is None:
            raise SystemExit("The demo pharmacy isn't in this database. Run python -m scripts.seed first.")
        admin = (await db.execute(select(User).where(User.tenant_id == tenant.id, User.email == "admin@kigalicarepharmacy.rw")
                                  .options(selectinload(User.role_rel).selectinload(Role.permissions)))).unique().scalar_one()
        suppliers = (await db.execute(select(Supplier).where(Supplier.tenant_id == tenant.id).order_by(Supplier.name))).scalars().all()
        products = {p.sku: p for p in (await db.execute(select(Product).where(Product.tenant_id == tenant.id))).unique().scalars()}
        have = set((await db.execute(select(InventoryBatch.product_id).where(InventoryBatch.tenant_id == tenant.id))).scalars())
        today, made = await lots.business_today(db, tenant.id), {}
        for sku in NOT_MEDICINE:
            if sku in products and products[sku].id not in have:
                products[sku].tracks_expiry = False
        for n, (sku, wanted) in enumerate(BATCHES.items()):
            product = products.get(sku)
            if product is None or product.id in have or (product.stock or 0) <= 0:
                continue
            product.tracks_expiry = True
            left = Decimal(str(product.stock))
            for i, (number, share, days, ago) in enumerate(wanted):
                quantity = left if i == len(wanted) - 1 else min(left, Decimal(int(Decimal(str(product.stock)) * Decimal(share))))
                if quantity <= 0:
                    continue
                batch = await lots.record_existing(
                    db, tenant.id, product, LotInput(batch_number=number, quantity=quantity, expiry_date=today + timedelta(days=days),
                                                     manufactured_date=today - timedelta(days=ago + 60)),
                    unit_cost=product.cost, supplier_id=suppliers[n % len(suppliers)].id if suppliers else None, user_id=admin.id)
                batch.received_at -= timedelta(days=ago)
                made[number], left = batch, left - quantity
                await db.flush()
        if DAMAGED[0] in made:
            await lot_control.quarantine(db, admin, made[DAMAGED[0]].id, reason="damaged", note=DAMAGED[2], quantity=DAMAGED[1])
        await db.commit()
        print(f"{len(made)} batches added to {tenant.name}." if made else "Nothing to do: the medicines already have batches.")


if __name__ == "__main__":
    asyncio.run(main())
