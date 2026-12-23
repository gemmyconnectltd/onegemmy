"""Pesaa Shop (public online shop): a shop opens only when Pesaa switches it on; it lists only its own business's saleable products at
the server's prices and stock; an order is a Pending sales order priced by the server, with no stock or money moved; the same checkout
sent twice is one order; another business's products, bad quantities and stock shortages are refused (real database, rolled back)."""
import uuid

import pytest
from sqlalchemy import func, select

from app.core.exceptions import NotFoundError, ValidationError
from app.modules.accounting.models import Transaction
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.warehouse import StockMovement
from app.modules.sales.models.order import Order
from app.modules.shop import service
from app.modules.shop.routes import CartLine, Checkout
from app.modules.tenants.models import Branch, Tenant, User

pytestmark = pytest.mark.db


async def business(db, *, open_=True, stock=10):
    t = Tenant(name=f"QA-Shop-{uuid.uuid4().hex[:6]}", slug=f"qa-shop-{uuid.uuid4().hex[:10]}", currency="RWF", is_active=True,
               subscription_status="active", features={"online_shop": open_}, vat_enabled=False)
    db.add(t)
    await db.flush()
    db.add(Branch(tenant_id=t.id, name="QA-Main", status="active", is_main=True))
    db.add(User(email=f"qa-{uuid.uuid4().hex[:8]}@test.local", hashed_password="x", full_name="QA-Owner", tenant_id=t.id,
                is_active=True, role="owner"))
    bread = Product(tenant_id=t.id, name="QA Bread", sku=f"B{uuid.uuid4().hex[:6]}", price=1500, cost=900, stock=stock, item_type="finished_good")
    flour = Product(tenant_id=t.id, name="QA Flour", sku=f"F{uuid.uuid4().hex[:6]}", price=500, cost=300, stock=100, item_type="raw_material")
    db.add_all([bread, flour])
    await db.flush()
    return t, bread, flour


def checkout(product_id, quantity=2, checkout_id=None, **extra):
    fields = {"delivery_address": "KG 11 Ave", "city": "Kigali", **extra}
    return Checkout(checkout_id=checkout_id or uuid.uuid4(), full_name="QA Customer", phone="+250 788 000 111",
                    items=[CartLine(product_id=product_id, quantity=quantity)], **fields)


async def test_closed_unknown_and_suspended_shops_are_not_found(db):
    closed, *_ = await business(db, open_=False)
    with pytest.raises(NotFoundError):
        await service.shop_tenant(db, closed.slug)
    with pytest.raises(NotFoundError):
        await service.shop_tenant(db, f"nope-{uuid.uuid4().hex}")
    shop, *_ = await business(db)
    assert (await service.shop_tenant(db, shop.slug.upper())).id == shop.id
    shop.is_active = False
    await db.flush()
    with pytest.raises(NotFoundError):
        await service.shop_tenant(db, shop.slug)


async def test_catalogue_lists_only_this_business_saleable_products(db):
    t, bread, flour = await business(db)
    _, other_bread, _ = await business(db)
    items, total = await service.products(db, t)
    assert total == 1 and [i["id"] for i in items] == [str(bread.id)]
    assert items[0]["price"] == 1500 and items[0]["available"] == 10 and items[0]["purchasable"]
    assert "cost" not in items[0]
    found, _ = await service.products(db, t, q="bread", ids=[bread.id, other_bread.id])
    assert [i["id"] for i in found] == [str(bread.id)]
    with pytest.raises(NotFoundError):
        await service.product(db, t, other_bread.id)
    with pytest.raises(NotFoundError):
        await service.product(db, t, flour.id)


async def test_order_is_pending_priced_by_the_server_and_moves_nothing(db):
    t, bread, _ = await business(db)
    placed = await service.place_order(db, t, checkout(bread.id, 2))
    assert placed["order_status"] == "Pending" and placed["status"] == "Waiting for confirmation" and placed["total"] == 3000 and placed["items"][0]["unit_price"] == 1500
    order = await db.get(Order, uuid.UUID(placed["id"]))
    assert order.tenant_id == t.id and order.client_order_id.startswith("shop:") and order.customer_id is not None
    assert "KG 11 Ave, Kigali" in order.notes and placed["fulfilment"]["address"] == "KG 11 Ave"
    moved = (await db.execute(select(func.count()).select_from(StockMovement).where(StockMovement.reference_id == order.id))).scalar_one()
    posted = (await db.execute(select(func.count()).select_from(Transaction).where(Transaction.order_id == order.id))).scalar_one()
    assert moved == 0 and posted == 0
    await db.refresh(bread)
    assert float(bread.stock) == 10
    # The confirmation opens only with its token, and only in its own shop.
    assert service.order_token(t.id, order.id) == placed["token"]
    other, *_ = await business(db)
    with pytest.raises(NotFoundError):
        await service.order_view(db, other, order.id)


async def test_same_checkout_twice_is_one_order(db):
    t, bread, _ = await business(db)
    cid = uuid.uuid4()
    first = await service.place_order(db, t, checkout(bread.id, 1, cid))
    second = await service.place_order(db, t, checkout(bread.id, 1, cid))
    assert first["id"] == second["id"]
    count = (await db.execute(select(func.count()).select_from(Order).where(Order.tenant_id == t.id))).scalar_one()
    assert count == 1


async def test_refuses_other_business_products_stock_shortage_and_bad_input(db):
    t, bread, flour = await business(db, stock=3)
    _, other_bread, _ = await business(db)
    for line, message in ((other_bread.id, "no longer sold here"), (flour.id, "no longer sold here")):
        with pytest.raises(ValidationError, match=message):
            await service.place_order(db, t, checkout(line, 1))
    with pytest.raises(ValidationError, match="only 3 left"):
        await service.place_order(db, t, checkout(bread.id, 4))
    with pytest.raises(ValidationError, match="whole units"):
        await service.place_order(db, t, checkout(bread.id, 1.5))
    with pytest.raises(ValidationError, match="phone"):
        await service.place_order(db, t, checkout(bread.id, 1).model_copy(update={"phone": "call me maybe"}))
    bread.stock = 0
    await db.flush()
    with pytest.raises(ValidationError, match="out of stock"):
        await service.place_order(db, t, checkout(bread.id, 1))


async def test_returning_customer_is_reused_by_phone(db):
    t, bread, _ = await business(db)
    a = await service.place_order(db, t, checkout(bread.id, 1))
    b = await service.place_order(db, t, checkout(bread.id, 1).model_copy(update={"phone": "+250788000111"}))
    first, second = await db.get(Order, uuid.UUID(a["id"])), await db.get(Order, uuid.UUID(b["id"]))
    assert first.customer_id == second.customer_id


async def test_online_shop_switch_lives_in_features(db):
    t, *_ = await business(db, open_=False)
    assert t.online_shop is False
    t.online_shop = True
    await db.flush()
    assert t.features["online_shop"] is True and service.is_open(t)


# ── Discovery, settings, delivery and pickup, overselling ───────────────────────────────────────────────────────────

async def test_sell_online_featured_filters_and_sorting(db):
    from app.modules.shop import merchant
    t, bread, _ = await business(db)
    cake = Product(tenant_id=t.id, name="QA Cake", sku=f"C{uuid.uuid4().hex[:6]}", barcode="QA-BAR-1", price=9000, cost=5000, stock=0,
                   item_type="finished_good")
    db.add(cake)
    await db.flush()
    names = lambda items: [i["name"] for i in items]
    assert names((await service.products(db, t, sort="price_desc"))[0]) == ["QA Cake", "QA Bread"]
    assert names((await service.products(db, t, in_stock=True))[0]) == ["QA Bread"]
    assert names((await service.products(db, t, min_price=2000))[0]) == ["QA Cake"]
    assert names((await service.products(db, t, q="qa-bar-1"))[0]) == ["QA Cake"]
    await merchant.set_products(db, t.id, [cake.id], sell_online=False, featured_online=None)
    assert names((await service.products(db, t))[0]) == ["QA Bread"]
    with pytest.raises(NotFoundError):
        await service.product(db, t, cake.id)
    await merchant.set_products(db, t.id, [bread.id], sell_online=None, featured_online=True)
    assert names((await service.home(db, t))["featured"]) == ["QA Bread"]


async def test_open_shop_orders_hold_stock_so_the_last_unit_is_sold_once(db):
    t, bread, _ = await business(db, stock=2)
    await service.place_order(db, t, checkout(bread.id, 2))
    items, _ = await service.products(db, t)
    assert items[0]["available"] == 0 and not items[0]["purchasable"]
    with pytest.raises(ValidationError, match="out of stock"):
        await service.place_order(db, t, checkout(bread.id, 1))


async def test_delivery_fee_pickup_and_quote_match_the_order(db):
    from app.modules.shop import merchant
    from app.modules.shop.routes import SettingsIn
    t, bread, _ = await business(db)
    owner_id = (await db.execute(select(User.id).where(User.tenant_id == t.id))).scalar_one()
    with pytest.raises(ValidationError, match="Pickup isn't offered"):
        await service.quote(db, t, [CartLine(product_id=bread.id, quantity=1)], "pickup")
    await merchant.save_settings(db, t, owner_id, SettingsIn(delivery_fee=1000, pickup_enabled=True, description="Fresh bread daily"))
    q = await service.quote(db, t, [CartLine(product_id=bread.id, quantity=2)], "delivery")
    assert q["subtotal"] == 3000 and q["delivery_fee"] == 1000 and q["total"] == 3000 and q["total_payable"] == 4000
    placed = await service.place_order(db, t, checkout(bread.id, 2))
    assert placed["total"] == q["total"] and placed["total_payable"] == 4000 and [i["name"] for i in placed["items"]] == ["QA Bread"]
    assert "Delivery fee to collect on delivery: 1000 RWF" in (await db.get(Order, uuid.UUID(placed["id"]))).notes
    picked = await service.place_order(db, t, checkout(bread.id, 1, method="pickup", delivery_address=None, city=None))
    assert picked["total"] == 1500 and picked["fulfilment"]["method"] == "pickup" and picked["fulfilment"]["pickup"]["branch"] == "QA-Main"
    assert [s["key"] for s in picked["timeline"]] == ["placed", "confirmed", "ready"] and picked["status"] == "Waiting for confirmation"
    with pytest.raises(ValidationError, match="Offer delivery, pickup or both"):
        await merchant.save_settings(db, t, owner_id, SettingsIn(delivery_enabled=False, pickup_enabled=False))
    await merchant.save_settings(db, t, owner_id, SettingsIn(is_visible=False))
    with pytest.raises(NotFoundError):
        await service.shop_tenant(db, t.slug)


# ── Customer accounts ───────────────────────────────────────────────────────────────────────────────────────────────

async def test_accounts_register_login_code_addresses_and_history(db, monkeypatch):
    from app.core.exceptions import ConflictError, UnauthorizedError
    from app.modules.shop import accounts
    from app.modules.shop.routes import Address, Register
    t, bread, _ = await business(db)
    other, *_ = await business(db)
    session = await accounts.register(db, t, Register(full_name="QA Buyer", phone="0788 123 456", email="buyer@example.com", password="Strong-pass-123"))
    with pytest.raises(ConflictError):
        await accounts.register(db, t, Register(full_name="QA Twin", phone="0788123456", password="Strong-pass-123"))
    account = await accounts.account_from_token(db, t, session["token"])
    with pytest.raises(UnauthorizedError):  # one shop's token never opens another shop
        await accounts.account_from_token(db, other, session["token"])
    assert (await accounts.login(db, t, "BUYER@example.com", "Strong-pass-123"))["account"]["id"] == str(account.id)
    with pytest.raises(UnauthorizedError):
        await accounts.login(db, t, "0788123456", "wrong-password")
    # Phone code (development: no WhatsApp line, so the code comes back to the tester).
    monkeypatch.setattr(accounts.settings, "ENVIRONMENT", "local")
    sent = await accounts.request_code(db, t, "0788123456")
    assert sent["exists"] and len(sent["dev_code"]) == 6
    with pytest.raises(UnauthorizedError):
        await accounts.verify_code(db, t, "0788123456", "000000" if sent["dev_code"] != "000000" else "111111", None)
    assert (await accounts.verify_code(db, t, "0788123456", sent["dev_code"], None))["account"]["id"] == str(account.id)
    with pytest.raises(UnauthorizedError):  # a code works once
        await accounts.verify_code(db, t, "0788123456", sent["dev_code"], None)
    # Addresses: the first is the default; a new default replaces it.
    await accounts.save_address(db, account, Address(address="KG 11 Ave", city="Kigali"))
    saved = await accounts.save_address(db, account, Address(address="KN 5 Rd", city="Kigali", is_default=True, label="Work"))
    assert [(a["address"], a["is_default"]) for a in saved] == [("KN 5 Rd", True), ("KG 11 Ave", False)]
    # An order placed signed in is in the account's history, under the account's customer.
    placed = await service.place_order(db, t, checkout(bread.id, 1), account)
    history = await service.account_orders(db, t, account.id)
    assert [h["id"] for h in history] == [placed["id"]]
    order = await db.get(Order, uuid.UUID(placed["id"]))
    assert order.customer_id == account.customer_id
    assert await service.account_orders(db, other, account.id) == []


async def test_business_completes_a_shop_order_in_sales_as_usual(db):
    """Completing the order (Sales) takes the stock like any sale; the shop then shows it as confirmed and paid."""
    from app.modules.accounting.service.account import seed_default_accounts
    from app.modules.sales.schemas.order import OrderUpdate
    from app.modules.sales.service.order import update_order
    from app.modules.shop import merchant
    from app.modules.shop.routes import SettingsIn
    t, bread, _ = await business(db)
    await seed_default_accounts(db, t.id)
    owner_id = (await db.execute(select(User.id).where(User.tenant_id == t.id))).scalar_one()
    await merchant.save_settings(db, t, owner_id, SettingsIn(delivery_fee=1000))
    placed = await service.place_order(db, t, checkout(bread.id, 2))
    done = await update_order(db, t.id, uuid.UUID(placed["id"]), OrderUpdate(status="Completed", payment_method="cash", amount_paid=3000),
                              owner_id, "QA-Owner", can_approve_sale=True)
    assert done.status == "Completed" and float(done.total) == 3000
    await db.refresh(bread)
    assert float(bread.stock) == 8
    view = await service.order_view(db, t, uuid.UUID(placed["id"]))
    assert view["status"] == "Confirmed" and view["payment_status"] == "Paid" and view["timeline"][1]["done"]
    items, _ = await service.products(db, t)
    assert items[0]["available"] == 8  # sold now, so no longer held as well
