"""Local demo data for the manufacturing screens: a small bakery in an existing local business (default "FreshMart Grocery").

Refuses to run against anything but a local database. Uses the real services, so stock, batches, reservations and journals are consistent.
Run from backend/:  .venv/bin/python -m tests.e2e.seed_manufacturing_demo ["Business name"]
"""
import asyncio
import sys
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import select

import app.main  # noqa: F401  (registers every model)
from app.core.config import settings
from app.core.database import AsyncSessionLocal


async def main(name: str) -> None:
    host = settings.DATABASE_URL.split("@")[-1].split("/")[0]
    if not host.startswith(("localhost", "127.0.0.1")):
        raise SystemExit(f"Refusing to seed a non-local database ({host})")
    from app.modules.accounting.service.account import seed_default_accounts
    from app.modules.inventory.models.product import Product
    from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem
    from app.modules.manufacturing.models.execution import CostRate, WorkCentre
    from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile
    from app.modules.manufacturing.schemas import ProductionOrderCreate
    from app.modules.manufacturing.schemas.production_order import CostInput, IssueLine, MaterialIssue, OutputRun
    from app.modules.manufacturing.service import batches, execution, production_plans, scheduling
    from app.modules.manufacturing.service import production_order as wo
    from app.modules.manufacturing.service import settings as mfg_settings
    from app.modules.manufacturing.service.costing_rates import ensure_accounts
    from app.modules.tenants.models import Branch, Tenant, User

    async with AsyncSessionLocal() as db:
        tenant = (await db.execute(select(Tenant).where(Tenant.name == name))).scalar_one_or_none()
        if tenant is None:
            raise SystemExit(f"No business named {name!r}")
        tid = tenant.id
        await _remove_previous_demo(db, tid)
        tenant.features = {**(tenant.features or {}), "manufacturing": True}
        branch = (await db.execute(select(Branch).where(Branch.tenant_id == tid).order_by(Branch.is_main.desc()))).scalars().first()
        owner = (await db.execute(select(User).where(User.tenant_id == tid, User.role.in_(("owner", "admin"))).order_by(User.created_at))).scalars().first()
        if branch is None or owner is None:
            raise SystemExit("The business needs a branch and an owner")
        sup = User(tenant_id=tid, full_name="Demo Supervisor", email=f"demo-supervisor-{uuid.uuid4().hex[:6]}@example.com", hashed_password="!",
                   is_active=True, is_superuser=False, role="admin")
        db.add(sup)
        await db.flush()
        boss = SimpleNamespace(id=sup.id, is_superuser=True, role="admin", permissions_names=["quality:release", "work_orders:approve"])
        maker = SimpleNamespace(id=owner.id, is_superuser=True, role="owner", permissions_names=[])

        def product(pname, cost, stock, item_type, price=0, minimum=0):
            p = Product(tenant_id=tid, name=pname, sku=f"DEMO-{uuid.uuid4().hex[:5].upper()}", price=price, cost=cost, stock=stock,
                        item_type=item_type, min_stock=minimum)
            db.add(p)
            return p
        flour, sugar = product("Flour (kg)", 800, 500, "raw_material"), product("Sugar (kg)", 1200, 200, "raw_material")
        butter, eggs = product("Butter (kg)", 6000, 30, "raw_material"), product("Eggs", 120, 1000, "raw_material")
        box = product("Bakery box", 150, 600, "packaging")
        bread = product("Bread loaf", 0, 0, "finished_good", price=1500, minimum=400)
        cake = product("Chocolate cake", 0, 0, "finished_good", price=12000)
        cookies = product("Cookies pack", 0, 0, "finished_good", price=2500)
        await db.flush()
        for fg in (bread, cake):
            db.add(ManufacturingSkuProfile(tenant_id=tid, product_id=fg.id, container_model="one_way", batch_tracking=True, expiry_policy_days=5))
        await db.flush()
        await seed_default_accounts(db, tid)
        await ensure_accounts(db, tid)
        await mfg_settings.update_settings(db, tid, {k: True for k in mfg_settings.SWITCHES} | {"industry": "bakery"}, owner.id)

        def bom(fg, lines, out=1):
            b = BillOfMaterial(tenant_id=tid, name=f"{fg.name} recipe", version=1, status="Approved", product_id=fg.id, product_name=fg.name,
                               output_quantity=Decimal(out), instructions="Mix, prove, bake at 200°C, cool and pack.",
                               quality_specs="Golden crust, core 95°C, weight within 2%.", approved_by=sup.id, approved_at=datetime.now(UTC))
            db.add(b)
            return b, lines
        recipes = [bom(bread, [(flour, "0.5", 2), (sugar, "0.02", None), (box, "1", None)]),
                   bom(cake, [(flour, "0.3", None), (sugar, "0.25", None), (butter, "0.2", None), (eggs, "4", None), (box, "1", None)]),
                   bom(cookies, [(flour, "0.2", None), (sugar, "0.1", None), (butter, "0.08", None), (box, "1", None)])]
        await db.flush()
        for b, lines in recipes:
            for comp, q, wastage in lines:
                db.add(BillOfMaterialItem(bom_id=b.id, component_product_id=comp.id, component_product_name=comp.name, quantity_required=Decimal(q),
                                          wastage_percent=Decimal(wastage) if wastage else None, unit_of_measure="kg" if "(kg)" in comp.name else "pc"))
        oven = WorkCentre(tenant_id=tid, branch_id=branch.id, code="OVEN1", name="Oven line 1", kind="line", capacity_per_hour=Decimal(60),
                          working_days="1,2,3,4,5,6,7", cost_rate_per_hour=Decimal(5000))
        db.add(oven)
        labour = CostRate(tenant_id=tid, kind="labour", name="Baker", basis="per_hour", rate=Decimal(2500))
        db.add_all([labour, CostRate(tenant_id=tid, kind="overhead", name="Oven power", basis="per_unit", rate=Decimal(30), auto_apply=True)])
        await db.commit()

        async def order(fg, qty, **kw):
            return await wo.create_production_order(db, tid, ProductionOrderCreate(product_id=fg.id, quantity=qty, **kw), branch.id, actor_id=owner.id)

        async def approve(o):
            await wo.submit_production_order(db, tid, o.id, owner.id)
            await wo.approve_production_order(db, tid, o.id, boss)

        today = date.today()
        # 1. Bread: made in two runs and finished, then inspected and released.
        o1 = await order(bread, 200, scheduled_date=today - timedelta(days=3), priority="high")
        await approve(o1)
        await wo.start_production_order(db, tid, o1.id, owner.id)
        fresh1 = await wo.get_production_order(db, tid, o1.id)
        await execution.issue_materials(db, tid, o1.id, MaterialIssue(lines=[IssueLine(item_id=i.id, quantity=Decimal(str(i.quantity_required)) + Decimal(str(i.wastage_quantity or 0)))
                                                                              for i in fresh1.items]), maker)
        await execution.record_run(db, tid, o1.id, OutputRun(good_qty=95, rejected_qty=5, labour=[CostInput(rate_id=labour.id, quantity=Decimal(3))]), maker)
        await execution.record_run(db, tid, o1.id, OutputRun(good_qty=98, rejected_qty=2, finish=True, labour=[CostInput(rate_id=labour.id, quantity=Decimal(3))]), maker)
        from app.modules.inventory.models.batch import InventoryBatch
        for b in (await db.execute(select(InventoryBatch).where(InventoryBatch.production_order_id == o1.id))).unique().scalars().all():
            await batches.record_check(db, tid, b.id, {"name": "Core temperature", "stage": "finished", "acceptable_range": "≥ 95°C", "result_value": "97",
                                                       "result": "pass", "required": True}, sup.id)
            await batches.release(db, tid, b.id, boss)
        await db.commit()
        # 2. Cake: part-made, with materials issued (work in progress) and a failed inspection on its first batch.
        o2 = await order(cake, 50, scheduled_date=today, priority="urgent")
        await approve(o2)
        await wo.start_production_order(db, tid, o2.id, owner.id)
        fresh = await wo.get_production_order(db, tid, o2.id)
        await execution.issue_materials(db, tid, o2.id, MaterialIssue(lines=[IssueLine(item_id=i.id, quantity=Decimal(str(i.quantity_required)))
                                                                              for i in fresh.items]), maker)
        await execution.record_run(db, tid, o2.id, OutputRun(good_qty=18, rejected_qty=2), maker)
        cake_batch = (await db.execute(select(InventoryBatch).where(InventoryBatch.production_order_id == o2.id))).unique().scalars().first()
        await batches.record_check(db, tid, cake_batch.id, {"name": "Weight", "stage": "in_process", "acceptable_range": "1000 g ± 2%", "result_value": "940",
                                                            "result": "fail", "required": True}, sup.id)
        await db.commit()
        # 3. Bread: approved and scheduled on the oven tomorrow.
        o3 = await order(bread, 240, scheduled_date=today + timedelta(days=1))
        await approve(o3)
        start = datetime.combine(today + timedelta(days=1), datetime.min.time(), UTC).replace(hour=6)
        await scheduling.schedule_order(db, tid, o3.id, work_centre_id=oven.id, start=start, end=None, crew_size=3, actor_id=owner.id)
        await db.commit()
        # 4. Cookies: submitted but late. 5. Cookies: a draft that needs more butter than there is.
        o4 = await order(cookies, 100, scheduled_date=today - timedelta(days=2))
        await wo.submit_production_order(db, tid, o4.id, owner.id)
        await order(cookies, 500, scheduled_date=today + timedelta(days=4), priority="low")
        # A plan from demand (bread is below its minimum).
        await production_plans.create_plan(db, tid, name="Next week", notes="Bread top-up", branch_id=branch.id, actor_id=owner.id,
                                           lines=[{"product_id": bread.id, "quantity": 300, "start_date": str(today + timedelta(days=5)), "priority": "normal"}])
        await db.commit()
        print(f"Seeded the bakery demo in {name}: 5 work orders, 3 recipes, batches, a plan. All manufacturing workflows switched on.")


async def _remove_previous_demo(db, tid) -> None:
    """Remove what an earlier run of this demo created (products with DEMO- SKUs and everything hanging off them), so it can be re-run."""
    from sqlalchemy import delete, or_

    from app.modules.accounting.models import Transaction, TransactionLine
    from app.modules.inventory.models.batch import InventoryBatch
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.models.warehouse import StockMovement
    from app.modules.manufacturing.models.bom import BillOfMaterial
    from app.modules.manufacturing.models.execution import CostRate, ProductionPlan, WorkCentre
    from app.modules.manufacturing.models.production_order import ProductionOrder
    from app.modules.manufacturing.models.quality import BatchAllocation, BatchEvent, QualityCheck
    from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile
    from app.modules.tenants.models import User
    ids = list((await db.execute(select(Product.id).where(Product.tenant_id == tid, Product.sku.like("DEMO-%")))).scalars().all())
    if ids:
        orders = list((await db.execute(select(ProductionOrder.id, ProductionOrder.order_number).where(ProductionOrder.tenant_id == tid,
                                                                                                     ProductionOrder.product_id.in_(ids)))).all())
        order_ids = [o for o, _ in orders]
        refs = [f"%{o}%" for o in order_ids]
        batch_ids = list((await db.execute(select(InventoryBatch.id).where(InventoryBatch.product_id.in_(ids)))).scalars().all())
        txns = list((await db.execute(select(Transaction.id).where(Transaction.tenant_id == tid, or_(*[Transaction.client_reference.like(r) for r in refs],
                     *[Transaction.client_reference.like(f"%{b}%") for b in batch_ids])))).scalars().all()) if refs or batch_ids else []
        if txns:
            await db.execute(delete(TransactionLine).where(TransactionLine.transaction_id.in_(txns)))
            await db.execute(delete(Transaction).where(Transaction.id.in_(txns)))
        for model in (BatchAllocation, BatchEvent, QualityCheck):
            await db.execute(delete(model).where(model.batch_id.in_(batch_ids))) if batch_ids else None
        await db.execute(delete(StockMovement).where(StockMovement.product_id.in_(ids)))
        await db.execute(delete(ProductionPlan).where(ProductionPlan.tenant_id == tid, ProductionPlan.notes == "Bread top-up"))
        await db.execute(delete(ProductionOrder).where(ProductionOrder.id.in_(order_ids))) if order_ids else None
        await db.execute(delete(InventoryBatch).where(InventoryBatch.product_id.in_(ids)))
        await db.execute(delete(BillOfMaterial).where(BillOfMaterial.product_id.in_(ids)))
        await db.execute(delete(ManufacturingSkuProfile).where(ManufacturingSkuProfile.product_id.in_(ids)))
        await db.execute(delete(Product).where(Product.id.in_(ids)))
    await db.execute(delete(WorkCentre).where(WorkCentre.tenant_id == tid, WorkCentre.code == "OVEN1"))
    await db.execute(delete(CostRate).where(CostRate.tenant_id == tid, CostRate.name.in_(("Baker", "Oven power"))))
    await db.execute(delete(User).where(User.tenant_id == tid, User.email.like("demo-supervisor-%")))
    await db.commit()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "FreshMart Grocery"))
