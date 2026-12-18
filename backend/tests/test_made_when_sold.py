"""Made when sold (refills): no stock of its own; a sale takes the approved recipe's materials, posts their cost Dr COGS / Cr Raw
materials (1210), voids and returns put them back, and what can be sold is the limiting material (real database, rolled back)."""
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ValidationError
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.models.transaction_line import TransactionLine
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.models.bom import BillOfMaterial, BillOfMaterialItem
from app.modules.manufacturing.schemas import SkuProfileCreate, SkuProfileUpdate
from app.modules.manufacturing.service import at_sale
from app.modules.manufacturing.service import settings as mfg_settings
from app.modules.manufacturing.service import sku_profile as profiles
from app.modules.sales.models.container import ContainerLedgerEntry
from app.modules.sales.schemas import OrderCreate, OrderItemCreate, ReturnCreate, ReturnUpdate
from app.modules.sales.schemas.return_item import ReturnItemCreate
from app.modules.sales.service import order as order_service
from app.modules.sales.service import return_ as returns
from tests.test_water_manufacturing_uat import world
from tests.test_water_manufacturing_uat_p1 import customer, released_stock

pytestmark = pytest.mark.db


async def refill_shop(db, *, water=1000, chlorine=30):
    """World + a 20 L refill made when sold: 20 L of water and 1 ml of chlorine per refill (water 2/L, chlorine 10/ml)."""
    w = await world(db)
    w.raw_water = Product(tenant_id=w.t.id, name="QA Raw water", sku=f"RW{uuid.uuid4().hex[:4]}", price=0, cost=2, stock=water, item_type="raw_material")
    w.chlorine = Product(tenant_id=w.t.id, name="QA Chlorine", sku=f"CL{uuid.uuid4().hex[:4]}", price=0, cost=10, stock=chlorine, item_type="raw_material")
    w.refill = Product(tenant_id=w.t.id, name="QA Water 20L refill", sku=f"RF{uuid.uuid4().hex[:4]}", price=500, cost=0, stock=0, item_type="finished_good")
    db.add_all([w.raw_water, w.chlorine, w.refill])
    await db.flush()
    bom = BillOfMaterial(tenant_id=w.t.id, name="Refill 20L", version=1, status="Approved", product_id=w.refill.id, product_name=w.refill.name)
    db.add(bom)
    await db.flush()
    db.add_all([BillOfMaterialItem(bom_id=bom.id, component_product_id=w.raw_water.id, component_product_name="QA Raw water", quantity_required=20),
                BillOfMaterialItem(bom_id=bom.id, component_product_id=w.chlorine.id, component_product_name="QA Chlorine", quantity_required=1)])
    await db.flush()
    w.refill_profile = await profiles.create_sku_profile(db, w.t.id, SkuProfileCreate(
        product_id=w.refill.id, container_model="customer_owned", batch_tracking=False, make_mode="at_sale"))
    await profiles.update_sku_profile(db, w.t.id, w.profile.id, SkuProfileUpdate(refill_product_id=w.refill.id))
    return w


def sale(w, *lines, who=None):
    paid = sum(price * qty for _, price, qty in lines)
    return OrderCreate(status="Completed", amount_paid=paid, payment_method="cash", customer_id=who.id if who else None,
                       items=[OrderItemCreate(product_id=p.id, product_name=p.name, unit_price=price, quantity=qty) for p, price, qty in lines])


async def stock(db, *products):
    out = []
    for p in products:
        await db.refresh(p)
        out.append(Decimal(str(p.stock)))
    return out


async def sale_lines(db, w, order_id) -> dict[str, Decimal]:
    rows = (await db.execute(select(Account.code, TransactionLine.type, TransactionLine.amount).join(Account, Account.id == TransactionLine.account_id)
                             .join(Transaction, Transaction.id == TransactionLine.transaction_id)
                             .where(Transaction.order_id == order_id, Transaction.type == "sale"))).all()
    out: dict[str, Decimal] = {}
    for code, kind, amount in rows:
        out[f"{code}:{kind}"] = out.get(f"{code}:{kind}", Decimal(0)) + Decimal(str(amount))
    return out


async def test_selling_a_refill_uses_exactly_the_recipe_materials_and_posts_their_cost_to_raw_materials(db):
    w = await refill_shop(db)
    order = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, (w.refill, 500, 3)), active_branch_id=w.main.id)
    assert await stock(db, w.raw_water, w.chlorine, w.refill) == [940, 27, 0]  # 3 × 20 L, 3 × 1 ml; no refill stock appears
    lines = await sale_lines(db, w, order.id)
    assert lines["5000:debit"] == Decimal("150.00")  # 3 × (20 × 2 + 1 × 10)
    assert lines["1210:credit"] == Decimal("150.00") and "1200:credit" not in lines
    assert float(order.items[0].cost_at_sale) == 50


async def test_available_is_the_limiting_material_and_a_short_material_refuses_the_sale(db):
    w = await refill_shop(db, water=1000, chlorine=30)
    info = (await at_sale.availability(db, w.t.id, [w.refill.id], None))[w.refill.id]
    assert (info["available"], info["limiting"]) == (30, "QA Chlorine")  # water makes 50, chlorine only 30
    with pytest.raises(ValidationError, match="Not enough QA Chlorine for 31 × QA Water 20L refill: 30 can be sold"):
        await order_service.create_order(db, w.t.id, w.owner.id, sale(w, (w.refill, 500, 31)), active_branch_id=w.main.id)


async def test_two_refill_lines_share_the_same_materials(db):
    w = await refill_shop(db, water=100, chlorine=30)  # water for 5 refills
    with pytest.raises(ValidationError, match="Not enough QA Raw water"):
        await order_service.create_order(db, w.t.id, w.owner.id, sale(w, (w.refill, 500, 3), (w.refill, 500, 3)), active_branch_id=w.main.id)


async def test_mixed_sale_refill_and_new_jerrican_only_the_new_one_is_owed_back(db):
    w = await refill_shop(db)
    await released_stock(db, w)
    hotel = await customer(db, w)
    order = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, (w.refill, 500, 2), (w.water, 1500, 1), who=hotel), active_branch_id=w.main.id)
    lines = await sale_lines(db, w, order.id)
    assert lines["1210:credit"] == Decimal("100.00") and lines["1200:credit"] > 0  # refills from materials, the jerrican from finished goods
    supplied = (await db.execute(select(ContainerLedgerEntry.quantity).where(ContainerLedgerEntry.customer_id == hotel.id,
                                                                            ContainerLedgerEntry.kind == "supplied"))).scalars().all()
    assert supplied == [1]


async def test_a_void_puts_the_materials_back_and_reverses_their_cost(db):
    w = await refill_shop(db)
    order = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, (w.refill, 500, 3)), active_branch_id=w.main.id)
    await order_service.void_order(db, w.t.id, order.id, w.owner.id, "QA", "Wrong customer")
    assert await stock(db, w.raw_water, w.chlorine, w.refill) == [1000, 30, 0]
    raw = (await db.execute(select(TransactionLine.type, TransactionLine.amount).join(Account, Account.id == TransactionLine.account_id)
                            .join(Transaction, Transaction.id == TransactionLine.transaction_id)
                            .where(Transaction.tenant_id == w.t.id, Account.code == "1210", Transaction.order_id == order.id))).all()
    assert sum((Decimal(str(a)) if t == "debit" else -Decimal(str(a))) for t, a in raw) == 0


async def test_a_return_of_part_of_a_refill_line_puts_that_share_back_into_raw_materials(db):
    w = await refill_shop(db)
    order = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, (w.refill, 500, 4)), active_branch_id=w.main.id)
    item = order.items[0]
    from datetime import UTC, datetime
    line = ReturnItemCreate(order_item_id=item.id, product_id=w.refill.id, product_name=w.refill.name, quantity=2, refund_per_unit=500)
    ret = await returns.create_return(db, w.t.id, w.clerk.id, ReturnCreate(order_id=order.id, return_date=datetime.now(UTC).date(), items=[line]))
    await returns.update_return(db, w.t.id, ret.id, w.returns_mgr.id, ReturnUpdate(status="Approved"), actor=w.returns_mgr)
    assert await stock(db, w.raw_water, w.chlorine, w.refill) == [960, 28, 0]  # 4 used, 2 back
    debit = (await db.execute(select(TransactionLine.amount).join(Account, Account.id == TransactionLine.account_id)
                              .join(Transaction, Transaction.id == TransactionLine.transaction_id)
                              .where(Transaction.tenant_id == w.t.id, Transaction.type == "return", Account.code == "1210",
                                     TransactionLine.type == "debit"))).scalars().all()
    assert [Decimal(str(d)) for d in debit] == [Decimal("100.00")]


async def test_made_when_sold_needs_an_approved_recipe_and_takes_no_stock_of_its_own(db):
    w = await refill_shop(db)
    bare = Product(tenant_id=w.t.id, name="QA Refill 5L", sku=f"R5{uuid.uuid4().hex[:4]}", price=200, cost=0, stock=0, item_type="finished_good")
    db.add(bare)
    await db.flush()
    with pytest.raises(ValidationError, match="no approved recipe"):
        await profiles.create_sku_profile(db, w.t.id, SkuProfileCreate(product_id=bare.id, batch_tracking=False, make_mode="at_sale"))
    with pytest.raises(ValidationError, match="untick batch tracking"):
        await profiles.update_sku_profile(db, w.t.id, w.refill_profile.id, SkuProfileUpdate(batch_tracking=True))
    from app.modules.inventory.service.product import stock_in_route
    with pytest.raises(ValidationError, match="made when sold"):
        await stock_in_route(db, w.t.id, w.refill, None, "stock")


async def test_the_daily_check_can_be_required_before_refill_sales(db):
    w = await refill_shop(db)
    await mfg_settings.update_settings(db, w.t.id, {"daily_check_blocks_sales": True}, w.owner.id)
    with pytest.raises(ValidationError, match="hasn't been recorded"):
        await order_service.create_order(db, w.t.id, w.owner.id, sale(w, (w.refill, 500, 1)), active_branch_id=w.main.id)
    await at_sale.record_daily_check(db, w.owner, {"name": "Free chlorine", "value": "0.2 mg/L", "result": "fail"}, w.main.id)
    with pytest.raises(ValidationError, match="failed"):
        await order_service.create_order(db, w.t.id, w.owner.id, sale(w, (w.refill, 500, 1)), active_branch_id=w.main.id)


async def test_the_made_ahead_jerrican_is_unchanged(db):
    w = await refill_shop(db)
    await released_stock(db, w)
    before = (await stock(db, w.water))[0]
    order = await order_service.create_order(db, w.t.id, w.owner.id, sale(w, (w.water, 1500, 2)), active_branch_id=w.main.id)
    assert (await stock(db, w.water))[0] == before - 2
    assert await stock(db, w.raw_water, w.chlorine) == [1000, 30]
    assert "1210:credit" not in await sale_lines(db, w, order.id)
