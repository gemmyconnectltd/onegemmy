"""Refill or new container: a product sold full in a container may also be sold as a refill into the customer's own container.
The refill is its own product (own price, recipe, stock, quality release); product details link the two and the till asks which.
A customer-owned container is the customer's: it is never counted as owed back (real database, rolled back)."""
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ValidationError
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.schemas import SkuProfileCreate, SkuProfileUpdate
from app.modules.manufacturing.service import sku_profile as profiles
from app.modules.sales.models.container import ContainerLedgerEntry
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import containers
from app.modules.sales.service import order as order_service
from tests.test_water_manufacturing_uat import world
from tests.test_water_manufacturing_uat_p1 import customer, released_stock

pytestmark = pytest.mark.db


async def product(db, w, name, item_type="finished_good", price=500, stock=0):
    p = Product(tenant_id=w.t.id, name=name, sku=f"R{uuid.uuid4().hex[:6]}", price=price, cost=100, stock=stock, item_type=item_type)
    db.add(p)
    await db.flush()
    return p


async def test_a_customer_owned_container_needs_no_returnable_tick_and_is_never_owed_back(db):
    w = await world(db)
    refill = await product(db, w, "QA Water 20L refill")
    made = await profiles.create_sku_profile(db, w.t.id, SkuProfileCreate(product_id=refill.id, container_model="customer_owned", is_returnable=False,
                                                                         batch_tracking=False))
    assert (made.container_model, made.is_returnable) == ("customer_owned", False)
    assert await containers.returnable_asset(db, w.t.id, refill.id) is None
    # The business's own containers still must come back.
    for model in ("returnable", "company_owned", "franchise_owned"):
        with pytest.raises(ValidationError, match="must be marked returnable"):
            await profiles.update_sku_profile(db, w.t.id, made.id, SkuProfileUpdate(container_model=model, is_returnable=False))


async def test_the_refill_link_is_checked_and_read_back_with_its_name(db):
    w = await world(db)
    refill = await product(db, w, "QA Water 20L refill")
    await profiles.create_sku_profile(db, w.t.id, SkuProfileCreate(product_id=refill.id, container_model="customer_owned", batch_tracking=False))
    with pytest.raises(ValidationError, match="different product"):
        await profiles.update_sku_profile(db, w.t.id, w.profile.id, SkuProfileUpdate(refill_product_id=w.water.id))
    with pytest.raises(ValidationError, match="can't be sold"):
        await profiles.update_sku_profile(db, w.t.id, w.profile.id, SkuProfileUpdate(refill_product_id=w.jerrican.id))
    with pytest.raises(ValidationError, match="not found"):
        await profiles.update_sku_profile(db, w.t.id, w.profile.id, SkuProfileUpdate(refill_product_id=uuid.uuid4()))
    lent = await product(db, w, "QA Water 20L lent")
    await profiles.create_sku_profile(db, w.t.id, SkuProfileCreate(product_id=lent.id, container_model="returnable", is_returnable=True, batch_tracking=False))
    with pytest.raises(ValidationError, match="customer's own container"):
        await profiles.update_sku_profile(db, w.t.id, w.profile.id, SkuProfileUpdate(refill_product_id=lent.id))
    linked = await profiles.update_sku_profile(db, w.t.id, w.profile.id, SkuProfileUpdate(refill_product_id=refill.id))
    assert (linked.refill_product_id, linked.refill_product_name) == (refill.id, "QA Water 20L refill")
    listed = {p.product_id: p for p in await profiles.list_sku_profiles(db, w.t.id)}
    assert listed[w.water.id].refill_product_name == "QA Water 20L refill"
    # A product with its own refill can't itself be a refill.
    bottle = await product(db, w, "QA Water 1L")
    await profiles.create_sku_profile(db, w.t.id, SkuProfileCreate(product_id=bottle.id, batch_tracking=False, refill_product_id=refill.id))
    other = await product(db, w, "QA Water 10L")
    made = await profiles.create_sku_profile(db, w.t.id, SkuProfileCreate(product_id=other.id, batch_tracking=False))
    with pytest.raises(ValidationError, match="has its own refill"):
        await profiles.update_sku_profile(db, w.t.id, made.id, SkuProfileUpdate(refill_product_id=bottle.id))


async def test_at_the_till_a_refill_sells_its_own_product_and_owes_no_container_while_a_new_jerrican_does(db):
    w = await world(db)
    refill = await product(db, w, "QA Water 20L refill", price=500, stock=10)
    await profiles.create_sku_profile(db, w.t.id, SkuProfileCreate(product_id=refill.id, container_model="customer_owned", batch_tracking=False))
    await profiles.update_sku_profile(db, w.t.id, w.profile.id, SkuProfileUpdate(refill_product_id=refill.id))
    await released_stock(db, w)
    hotel = await customer(db, w)

    def line(p, price):
        return OrderItemCreate(product_id=p.id, product_name=p.name, unit_price=price, quantity=2)

    await order_service.create_order(db, w.t.id, w.owner.id, OrderCreate(status="Completed", amount_paid=1000, payment_method="cash", customer_id=hotel.id,
                                                                         items=[line(refill, 500)]), active_branch_id=w.main.id)
    rows = (await db.execute(select(ContainerLedgerEntry).where(ContainerLedgerEntry.tenant_id == w.t.id))).scalars().all()
    assert rows == []  # the customer's own jerricans: nothing owed back
    await db.refresh(refill)
    assert Decimal(str(refill.stock)) == 8
    await order_service.create_order(db, w.t.id, w.owner.id, OrderCreate(status="Completed", amount_paid=3000, payment_method="cash", customer_id=hotel.id,
                                                                         items=[line(w.water, 1500)]), active_branch_id=w.main.id)
    assert await containers.outstanding(db, w.t.id, hotel.id) == 2  # new jerricans lent out: owed back as before
