"""Deleting a package: never used, it is removed with its prices; used on a sale or a recipe, it is archived instead, so those
records keep its size and price (real database, rolled back)."""
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.modules.inventory.models.packaging import ProductPackaging
from app.modules.inventory.models.price import InventoryPrice
from app.modules.inventory.models.unit import Unit
from app.modules.inventory.service import packaging
from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import order as orders
from tests.test_unit_price import depot

pytestmark = pytest.mark.db


async def add_pack(db, d, product, name, size, **prices):
    unit = Unit(tenant_id=d.t.id, name=f"QA-{name}-{uuid.uuid4().hex[:4]}")
    db.add(unit)
    await db.flush()
    listed = await packaging.create(db, d.t.id, d.owner, product.id, {"name": name, "unit_id": unit.id, "units_per_package": size, **prices})
    return uuid.UUID(str(next(p for p in listed["packages"] if p["name"] == name)["id"]))


async def test_an_unused_package_is_deleted_with_its_prices(db):
    d = await depot(db)
    pack = await add_pack(db, d, d.cups, "QA Box", 10, retail_price=900)
    done = await packaging.delete(db, d.t.id, d.owner, d.cups.id, pack)
    assert done["outcome"] == "deleted"
    assert await db.get(ProductPackaging, pack) is None
    assert (await db.execute(select(InventoryPrice).where(InventoryPrice.packaging_id == pack))).first() is None


async def test_a_package_used_on_a_sale_is_archived_not_erased(db):
    d = await depot(db)
    carton = uuid.UUID(str(d.carton["id"]))
    await orders.create_order(db, d.t.id, d.owner.id, OrderCreate(status="Completed", amount_paid=11000, payment_method="cash", items=[
        OrderItemCreate(product_id=d.foil.id, product_name=d.foil.name, unit_price=0, quantity=1, packaging_id=carton, package_quantity=1)]),
        active_branch_id=d.branch.id)
    done = await packaging.delete(db, d.t.id, d.owner, d.foil.id, carton)
    assert (done["outcome"], done["used"]) == ("archived", 1)
    row = await db.get(ProductPackaging, carton)
    await db.refresh(row)
    assert row is not None and row.is_active is False


async def test_a_package_used_in_a_recipe_is_archived(db):
    d = await depot(db)
    pack = await add_pack(db, d, d.cups, "QA Sleeve", 25)
    bom = BillOfMaterial(tenant_id=d.t.id, name="QA recipe", version=1, status="Draft", product_id=d.paper.id, product_name=d.paper.name)
    db.add(bom)
    await db.flush()
    db.add(BillOfMaterialItem(bom_id=bom.id, component_product_id=d.cups.id, component_product_name=d.cups.name, quantity_required=Decimal(2), packaging_id=pack))
    await db.flush()
    assert (await packaging.delete(db, d.t.id, d.owner, d.cups.id, pack))["outcome"] == "archived"
