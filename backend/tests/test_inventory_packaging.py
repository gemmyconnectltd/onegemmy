"""Inventory: several packages per product, buying and selling by the package, exact package prices, packages + loose units display,
valuation, returns, branch and tenant isolation, concurrent sales, stock adjustments with approval, and history that never changes.

Aluminium foil throughout: base unit Piece (RWF 1,000), Carton = 6 pieces (RWF 5,700), bought at RWF 5,400 a carton (900 a piece).
Real database, rolled back (the concurrency test uses its own private schema)."""
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.main import app
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.models.transaction_line import TransactionLine
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.inventory.models.packaging import StockAdjustment
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.supplier import Supplier
from app.modules.inventory.models.unit import Unit
from app.modules.inventory.schemas.product import ProductCreate
from app.modules.inventory.service import adjustment, packaging
from app.modules.inventory.service import product as products
from app.modules.procurement.schemas.purchase import PurchaseCreate, PurchaseItemCreate
from app.modules.procurement.schemas.purchase_return import PurchaseReturnCreate
from app.modules.procurement.service import purchase, purchase_return
from app.modules.sales.models.order_item import OrderItem
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import order as orders
from app.modules.tenants.models import Branch, Tenant, User

pytestmark = pytest.mark.db
API = "/api/v1/tenants"


class Shop:
    pass


async def shop(db, *, wholesale=False) -> Shop:
    s = Shop()
    s.t = Tenant(name=f"QA-Foil-{uuid.uuid4().hex[:6]}", slug=uuid.uuid4().hex, currency="RWF", is_active=True, subscription_status="active",
                 wholesale=wholesale, approval_rules={"stock_adjustment": False})
    db.add(s.t)
    await db.flush()
    s.owner = User(tenant_id=s.t.id, email=f"{uuid.uuid4().hex}@example.test", full_name="QA-Owner", role="owner", hashed_password="x", is_superuser=True)
    s.branch = Branch(tenant_id=s.t.id, name="QA-Main", is_main=True)
    s.supplier = Supplier(tenant_id=s.t.id, name="QA-Supplier")
    s.piece = Unit(tenant_id=s.t.id, name="Piece", abbreviation="pcs")
    s.carton_unit = Unit(tenant_id=s.t.id, name="Carton")
    db.add_all([s.owner, s.branch, s.supplier, s.piece, s.carton_unit])
    await db.flush()
    await seed_default_accounts(db, s.t.id)
    s.foil = await products.create_product(db, s.t.id, ProductCreate(name="QA Aluminium foil", price=1000, cost=900, stock=0, unit_id=s.piece.id), s.owner)
    listed = await packaging.create(db, s.t.id, s.owner, s.foil.id, {"name": "Carton", "unit_id": s.carton_unit.id, "units_per_package": 6,
                                                                      "retail_price": 5700, "wholesale_price": 5400, "wholesale_min_qty": 2})
    s.carton = next(p for p in listed["packages"] if p["name"] == "Carton")
    return s


async def stock_of(db, product_id) -> Decimal:
    return (await db.execute(select(Product.stock).where(Product.id == product_id).execution_options(populate_existing=True))).scalar_one()


async def buy_cartons(db, s, cartons=3, cost="5400"):
    po = await purchase.create_purchase(db, s.t.id, s.owner.id, PurchaseCreate(supplier_id=s.supplier.id, items=[PurchaseItemCreate(
        product_id=s.foil.id, product_name=s.foil.name, unit_cost=cost, quantity=str(cartons), packaging_id=s.carton["id"], tax_rate=0)]), s.branch.id)
    await purchase.receive_purchase(db, s.t.id, po.id, s.owner.id)
    return po


async def sell(db, s, *, cartons=None, pieces=None, channel="retail", sent_price=1):
    items = []
    if cartons:
        items.append(OrderItemCreate(product_id=s.foil.id, product_name=s.foil.name, unit_price=sent_price, quantity=cartons, packaging_id=s.carton["id"], package_quantity=cartons))
    if pieces:
        items.append(OrderItemCreate(product_id=s.foil.id, product_name=s.foil.name, unit_price=1000, quantity=pieces))
    total = (5700 if channel == "retail" else 5400) * (cartons or 0) + 1000 * (pieces or 0)
    return await orders.create_order(db, s.t.id, s.owner.id, OrderCreate(status="Completed", amount_paid=total, payment_method="cash", sales_channel=channel,
                                                                          items=items), active_branch_id=s.branch.id)


async def gl(db, tenant_id, code) -> Decimal:
    rows = dict((await db.execute(select(TransactionLine.type, func.sum(TransactionLine.amount)).join(Account, Account.id == TransactionLine.account_id)
                                  .join(Transaction, Transaction.id == TransactionLine.transaction_id)
                                  .where(Account.tenant_id == tenant_id, Account.code == code, Transaction.status == "Posted").group_by(TransactionLine.type))).all())
    return Decimal(str(rows.get("debit") or 0)) - Decimal(str(rows.get("credit") or 0))


# 1 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_buying_3_cartons_of_6_adds_18_pieces_at_the_carton_cost_divided_by_6(db):
    s = await shop(db)
    po = await buy_cartons(db, s)
    assert await stock_of(db, s.foil.id) == 18
    product = await db.get(Product, s.foil.id)
    assert Decimal(str(product.cost)) == Decimal("900.00")
    line = po.items[0]
    assert (line.unit_name, Decimal(line.stock_factor), Decimal(str(line.quantity))) == ("Carton", Decimal(6), Decimal(3))


# 2, 3, 4 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_selling_1_carton_takes_6_pieces_at_the_exact_carton_price_and_2_pieces_take_2(db):
    s = await shop(db)
    await buy_cartons(db, s)
    sale = await sell(db, s, cartons=1, sent_price=1)  # the price sent is ignored: the carton's own price applies
    assert await stock_of(db, s.foil.id) == 12
    line = sale.items[0]
    assert (line.quantity, line.package_quantity, line.units_per_package, line.unit_name) == (6, 1, 6, "Carton")
    assert (line.package_price, line.line_total) == (5700, 5700)
    assert sale.total == 5700
    pieces = await sell(db, s, pieces=2)
    assert await stock_of(db, s.foil.id) == 10
    assert pieces.items[0].line_total == 2000 and pieces.items[0].package_quantity is None


async def test_package_prices_are_exact_and_a_package_without_a_price_sells_as_its_pieces(db):
    s = await shop(db, wholesale=True)
    await buy_cartons(db, s, cartons=10)
    wholesale = await sell(db, s, cartons=2, channel="wholesale")
    assert (wholesale.items[0].package_price, wholesale.items[0].line_total) == (5400, 10800)
    # Below the wholesale minimum the carton sells at its retail price (unit_price.resolve_unit_price, rule a → b), never refused.
    below = await orders.create_order(db, s.t.id, s.owner.id, OrderCreate(status="Completed", amount_paid=5700, payment_method="cash", sales_channel="wholesale",
        items=[OrderItemCreate(product_id=s.foil.id, product_name="Foil", unit_price=1, quantity=1, packaging_id=s.carton["id"], package_quantity=1)]),
        active_branch_id=s.branch.id)
    assert (below.items[0].package_price, below.items[0].line_total) == (5700, 5700)
    # A pack of 3 with no price of its own: 3 × the piece price. A price with an odd unit share still totals exactly.
    listed = await packaging.create(db, s.t.id, s.owner, s.foil.id, {"name": "Pack of 3", "units_per_package": 3})
    pack = next(p for p in listed["packages"] if p["name"] == "Pack of 3")
    priced = await orders.create_order(db, s.t.id, s.owner.id, OrderCreate(status="Completed", amount_paid=3000, payment_method="cash", items=[
        OrderItemCreate(product_id=s.foil.id, product_name="Foil", unit_price=1, quantity=1, packaging_id=pack["id"], package_quantity=1)]), active_branch_id=s.branch.id)
    assert priced.items[0].line_total == 3000
    await packaging.update(db, s.t.id, s.owner, s.foil.id, pack["id"], {"retail_price": 2900})
    odd = await orders.create_order(db, s.t.id, s.owner.id, OrderCreate(status="Completed", amount_paid=8700, payment_method="cash", items=[
        OrderItemCreate(product_id=s.foil.id, product_name="Foil", unit_price=1, quantity=3, packaging_id=pack["id"], package_quantity=3)]), active_branch_id=s.branch.id)
    assert odd.items[0].line_total == 8700 and odd.items[0].quantity == 9  # 3 × 2,900, never 9 × a rounded 966.67
    with pytest.raises(ValidationError, match="whole Carton"):
        await orders.create_order(db, s.t.id, s.owner.id, OrderCreate(status="Completed", amount_paid=2850, payment_method="cash", items=[
            OrderItemCreate(product_id=s.foil.id, product_name="Foil", unit_price=1, quantity=0.5, packaging_id=s.carton["id"], package_quantity=0.5)]),
            active_branch_id=s.branch.id)


# 5 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_stock_shows_as_packages_and_loose_units_without_losing_the_remainder(db):
    carton = [{"name": "Carton", "units_per_package": 6}]
    assert packaging.describe(10, carton, "Piece") == "1 Carton + 4 Piece"
    assert packaging.describe(12, carton, "Piece") == "2 Carton"
    assert packaging.describe(4, carton, "Piece") == "4 Piece"
    assert packaging.describe(0, carton, "Piece") == "0 Piece"
    assert packaging.describe(Decimal("75.5"), [{"name": "Bundle", "units_per_package": 30}], "kg") == "2 Bundle + 15.5 kg"
    assert packaging.describe(100, [{"name": "Box", "units_per_package": 6}, {"name": "Carton", "units_per_package": 24}], "Piece") == "4 Carton + 4 Piece"
    s = await shop(db)
    await buy_cartons(db, s)
    await sell(db, s, pieces=2)
    assert (await packaging.list_for_product(db, s.t.id, s.foil.id))["stock_display"] == "2 Carton + 4 Piece"


# 6 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_stock_valuation_and_the_inventory_account_agree_after_buying_and_selling_by_the_package(db):
    s = await shop(db)
    await buy_cartons(db, s)          # 18 pieces at 900
    await sell(db, s, cartons=1)      # 6 out
    await sell(db, s, pieces=2)       # 2 out
    from app.modules.inventory.service.valuation import inventory_valuation
    report = await inventory_valuation(db, s.t.id)
    line = next(x for x in report.lines if x.product_id == s.foil.id)
    assert (line.stock if hasattr(line, "stock") else line.quantity) == 10
    assert line.cost_value == 9000
    assert await gl(db, s.t.id, "1200") == Decimal("9000.00")


# 7 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_a_sales_return_of_a_carton_puts_its_6_pieces_back(db):
    from app.modules.sales.schemas.return_ import ReturnCreate
    from app.modules.sales.schemas.return_item import ReturnItemCreate
    from app.modules.sales.service import return_ as returns
    s = await shop(db)
    await buy_cartons(db, s)
    sale = await sell(db, s, cartons=1)
    assert await stock_of(db, s.foil.id) == 12
    line = sale.items[0]
    await returns.create_return(db, s.t.id, s.owner.id, ReturnCreate(order_id=sale.id, reason="QA damaged", return_date=date.today(), status="Approved",
                                                                     refund_method="cash", items=[ReturnItemCreate(order_item_id=line.id, product_id=s.foil.id,
                                                                     product_name=s.foil.name, quantity=6, refund_per_unit=950)]))
    assert await stock_of(db, s.foil.id) == 18


# 8 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_a_supplier_return_of_one_carton_takes_6_pieces_out(db):
    s = await shop(db)
    po = await buy_cartons(db, s)
    await purchase_return.create_return(db, s.t.id, s.owner.id, PurchaseReturnCreate(purchase_order_id=po.id, product_id=s.foil.id, product_name=s.foil.name,
                                                                                     quantity=Decimal(1), reason="QA crushed carton"))
    assert await stock_of(db, s.foil.id) == 12


# 9 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_packages_and_adjustments_stay_inside_their_business_and_branch(db):
    from app.modules.inventory.service import warehouse as warehouses
    a, b = await shop(db), await shop(db)
    with pytest.raises(NotFoundError):
        await packaging.list_for_product(db, b.t.id, a.foil.id)
    with pytest.raises(NotFoundError):
        await packaging.update(db, b.t.id, b.owner, a.foil.id, a.carton["id"], {"name": "Mine"})
    with pytest.raises(ValidationError, match="doesn't belong"):
        await orders.create_order(db, b.t.id, b.owner.id, OrderCreate(status="Completed", amount_paid=5700, payment_method="cash", items=[
            OrderItemCreate(product_id=b.foil.id, product_name="Foil", unit_price=1, quantity=1, packaging_id=a.carton["id"], package_quantity=1)]),
            active_branch_id=b.branch.id)
    # Two branches with their own warehouses: a person of branch 1 can't adjust branch 2's stock.
    second = Branch(tenant_id=a.t.id, name="QA-Second")
    db.add(second)
    await db.flush()
    await warehouses.setup_warehouses(db, a.t.id, a.owner)
    from app.modules.inventory.service.stock_ledger import ensure_branch_warehouses
    await ensure_branch_warehouses(db, a.t.id, [a.branch.id, second.id])
    from app.modules.inventory.models.warehouse import Warehouse
    theirs = (await db.execute(select(Warehouse).where(Warehouse.tenant_id == a.t.id, Warehouse.branch_id == second.id))).unique().scalars().first()
    assert theirs is not None
    clerk = User(tenant_id=a.t.id, email=f"{uuid.uuid4().hex}@example.test", full_name="QA-Clerk", role="member", hashed_password="x",
                 branch_id=a.branch.id, branch_ids=[str(a.branch.id)])
    db.add(clerk)
    await db.flush()
    with pytest.raises(ForbiddenError, match="another branch"):
        await adjustment.create(db, clerk, a.branch.id, {"product_id": a.foil.id, "warehouse_id": theirs.id, "direction": "increase", "quantity": 6,
                                                         "reason": "found"})


# 10 ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_two_sales_at_the_same_moment_cannot_sell_the_last_carton_twice():
    import asyncio

    from sqlalchemy import MetaData, text
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.core.config import settings
    from app.core.database import Base, _json_serializer

    schema = f"pack_test_{uuid.uuid4().hex}"
    control = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    engine = None
    try:
        async with control.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool, json_serializer=_json_serializer,
                                     connect_args={"server_settings": {"search_path": schema}})
        async with engine.begin() as connection:
            metadata, seen = MetaData(), set()
            for table in Base.metadata.sorted_tables:
                copied = table.to_metadata(metadata)
                for index in list(copied.indexes):
                    if index.name in seen:
                        copied.indexes.remove(index)
                    else:
                        seen.add(index.name)
            await connection.run_sync(metadata.create_all)
        async with AsyncSession(engine, expire_on_commit=False) as setup:
            t = Tenant(name="QA-Race", slug=uuid.uuid4().hex, currency="RWF", is_active=True, subscription_status="active")
            setup.add(t)
            await setup.flush()
            owner = User(tenant_id=t.id, email=f"{uuid.uuid4().hex}@example.test", full_name="QA-Owner", role="owner", hashed_password="x", is_superuser=True)
            piece = Unit(tenant_id=t.id, name="Piece")
            setup.add_all([owner, piece])
            await setup.flush()
            await seed_default_accounts(setup, t.id)
            foil = Product(tenant_id=t.id, name="QA Foil", price=1000, cost=900, stock=6, unit_id=piece.id)
            setup.add(foil)
            await setup.flush()
            listed = await packaging.create(setup, t.id, owner, foil.id, {"name": "Carton", "units_per_package": 6, "retail_price": 5700}, commit=False)
            carton_id = listed["packages"][0]["id"]
            await setup.commit()
            ids = t.id, owner.id, foil.id, carton_id

        async def one_sale():
            async with AsyncSession(engine, expire_on_commit=False) as session:
                tenant_id, user_id, product_id, pack_id = ids
                return await orders.create_order(session, tenant_id, user_id, OrderCreate(status="Completed", amount_paid=5700, payment_method="cash", items=[
                    OrderItemCreate(product_id=product_id, product_name="QA Foil", unit_price=1, quantity=1, packaging_id=pack_id, package_quantity=1)]))

        results = await asyncio.wait_for(asyncio.gather(one_sale(), one_sale(), return_exceptions=True), timeout=60)
        assert sum(not isinstance(r, Exception) for r in results) == 1, results
        assert sum(isinstance(r, ValidationError) for r in results) == 1, results
        async with AsyncSession(engine) as verify:
            assert await verify.scalar(select(Product.stock).where(Product.id == ids[2])) == 0
    finally:
        if engine:
            await engine.dispose()
        async with control.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await control.dispose()


# 11 ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_adjustments_need_permission_and_approval_and_post_one_movement(db, monkeypatch):
    from tests.test_pos_checkout_access import _client, _till
    tenant, branch, product, cashier, owner = await _till(db, monkeypatch)
    try:
        body = {"product_id": str(product.id), "direction": "decrease", "quantity": 3, "reason": "damaged", "note": "QA crushed"}
        async with _client(cashier, tenant, branch) as c:
            refused = await c.post(f"{API}/inventory/stock-adjustments", json=body)
            assert refused.status_code == 403, refused.text
            assert (await c.post(f"{API}/inventory/stock-adjustments/preview", json=body)).status_code == 403
        assert (await db.execute(select(func.count()).select_from(StockAdjustment).where(StockAdjustment.tenant_id == tenant.id))).scalar_one() == 0
        # A stock clerk with company-wide access may ask; with approval required, the stock only moves once someone else approves it.
        cashier.branch_id, cashier.branch_ids = None, None
        await db.flush()
        from app.modules.inventory.service import warehouse as warehouses
        await warehouses.setup_warehouses(db, tenant.id, owner)  # with warehouses every change is a movement in the ledger
        from app.modules.tenants.models.user import User as U
        monkeypatch.setattr(U, "permissions_names", property(lambda self: {"stock:create", "stock:read", "items:read"} if self.id == cashier.id else set()), raising=False)
        monkeypatch.setattr(U, "role_permissions_names", property(lambda self: {"stock:create", "stock:read", "items:read"} if self.id == cashier.id else set()), raising=False)
        async with _client(cashier, tenant, branch) as c:
            asked = await c.post(f"{API}/inventory/stock-adjustments", json=body)
            assert asked.status_code == 201, asked.text
            doc = asked.json()["data"]
            assert doc["status"] == "pending" and doc["approval_request_id"]
            assert (await c.post(f"{API}/inventory/stock-adjustments/{doc['id']}/approve", json={})).status_code == 403
        assert await stock_of(db, product.id) == 50
        async with _client(owner, tenant, branch) as c:
            done = await c.post(f"{API}/inventory/stock-adjustments/{doc['id']}/approve", json={"note": "Seen the damage"})
            assert done.status_code == 200, done.text
            posted = done.json()["data"]
            assert posted["status"] == "posted" and (posted["stock_before"], posted["stock_after"]) == (50, 47)
            again = await c.post(f"{API}/inventory/stock-adjustments/{doc['id']}/approve", json={})
            assert again.status_code == 409
        assert await stock_of(db, product.id) == 47
        from app.modules.inventory.models.warehouse import StockMovement
        moves = (await db.execute(select(StockMovement).where(StockMovement.reference_id == uuid.UUID(doc["id"])))).scalars().all()
        assert [(m.movement_type, Decimal(m.quantity)) for m in moves] == [("damage", Decimal(-3))]
        with pytest.raises(ValidationError, match="Only 47"):
            await adjustment.create(db, owner, branch.id, {"product_id": product.id, "direction": "decrease", "quantity": 48, "reason": "lost"})
    finally:
        app.dependency_overrides.clear()


# 12 ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_editing_packaging_never_changes_past_sales_and_a_used_package_keeps_its_size(db):
    s = await shop(db)
    await buy_cartons(db, s)
    sale = await sell(db, s, cartons=1)
    with pytest.raises(ConflictError, match="already used"):
        await packaging.update(db, s.t.id, s.owner, s.foil.id, s.carton["id"], {"units_per_package": 12})
    await packaging.update(db, s.t.id, s.owner, s.foil.id, s.carton["id"], {"retail_price": 6000, "name": "Carton (old)"})
    await packaging.set_active(db, s.t.id, s.owner, s.foil.id, s.carton["id"], False)
    listed = await packaging.create(db, s.t.id, s.owner, s.foil.id, {"name": "Carton", "units_per_package": 12, "retail_price": 11000})
    assert [p["units_per_package"] for p in listed["packages"]] == [12]
    old = (await db.execute(select(OrderItem).where(OrderItem.order_id == sale.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert (old.unit_name, Decimal(old.units_per_package), Decimal(old.package_quantity), Decimal(old.package_price), Decimal(old.quantity), Decimal(old.line_total)) == \
        ("Carton", Decimal(6), Decimal(1), Decimal("5700.00"), Decimal(6), Decimal("5700.00"))
    with pytest.raises(ValidationError, match="archived"):
        await sell(db, s, cartons=1)


async def test_package_prices_need_the_pricing_permission_and_barcodes_find_the_package(db):
    s = await shop(db)
    clerk = User(tenant_id=s.t.id, email=f"{uuid.uuid4().hex}@example.test", full_name="QA-Clerk", role="member", hashed_password="x")
    db.add(clerk)
    await db.flush()
    with pytest.raises(ForbiddenError, match="pricing"):
        await packaging.create(db, s.t.id, clerk, s.foil.id, {"name": "Box", "units_per_package": 3, "retail_price": 2900})
    await packaging.update(db, s.t.id, s.owner, s.foil.id, s.carton["id"], {"barcode": "QA-CARTON-6"})
    found = await products.get_product_by_barcode(db, s.t.id, "QA-CARTON-6")
    assert found.id == s.foil.id and str(found.scanned_package_id) == str(s.carton["id"])
    fresh = (await db.execute(select(Product).where(Product.id == s.foil.id).execution_options(populate_existing=True))).unique().scalar_one()
    assert [p.name for p in fresh.packages] == ["Carton"]  # what product reads (the till, the lists) carry
    with pytest.raises(ConflictError, match="already has a package"):
        await packaging.create(db, s.t.id, s.owner, s.foil.id, {"name": " carton ", "units_per_package": 12})


async def test_the_product_form_package_and_the_packaging_list_stay_in_step(db):
    from app.modules.inventory.schemas.product import ProductUpdate
    s = await shop(db)
    product = await db.get(Product, s.foil.id)
    assert (Decimal(product.conversion_factor), product.purchase_unit_id) == (Decimal(6), s.carton_unit.id)  # the first package is the purchase default
    await sell_ready(db, s)
    # The form changes the package size: the used carton is archived, a new default carton of 12 takes its place.
    await products.update_product(db, s.t.id, s.foil.id, ProductUpdate(conversion_factor=12, purchase_unit_id=s.carton_unit.id), actor=s.owner)
    rows = (await packaging.list_for_product(db, s.t.id, s.foil.id, include_archived=True))["packages"]
    assert sorted((p["units_per_package"], p["is_active"], p["is_purchase_default"]) for p in rows) == [(6, False, False), (12, True, True)]


async def sell_ready(db, s):
    await buy_cartons(db, s, cartons=1)
    started = datetime.now(UTC)
    await sell(db, s, cartons=1)
    assert started


async def test_reports_alerts_abc_ageing_and_value_by_warehouse_come_from_the_real_stock(db):
    from app.modules.inventory.service import reports
    from app.modules.inventory.service import warehouse as warehouses
    s = await shop(db)
    product = await db.get(Product, s.foil.id)
    product.min_stock = 12
    await db.flush()
    await buy_cartons(db, s)                 # 18 pieces
    await sell(db, s, cartons=1)             # 12 left: at the reorder level
    alerts = await reports.alerts(db, s.owner, None, status=None, warehouse_id=None)
    row = next(r for r in alerts["rows"] if r["product_id"] == s.foil.id)
    # Topped up to twice the level (24): 12 short, ordered in whole cartons of 6 → 2 cartons.
    assert (row["status"], row["stock"], row["suggested"], row["suggested_display"], row["stock_display"]) == ("low", 12, 12, "2 Carton", "2 Carton")
    today = datetime.now(UTC).date()
    abc = await reports.abc(db, s.owner, None, today, today)
    top = abc["rows"][0]
    assert (top["product_id"], top["class"], top["revenue"], top["quantity_sold"]) == (s.foil.id, "A", 5700, 6)
    aged = await reports.ageing(db, s.owner, None)
    assert next(r for r in aged["rows"] if r["product_id"] == s.foil.id)["cost_value"] == 10800
    categories = await reports.by_category(db, s.owner, None)
    assert sum(c["cost_value"] for c in categories) == 10800
    await warehouses.setup_warehouses(db, s.t.id, s.owner)
    by_place = await reports.value_by_warehouse(db, s.owner, None)
    assert sum(r["cost_value"] for r in by_place) == 10800
