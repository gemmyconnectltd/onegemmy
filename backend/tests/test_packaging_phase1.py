"""Units & packaging, phase 1: one product, one stock balance in the base unit, a package (e.g. Box of 60) for buying and wholesale.
Real database, rolled back."""
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ValidationError
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.supplier import Supplier
from app.modules.inventory.models.unit import Unit
from app.modules.inventory.schemas.product import ProductCreate, ProductUpdate
from app.modules.inventory.service import product as products
from app.modules.procurement.schemas.purchase import PurchaseCreate, PurchaseItemCreate
from app.modules.procurement.schemas.purchase_return import PurchaseReturnCreate
from app.modules.procurement.service import purchase, purchase_return
from app.modules.tenants.models import Branch, Tenant, User

pytestmark = pytest.mark.db


class Shop:
    pass


async def shop(db) -> Shop:
    s = Shop()
    s.t = Tenant(name=f"QA-Pack-{uuid.uuid4().hex[:6]}", slug=uuid.uuid4().hex, currency="RWF", is_active=True, subscription_status="active")
    db.add(s.t)
    await db.flush()
    s.owner = User(tenant_id=s.t.id, email=f"{uuid.uuid4().hex}@example.test", full_name="QA-Owner", role="owner", hashed_password="x", is_superuser=True)
    s.branch = Branch(tenant_id=s.t.id, name="QA-Main", is_main=True)
    s.supplier = Supplier(tenant_id=s.t.id, name="QA-Supplier")
    s.piece = Unit(tenant_id=s.t.id, name="Piece", abbreviation="pcs")
    s.box = Unit(tenant_id=s.t.id, name="Box")
    db.add_all([s.owner, s.branch, s.supplier, s.piece, s.box])
    await db.flush()
    await seed_default_accounts(db, s.t.id)
    return s


def rice(s, **over) -> ProductCreate:
    return ProductCreate(**{"name": "QA Rice 1 kg", "price": 1200, "cost": 800, "stock": 0, "unit_id": s.piece.id, "purchase_unit_id": s.box.id,
                            "conversion_factor": 60, "sale_unit_id": s.piece.id, "wholesale_price": 50000, "wholesale_min_qty": 2, **over})


async def test_a_product_keeps_its_packaging(db):
    s = await shop(db)
    made = await products.create_product(db, s.t.id, rice(s), s.owner)
    assert (made.conversion_factor, made.unit.name, made.purchase_unit.name, made.sale_unit.name) == (60, "Piece", "Box", "Piece")
    assert (made.price, made.wholesale_price, made.wholesale_min_qty) == (1200, 50000, 2)


@pytest.mark.parametrize("over, message", [
    ({"conversion_factor": 0}, "greater than zero"),
    ({"conversion_factor": -5}, "greater than zero"),
    ({"purchase_unit_id": None}, "package unit"),
    ({"purchase_unit_id": "base"}, "differ from the base unit"),
    ({"tracks_serials": True}, "serial-numbered"),
    ({"sale_unit_id": "other"}, "selling unit"),
    ({"wholesale_min_qty": 1.5}, "whole number of packages"),
    ({"wholesale_min_qty": 0}, "minimum must be greater than zero"),
    ({"wholesale_price": -1}, "can't be negative"),
    ({"unit_id": "foreign"}, "not found in this business"),
])
async def test_the_server_refuses_an_impossible_packaging(db, over, message):
    s = await shop(db)
    other = Unit(tenant_id=s.t.id, name="Crate")
    stranger_t = Tenant(name="QA-Other", slug=uuid.uuid4().hex, currency="RWF")
    db.add_all([other, stranger_t])
    await db.flush()
    stranger = Unit(tenant_id=stranger_t.id, name="Their box")
    db.add(stranger)
    await db.flush()
    values = {k: (s.piece.id if v == "base" else other.id if v == "other" else stranger.id if v == "foreign" else v) for k, v in over.items()}
    with pytest.raises(ValidationError, match=message):
        await products.create_product(db, s.t.id, rice(s, **values), s.owner)


async def test_editing_is_checked_the_same_way_and_a_missing_factor_changes_nothing(db):
    s = await shop(db)
    made = await products.create_product(db, s.t.id, rice(s), s.owner)
    with pytest.raises(ValidationError, match="package unit"):
        await products.update_product(db, s.t.id, made.id, ProductUpdate(purchase_unit_id=None), actor=s.owner)
    kept = await products.update_product(db, s.t.id, made.id, ProductUpdate(conversion_factor=None, name="QA Rice 1kg"), actor=s.owner)
    assert kept.conversion_factor == 60
    # A product with no package is exactly as before: factor 1, no package unit, any wholesale minimum.
    plain = await products.create_product(db, s.t.id, ProductCreate(name="QA Plain", price=100, cost=50, stock=0, wholesale_price=90, wholesale_min_qty=2.5), s.owner)
    assert plain.conversion_factor == 1 and plain.purchase_unit_id is None


async def test_buying_20_boxes_adds_1200_pieces_at_the_box_cost_divided_by_60_and_returns_use_the_purchase_factor(db):
    s = await shop(db)
    made = await products.create_product(db, s.t.id, rice(s), s.owner)
    po = await purchase.create_purchase(db, s.t.id, s.owner.id, PurchaseCreate(supplier_id=s.supplier.id, items=[PurchaseItemCreate(
        product_id=made.id, product_name=made.name, unit_cost="48000", quantity="20", update_catalog_cost=True, selling_price=None, tax_rate=0)]), s.branch.id)
    await purchase.receive_purchase(db, s.t.id, po.id, s.owner.id)
    item = (await db.execute(select(Product).where(Product.id == made.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert item.stock == 1200 and item.cost == Decimal("800.00")
    # The package size changes after the purchase: the return still uses the factor the purchase line was received with.
    await products.update_product(db, s.t.id, made.id, ProductUpdate(conversion_factor=50), actor=s.owner)
    await purchase_return.create_return(db, s.t.id, s.owner.id, PurchaseReturnCreate(
        purchase_order_id=po.id, product_id=made.id, product_name=made.name, quantity=Decimal(1), reason="QA damaged box"))
    item = (await db.execute(select(Product).where(Product.id == made.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert item.stock == 1140


async def test_a_packaged_product_is_not_sold_at_wholesale_until_selling_by_the_package_exists(db, monkeypatch):
    from app.modules.sales.schemas import OrderCreate, OrderItemCreate
    from app.modules.sales.service import order as orders
    s = await shop(db)
    s.t.wholesale = True
    made = await products.create_product(db, s.t.id, rice(s, stock=0), s.owner)
    await db.flush()
    sale = OrderCreate(status="Completed", amount_paid=50000, payment_method="cash", sales_channel="wholesale",
                       items=[OrderItemCreate(product_id=made.id, product_name=made.name, unit_price=50000, quantity=60)])
    # The product's wholesale price is per Box: a loose unit has no wholesale price, so it sells at its retail price
    # (unit_price.resolve: no loose wholesale row), never 50,000 a unit and never 50,000 / 60.
    priced = await orders._price_lines(db, s.t.id, sale.items, "wholesale", "RWF", "RWF", 1, s.branch.id, authoritative=True)
    assert priced[0].unit_price == float(made.price)
