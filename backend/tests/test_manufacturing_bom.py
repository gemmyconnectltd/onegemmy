"""Manufacturing phase 3: recipes with packages, batch sizes, expected wastage, optional and substitute components, sub-assemblies (multi-level
explosion and cost roll-up) and loop detection. Real database, rolled back."""
import uuid
from decimal import Decimal

import pytest

from app.core.exceptions import ForbiddenError, ValidationError
from app.modules.inventory.models.packaging import ProductPackaging
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.bom import BillOfMaterial
from app.modules.manufacturing.schemas import (
    BomCreate,
    BomItemCreate,
    ProductionItemCreate,
    ProductionOrderCreate,
)
from app.modules.manufacturing.schemas.bom import BomOperationIn
from app.modules.manufacturing.service import bom as bom_service
from app.modules.manufacturing.service import production_order as wo
from app.modules.manufacturing.service.bom_engine import cost_estimate, explode
from tests.test_water_manufacturing_uat import world

pytestmark = pytest.mark.db


async def material(db, w, name, cost=100, stock=1000, item_type="raw_material"):
    p = Product(tenant_id=w.t.id, name=name, sku=f"{name[:3].upper()}{uuid.uuid4().hex[:5]}", price=0, cost=cost, stock=stock, item_type=item_type)
    db.add(p)
    await db.flush()
    return p


async def recipe(db, w, product, items, **kw):
    bom = await bom_service.create_bom(db, w.t.id, BomCreate(name=f"{product.name} recipe", product_id=product.id, items=items, **kw), w.planner.id)
    await bom_service.approve_bom(db, w.t.id, bom.id, w.supervisor.id)
    return await db.get(BillOfMaterial, bom.id)


async def test_packages_batch_size_and_expected_wastage_load_without_a_variance(db):
    w = await world(db)
    bread = await material(db, w, "Bread", item_type="finished_good")
    flour = await material(db, w, "Flour (kg)")
    bag = ProductPackaging(tenant_id=w.t.id, product_id=flour.id, name="Bag", units_per_package=Decimal(25))
    db.add(bag)
    await db.flush()
    # 2 bags (50 kg) make 50 loaves, with 10% of the flour expected to be lost
    await recipe(db, w, bread, [BomItemCreate(component_product_id=flour.id, quantity_required=Decimal(2), packaging_id=bag.id,
                                              wastage_percent=Decimal(10), unit_of_measure="kg")], output_quantity=Decimal(50))
    order = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=bread.id, quantity=100), w.main.id, actor_id=w.planner.id)
    line = order.items[0]
    assert (Decimal(str(line.quantity_required)), Decimal(str(line.wastage_quantity)), line.is_variance) == (Decimal(100), Decimal(10), False)
    assert order.reconciliation["bom_variance"] == []


async def test_optional_and_substitute_components_are_recorded_not_flagged_as_errors(db):
    w = await world(db)
    cake = await material(db, w, "Cake", item_type="finished_good")
    sugar, honey, icing = await material(db, w, "Sugar"), await material(db, w, "Honey"), await material(db, w, "Icing")
    await recipe(db, w, cake, [
        BomItemCreate(component_product_id=sugar.id, quantity_required=Decimal("0.2"), alternative_group="sweetener"),
        BomItemCreate(component_product_id=honey.id, quantity_required=Decimal("0.25"), is_alternative=True, alternative_group="sweetener"),
        BomItemCreate(component_product_id=icing.id, quantity_required=Decimal("0.1"), is_optional=True)])
    loaded = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=cake.id, quantity=10), w.main.id, actor_id=w.planner.id)
    assert {i.product_name for i in loaded.items} == {"Sugar", "Icing"}  # the substitute is not loaded
    swapped = await wo.create_production_order(db, w.t.id, ProductionOrderCreate(product_id=cake.id, quantity=10, items=[
        ProductionItemCreate(product_id=honey.id, quantity_required=Decimal("2.5"))]), w.main.id, actor_id=w.planner.id)
    changes = {v["component"]: v["change"] for v in swapped.reconciliation["bom_variance"]}
    assert changes == {"Honey": "substituted", "Sugar": "replaced", "Icing": "optional left out"}


async def test_sub_assemblies_explode_to_materials_and_roll_up_the_cost(db):
    w = await world(db)
    cake = await material(db, w, "Layer cake", item_type="finished_good")
    dough = await material(db, w, "Dough", item_type="semi_finished")
    flour, water, sugar = await material(db, w, "Flour", cost=800), await material(db, w, "Water", cost=10), await material(db, w, "Sugar", cost=1200)
    await recipe(db, w, dough, [BomItemCreate(component_product_id=flour.id, quantity_required=Decimal("0.5")),
                                BomItemCreate(component_product_id=water.id, quantity_required=Decimal("0.2"))])
    cake_bom = await recipe(db, w, cake, [BomItemCreate(component_product_id=dough.id, quantity_required=Decimal(1)),
                                          BomItemCreate(component_product_id=sugar.id, quantity_required=Decimal("0.1"))])
    needs = {n.name: n.quantity for n in await explode(db, w.t.id, cake_bom, Decimal(10))}
    assert needs == {"Sugar": Decimal(1), "Flour": Decimal(5), "Water": Decimal(2)}
    estimate = await cost_estimate(db, w.t.id, cake_bom, Decimal(10))
    assert estimate["material_cost"] == Decimal("5220.00")  # 1×1200 + 5×800 + 2×10


async def test_a_recipe_that_loops_through_its_sub_assemblies_cannot_be_approved(db):
    w = await world(db)
    a, b = await material(db, w, "Part A", item_type="semi_finished"), await material(db, w, "Part B", item_type="semi_finished")
    with pytest.raises(ValidationError, match="product it makes"):
        await bom_service.create_bom(db, w.t.id, BomCreate(name="Self", product_id=a.id, items=[BomItemCreate(component_product_id=a.id)]), w.planner.id)
    await recipe(db, w, b, [BomItemCreate(component_product_id=a.id)])
    loop = await bom_service.create_bom(db, w.t.id, BomCreate(name="A", product_id=a.id, items=[BomItemCreate(component_product_id=b.id)]), w.planner.id)
    with pytest.raises(ValidationError, match="made from itself"):
        await bom_service.approve_bom(db, w.t.id, loop.id, w.supervisor.id)


async def test_production_stages_need_their_switch(db):
    w = await world(db)
    jam = await material(db, w, "Jam", item_type="finished_good")
    fruit = await material(db, w, "Fruit")
    with pytest.raises(ForbiddenError, match="Production stages"):
        await bom_service.create_bom(db, w.t.id, BomCreate(name="Jam", product_id=jam.id, items=[BomItemCreate(component_product_id=fruit.id)],
                                                           operations=[BomOperationIn(name="Boil")]), w.planner.id)
