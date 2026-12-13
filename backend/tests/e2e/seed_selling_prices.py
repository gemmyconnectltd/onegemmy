"""Seed for the selling-prices browser flow (frontend/e2e/selling-prices.spec.ts). LOCAL DATABASES ONLY.

Creates a throwaway business "QA E2E Prices <nonce>" (wholesale and branch prices on) with branches Main and Kigali, an owner with
a random password, and Aluminium Foil (2,000 a piece; Carton of 6 at 11,000, 11,500 in Kigali; 600 in stock). Prints the login
and ids as JSON for the browser test. Sends no email. Run: uv run python -m tests.e2e.seed_selling_prices
"""
import asyncio
import json
import secrets
import uuid

from app.core.config import settings


async def main() -> None:
    if not any(host in settings.DATABASE_URL for host in ("@localhost", "@127.0.0.1", "@[::1]")):
        raise SystemExit("Refusing: this seed only runs against a local database")
    import app.main  # noqa: F401 - registers every model, as the server does
    from app.core.database import AsyncSessionLocal
    from app.core.security import hash_password
    from app.modules.accounting.service.account import seed_default_accounts
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.models.unit import Unit
    from app.modules.inventory.schemas.product import ProductCreate
    from app.modules.inventory.service import packaging, prices
    from app.modules.inventory.service import product as products
    from app.modules.tenants.models import Branch, Tenant, User
    from app.modules.tenants.service.role import seed_default_roles

    nonce = secrets.token_hex(4)
    password = f"E2e-{secrets.token_urlsafe(12)}-9"
    async with AsyncSessionLocal() as db:
        t = Tenant(name=f"QA E2E Prices {nonce}", slug=f"qa-e2e-{nonce}", currency="RWF", is_active=True, subscription_status="active",
                   wholesale=True, branch_pricing=True, branch_pricing_self_service=True)
        db.add(t)
        await db.flush()
        owner = User(tenant_id=t.id, email=f"qa-e2e-{nonce}@example.com", full_name="QA E2E Owner", role="owner", is_superuser=True,
                     is_active=True, hashed_password=hash_password(password))
        main, kigali = Branch(tenant_id=t.id, name="Main", is_main=True), Branch(tenant_id=t.id, name="Kigali")
        piece, carton = Unit(tenant_id=t.id, name="Piece"), Unit(tenant_id=t.id, name="Carton")
        db.add_all([owner, main, kigali, piece, carton])
        await db.flush()
        await seed_default_roles(db, t.id)
        await seed_default_accounts(db, t.id)
        foil = await products.create_product(db, t.id, ProductCreate(name="QA Aluminium Foil", price=2000, cost=1000, stock=0, min_stock=0,
                                                                     unit_id=piece.id), owner)
        listed = await packaging.create(db, t.id, owner, foil.id, {"name": "Carton", "unit_id": carton.id, "units_per_package": 6, "retail_price": 11000})
        pack = next(p for p in listed["packages"] if p["name"] == "Carton")
        (await db.get(Product, foil.id)).stock = 600
        await prices.set_price(db, t.id, owner, product_id=foil.id, packaging_id=uuid.UUID(str(pack["id"])), branch_id=kigali.id, mode="retail", amount=11500)
        await db.commit()
        print(json.dumps({"email": owner.email, "password": password, "tenant_id": str(t.id), "main_id": str(main.id),
                          "kigali_id": str(kigali.id), "product": "QA Aluminium Foil"}))


if __name__ == "__main__":
    asyncio.run(main())
