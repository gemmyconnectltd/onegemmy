"""Seed for the industry words browser check (frontend/e2e/industry-words.spec.ts). LOCAL DATABASES ONLY.

Creates a throwaway manufacturing business "QA E2E <industry> <nonce>" with demo data that matches the industry (water: a 500 ml
bottle from preforms and caps; bakery: bread from flour and yeast; furniture: a chair from legs and a seat board), one approved recipe
and its product details, and an owner with a random password. Prints the login as JSON. Sends no email.
Run: .venv/bin/python -m tests.e2e.seed_industry_screens water|bakery|furniture
"""
import asyncio
import json
import secrets
import sys
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from app.core.config import settings

DEMO = {  # finished product, its price, (material, cost, quantity per unit), product details
    "water": ("Still water 500 ml", 500, [("Preform 500 ml", 60, "1"), ("Cap", 15, "1"), ("Label", 10, "1")],
              {"nominal_volume_ml": Decimal(500), "packaging_type": "PET", "container_model": "non_returnable", "expiry_policy_days": 365}),
    "bakery": ("White bread", 1500, [("Flour (kg)", 800, "0.5"), ("Yeast (kg)", 4000, "0.01"), ("Sugar (kg)", 1200, "0.02")],
               {"expiry_policy_days": 4, "batch_tracking": True}),
    "furniture": ("Dining chair", 45000, [("Chair leg", 2500, "4"), ("Seat board", 9000, "1"), ("Screws (box)", 1500, "1")],
                  {"batch_tracking": False}),
}


async def main(industry: str) -> None:
    if not any(host in settings.DATABASE_URL for host in ("@localhost", "@127.0.0.1", "@[::1]")):
        raise SystemExit("Refusing: this seed only runs against a local database")
    import app.main  # noqa: F401 - registers every model, as the server does
    from app.core.database import AsyncSessionLocal
    from app.core.security import hash_password
    from app.modules.accounting.service.account import seed_default_accounts
    from app.modules.inventory.models.product import Product
    from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem
    from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile
    from app.modules.manufacturing.service import settings as mfg_settings
    from app.modules.tenants.models import Branch, Tenant, User
    from app.modules.tenants.service.role import seed_default_roles

    fg_name, fg_price, materials, details = DEMO[industry]
    nonce = secrets.token_hex(4)
    password = f"E2e-{secrets.token_urlsafe(12)}-9"
    async with AsyncSessionLocal() as db:
        t = Tenant(name=f"QA E2E {industry} {nonce}", slug=f"qa-e2e-{industry}-{nonce}", currency="RWF", is_active=True,
                   subscription_status="active", features={"manufacturing": True})
        db.add(t)
        await db.flush()
        owner = User(tenant_id=t.id, email=f"qa-e2e-{industry}-{nonce}@example.com", full_name="QA E2E Owner", role="owner", is_superuser=True,
                     is_active=True, hashed_password=hash_password(password))
        main = Branch(tenant_id=t.id, name="Main", is_main=True)
        db.add_all([owner, main])
        await db.flush()
        await seed_default_roles(db, t.id)
        await seed_default_accounts(db, t.id)
        await mfg_settings.update_settings(db, t.id, {"industry": industry}, owner.id)
        fg = Product(tenant_id=t.id, name=fg_name, sku=f"FG-{uuid.uuid4().hex[:5].upper()}", price=fg_price, cost=0, stock=0, item_type="finished_good")
        inputs = [Product(tenant_id=t.id, name=n, sku=f"RM-{uuid.uuid4().hex[:5].upper()}", price=0, cost=c, stock=500, item_type="raw_material")
                  for n, c, _ in materials]
        db.add_all([fg, *inputs])
        await db.flush()
        db.add(ManufacturingSkuProfile(tenant_id=t.id, product_id=fg.id, **details))
        bom = BillOfMaterial(tenant_id=t.id, name=f"{fg_name} v1", version=1, status="Approved", product_id=fg.id, product_name=fg_name,
                             output_quantity=Decimal(1), approved_by=owner.id, approved_at=datetime.now(UTC))
        db.add(bom)
        await db.flush()
        for product, (_, _, q) in zip(inputs, materials, strict=True):
            db.add(BillOfMaterialItem(bom_id=bom.id, component_product_id=product.id, component_product_name=product.name, quantity_required=Decimal(q)))
        await db.commit()
        print(json.dumps({"email": owner.email, "password": password, "tenant_id": str(t.id), "main_id": str(main.id), "industry": industry}))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "water"))
