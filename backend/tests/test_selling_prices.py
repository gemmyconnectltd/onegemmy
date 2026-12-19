"""Per-branch selling prices (inventory_prices): the acceptance cases of the selling-prices work.

The shop is the use case: Paper (kg) 1,000 with Bundle = 30 kg at 27,000 wholesale; Foil 2,000 a piece with Carton = 6 at 11,000
(11,500 in Kigali); Cups 100 with Pack = 50 at 4,500. Branches Main and Kigali, branch prices on. Every case rolls back."""
import importlib.util
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.exceptions import ForbiddenError, PriceChangedError, ValidationError
from app.modules.inventory.models.price import InventoryPrice, InventoryPriceChange
from app.modules.inventory.service import packaging
from app.modules.inventory.service import prices as price_service
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import order as orders
from app.modules.sales.service.unit_price import PriceRow, resolve
from app.modules.tenants.models import Branch, Role, User
from app.modules.tenants.service.role import ensure_permissions_seeded
from tests.test_unit_price import depot

pytestmark = pytest.mark.db


async def shop(db):
    d = await depot(db)
    d.t.branch_pricing = True
    d.kigali = Branch(tenant_id=d.t.id, name="QA-Kigali")
    db.add(d.kigali)
    await db.flush()
    # The use case has no carton wholesale price (the depot fixture gives it 10,000).
    await price_service.set_price(db, d.t.id, d.owner, product_id=d.foil.id, packaging_id=d.carton["id"], mode="wholesale", amount=None)
    await price_service.set_price(db, d.t.id, d.owner, product_id=d.foil.id, packaging_id=d.carton["id"], branch_id=d.kigali.id,
                                  mode="retail", amount=11500)
    catalog = {p.name: p for p in await ensure_permissions_seeded(db)}
    role = Role(tenant_id=d.t.id, name=f"QA-Branch Manager {uuid.uuid4().hex[:4]}",
                permissions=[catalog[n] for n in ("items:read", "pos:create", "orders:create", "branch_prices:manage")])
    db.add(role)
    await db.flush()
    d.manager = User(tenant_id=d.t.id, email=f"{uuid.uuid4().hex}@example.test", full_name="QA-Main manager", role="member",
                     hashed_password="x", is_active=True, role_id=role.id, branch_id=d.branch.id, branch_ids=[str(d.branch.id)])
    d.manager.role_rel = role
    db.add(d.manager)
    await db.flush()
    d.manager.remember_permissions()
    return d


def basket(d, *, kg=1):
    """[1 Bundle, 1 Carton, 1 Pack, 1 kg], sent without prices (the server prices them)."""
    return [
        OrderItemCreate(product_id=d.paper.id, product_name=d.paper.name, unit_price=0, quantity=1, packaging_id=d.bundle["id"], package_quantity=1),
        OrderItemCreate(product_id=d.foil.id, product_name=d.foil.name, unit_price=0, quantity=1, packaging_id=d.carton["id"], package_quantity=1),
        OrderItemCreate(product_id=d.cups.id, product_name=d.cups.name, unit_price=0, quantity=1, packaging_id=d.cup_pack["id"], package_quantity=1),
        OrderItemCreate(product_id=d.paper.id, product_name=d.paper.name, unit_price=0, quantity=kg),
    ]


async def sell(db, d, mode, branch, expected, items=None, **kw):
    return await orders.create_order(db, d.t.id, d.owner.id, OrderCreate(
        status="Completed", payment_method="cash", sales_channel=mode, pricing_channel="pos", items=items or basket(d),
        expected_lines_total=expected), active_branch_id=branch.id, **kw)


async def test_kigali_sells_the_carton_at_11500_and_main_at_11000(db):
    d = await shop(db)
    one = [basket(d)[1]]
    kigali = await sell(db, d, "retail", d.kigali, 11500, one)
    main = await sell(db, d, "retail", d.branch, 11000, one)
    assert (kigali.items[0].package_price, kigali.items[0].price_source) == (11500, "branch")
    assert (main.items[0].package_price, main.items[0].price_source) == (11000, "default")
    assert kigali.items[0].price_id is not None and kigali.items[0].price_id != main.items[0].price_id


async def test_the_cart_is_46500_retail_43500_wholesale_and_500_more_in_kigali(db):
    d = await shop(db)
    assert float((await sell(db, d, "retail", d.branch, 46500)).total) == 46500
    wholesale = await sell(db, d, "wholesale", d.branch, 43500)
    assert float(wholesale.total) == 43500
    bundle = next(i for i in wholesale.items if i.unit_name == "Bundle")
    assert (bundle.package_price, bundle.base_qty, bundle.price_source) == (27000, 30, "default")
    assert float((await sell(db, d, "retail", d.branch, 46500)).total) == 46500
    assert float((await sell(db, d, "retail", d.kigali, 47000)).total) == 47000


async def test_below_the_wholesale_minimum_the_bundle_is_retail(db):
    d = await shop(db)
    await packaging.update(db, d.t.id, d.owner, d.paper.id, d.bundle["id"], {"wholesale_min_qty": 2})
    sale = await sell(db, d, "wholesale", d.branch, 30000, [basket(d)[0]])
    assert (sale.items[0].package_price, sale.items[0].price_source) == (30000, "derived")


async def test_a_package_without_a_price_is_the_branch_base_price_times_its_units(db):
    d = await shop(db)
    await price_service.set_price(db, d.t.id, d.owner, product_id=d.paper.id, branch_id=d.kigali.id, mode="retail", amount=1100)
    sale = await sell(db, d, "retail", d.kigali, 33000, [basket(d)[0]])
    assert (sale.items[0].package_price, sale.items[0].price_source) == (33000, "derived")


async def test_a_typing_slip_over_100_times_the_price_is_refused(db):
    d = await shop(db)
    slip = basket(d)[1].model_copy(update={"unit_price": 1_100_011_000, "manual_price": True})
    with pytest.raises(ValidationError, match="More than 100"):
        await sell(db, d, "retail", d.branch, 1_100_011_000, [slip])


async def test_a_client_price_other_than_the_resolved_one_is_409(db):
    d = await shop(db)
    with pytest.raises(PriceChangedError) as refused:
        await sell(db, d, "retail", d.kigali, 46500)  # Main's total, sent for a Kigali sale
    assert refused.value.status_code == 409 and refused.value.errors["lines_total"] == 47000


async def test_anyone_may_type_a_higher_price_but_selling_below_the_price_needs_the_override_permission(db):
    d = await shop(db)  # paper sells at 1000 a kg
    higher = basket(d)[3].model_copy(update={"unit_price": 1200, "manual_price": True})
    sale = await sell(db, d, "retail", d.branch, 1200, [higher], can_override_price=False)
    assert (sale.items[0].unit_price, sale.items[0].price_source) == (1200, "manual")
    lower = basket(d)[3].model_copy(update={"unit_price": 900, "manual_price": True})
    with pytest.raises(ForbiddenError):
        await sell(db, d, "retail", d.branch, 900, [lower], can_override_price=False)
    sale = await sell(db, d, "retail", d.branch, 900, [lower])
    assert (sale.items[0].unit_price, sale.items[0].price_source) == (900, "manual")


async def test_a_main_manager_cannot_change_kigali_prices_and_every_change_is_audited(db):
    d = await shop(db)
    with pytest.raises(ForbiddenError) as refused:
        await price_service.set_price(db, d.t.id, d.manager, product_id=d.foil.id, packaging_id=d.carton["id"], branch_id=d.kigali.id,
                                      mode="retail", amount=12000)
    assert refused.value.status_code == 403
    await price_service.set_price(db, d.t.id, d.manager, product_id=d.foil.id, packaging_id=d.carton["id"], branch_id=d.branch.id,
                                  mode="retail", amount=10800)
    change = (await db.execute(select(InventoryPriceChange).where(InventoryPriceChange.tenant_id == d.t.id,
                                                                  InventoryPriceChange.branch_id == d.branch.id))).scalars().one()
    assert (change.old_amount, change.new_amount, change.changed_by) == (None, 10800, d.manager.id)
    kigali = (await db.execute(select(InventoryPriceChange).where(InventoryPriceChange.branch_id == d.kigali.id))).scalars().one()
    assert (kigali.new_amount, kigali.changed_by) == (11500, d.owner.id)


def _migration():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "b8c9d0e1f2a3_selling_prices.py"
    spec = importlib.util.spec_from_file_location("selling_prices_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_the_migration_leaves_every_effective_price_unchanged(db):
    """Before: the rows kept from the old columns. After: those rows deleted and rebuilt by the migration's backfill alone.
    Same rows, and the same price for every product, package, mode, quantity and branch."""
    d = await depot(db)
    d.kigali = Branch(tenant_id=d.t.id, name="QA-Kigali")
    d.t.branch_pricing = True
    db.add(d.kigali)
    await db.flush()
    await price_service.set_price(db, d.t.id, d.owner, product_id=d.paper.id, branch_id=d.kigali.id, mode="retail", amount=1100)
    await price_service.set_price(db, d.t.id, d.owner, product_id=d.foil.id, packaging_id=uuid.UUID(str(d.carton["id"])), mode="wholesale",
                                  amount=9800, wholesale_min_qty=Decimal(12))

    async def snapshot():
        rows = (await db.execute(select(InventoryPrice).where(InventoryPrice.tenant_id == d.t.id))).scalars().all()
        keys = {(r.product_id, r.variant_id, r.packaging_id, r.branch_id, r.mode): (r.amount, r.wholesale_min_qty) for r in rows}
        by_product: dict = {}
        for r in rows:
            by_product.setdefault(r.product_id, []).append(PriceRow.of(r))
        effective = {}
        for product, pack in ((d.paper, d.bundle), (d.foil, d.carton), (d.cups, d.cup_pack)):
            for mode in ("retail", "wholesale"):
                for branch in (None, d.branch.id, d.kigali.id):
                    for qty in (1, 12, 100):
                        loose = resolve(by_product[product.id], mode=mode, qty=qty, branch_id=branch)
                        packed = resolve(by_product[product.id], mode=mode, qty=qty, branch_id=branch, packaging_id=uuid.UUID(str(pack["id"])),
                                         units_per_package=Decimal(str(pack["units_per_package"])))
                        effective[(product.id, mode, branch, qty)] = (loose.amount, packed.amount, packed.source)
        return keys, effective

    before = await snapshot()
    migration = _migration()
    await db.execute(InventoryPrice.__table__.delete().where(InventoryPrice.tenant_id == d.t.id))
    await db.run_sync(lambda s: migration.backfill(s.connection(), {d.t.id}))
    after = await snapshot()
    assert after[0] == before[0]
    assert after[1] == before[1]
    assert before[1][(d.paper.id, "retail", d.kigali.id, 1)] == (1100, 33000, "derived")


async def test_the_price_list_shows_effective_prices_with_their_source_and_csv_round_trips(db):
    d = await shop(db)
    listed = await price_service.price_list(db, d.t.id, d.owner, branch_id=d.kigali.id, search="TEST Aluminium", offset=0, limit=20)
    carton = next(i for i in listed["items"] if i["unit_name"] == "Carton")
    assert carton["retail"] == {"amount": 11500, "source": "branch", "own": 11500, "min": None}
    assert carton["wholesale"]["amount"] is None
    paper = await price_service.price_list(db, d.t.id, d.owner, branch_id=d.kigali.id, search="TEST Paper (kg)", offset=0, limit=20)
    bundle = next(i for i in paper["items"] if i["unit_name"] == "Bundle")
    assert (bundle["retail"]["amount"], bundle["retail"]["source"], bundle["wholesale"]["amount"]) == (30000, "derived", 27000)

    text = await price_service.export_csv(db, d.t.id)
    assert text.splitlines()[0] == "sku,package,branch,mode,amount,wholesale_min_qty"
    assert f"{d.foil.sku},Carton,QA-Kigali,retail,11500," in text
    edited = f"sku,package,branch,mode,amount,wholesale_min_qty\n{d.foil.sku},Carton,QA-Kigali,retail,11800,\n{d.foil.sku},Crate,,retail,1,\n"
    checked = await price_service.import_csv(db, d.t.id, d.owner, edited, apply=True)
    assert checked["saved"] == 0 and checked["errors"] == [{"line": 3, "error": "TEST Aluminium Foil has no package called Crate"}]
    good = await price_service.import_csv(db, d.t.id, d.owner, edited.rsplit("\n", 2)[0] + "\n", apply=True)
    assert good["saved"] == 1
    sale = await sell(db, d, "retail", d.kigali, 11800, [basket(d)[1]])
    assert sale.items[0].package_price == 11800
    refused = await price_service.import_csv(db, d.t.id, d.manager, edited.rsplit("\n", 2)[0] + "\n", apply=True)
    assert refused["errors"] == [{"line": 2, "error": "you can't change prices in QA-Kigali"}]


async def test_opening_stock_3_carton_in_kigali_is_18_piece_in_kigali_only(db):
    from app.modules.inventory.models.warehouse import StockMovement
    from app.modules.inventory.schemas.product import OpeningStockEntry
    from app.modules.inventory.service import branch_stock
    from app.modules.inventory.service import product as products
    from app.modules.inventory.service import warehouse as warehouses
    d = await shop(db)
    await warehouses.setup_warehouses(db, d.t.id, d.owner)
    before_main = await branch_stock.stock_in(db, d.t.id, await branch_stock.warehouses_for_branches(db, d.t.id, [d.branch.id]))
    await products.opening_stock(db, d.t.id, d.foil.id, [OpeningStockEntry(branch_id=d.kigali.id, packaging_id=d.carton["id"], quantity=3)],
                                 actor=d.owner)
    kigali = await branch_stock.stock_in(db, d.t.id, await branch_stock.warehouses_for_branches(db, d.t.id, [d.kigali.id]))
    main = await branch_stock.stock_in(db, d.t.id, await branch_stock.warehouses_for_branches(db, d.t.id, [d.branch.id]))
    assert kigali[(d.foil.id, None)] == 18
    assert main.get((d.foil.id, None)) == before_main.get((d.foil.id, None))
    moved = (await db.execute(select(StockMovement).where(StockMovement.tenant_id == d.t.id, StockMovement.product_id == d.foil.id,
                                                          StockMovement.note == "Opening stock"))).scalars().all()
    assert [float(m.quantity) for m in moved] == [18.0]


async def test_one_products_grid_has_the_default_and_every_branch(db):
    d = await shop(db)
    grid = await price_service.product_grid(db, d.t.id, d.owner, d.foil.id)
    assert [c["name"] for c in grid["columns"]][:1] == ["Default"] and {"QA-Main", "QA-Kigali"} <= {c["name"] for c in grid["columns"]}
    carton = next(line for line in grid["lines"] if line["unit_name"] == "Carton")
    assert carton["cells"]["default"]["retail"]["amount"] == 11000
    assert carton["cells"][str(d.kigali.id)]["retail"] == {"amount": 11500, "source": "branch", "own": 11500, "min": None}
    assert carton["cells"][str(d.branch.id)]["retail"]["source"] == "default"


async def test_editing_a_cartons_wholesale_price_updates_the_product_and_a_single_units_wholesale_is_refused(db):
    """Edit Product: a product bought and sold by the Carton (6 pieces) keeps its wholesale price on the Carton. Changing it in the
    price grid also updates the product's own figure (the products list reads it); a wholesale price per piece would never be used,
    so it is refused instead of silently dropped."""
    from app.modules.inventory.models.product import Product
    from app.modules.inventory.models.unit import Unit
    from app.modules.inventory.schemas.product import ProductCreate
    from app.modules.inventory.service import product as products
    d = await depot(db)
    piece, carton = Unit(tenant_id=d.t.id, name="QA-Piece"), Unit(tenant_id=d.t.id, name="QA-Carton")
    db.add_all([piece, carton])
    await db.flush()
    foil = await products.create_product(db, d.t.id, ProductCreate(name="QA Foil grade 1", price=12000, cost=6000, stock=0, unit_id=piece.id,
                                                                   purchase_unit_id=carton.id, conversion_factor=6, wholesale_price=58000,
                                                                   wholesale_min_qty=1), d.owner)
    grid = await price_service.product_grid(db, d.t.id, d.owner, foil.id)
    assert grid["loose_wholesale"] is False
    pack_line = next(line for line in grid["lines"] if line["packaging_id"])
    assert pack_line["cells"]["default"]["wholesale"]["amount"] == 58000
    await price_service.save_prices(db, d.t.id, d.owner, [{"product_id": foil.id, "packaging_id": uuid.UUID(pack_line["packaging_id"]), "branch_id": None,
                                                           "mode": "wholesale", "amount": 60000, "wholesale_min_qty": 2}])
    row = await db.get(Product, foil.id)
    await db.refresh(row)
    assert (Decimal(str(row.wholesale_price)), Decimal(str(row.wholesale_min_qty))) == (60000, 2)
    grid = await price_service.product_grid(db, d.t.id, d.owner, foil.id)
    cell = next(line for line in grid["lines"] if line["packaging_id"])["cells"]["default"]["wholesale"]
    assert (cell["amount"], cell["min"]) == (60000, 2)
    with pytest.raises(ValidationError, match="sold at wholesale by the package"):
        await price_service.save_prices(db, d.t.id, d.owner, [{"product_id": foil.id, "packaging_id": None, "branch_id": None,
                                                               "mode": "wholesale", "amount": 9500}])


async def test_only_the_owner_admins_and_operations_manager_get_branch_columns_in_the_product_edit_form(db):
    """Edit Product: branch price columns and "Sold in these branches" are for the Owner, Admins and the Operations Manager, who
    manage every branch. Other staff see the product's own prices only, and never another branch."""
    from app.core.branches import sees_every_branch
    from app.modules.inventory.service import branch_pricing
    from app.modules.inventory.service.branch_stock import restricted_branches
    d = await shop(db)
    assert [c["name"] for c in (await price_service.product_grid(db, d.t.id, d.manager, d.foil.id))["columns"]] == ["Default"]
    listed = await branch_pricing.product_branches(db, d.manager, d.foil.id)
    assert listed["all_branches"] is False and [b["branch_name"] for b in listed["branches"]] == ["QA-Main"]
    assert not sees_every_branch(d.manager) and restricted_branches(d.manager) == [d.branch.id]
    admin = User(tenant_id=d.t.id, email=f"{uuid.uuid4().hex}@example.test", full_name="QA-Admin", role="admin", hashed_password="x",
                 is_active=True, is_superuser=True, branch_id=d.branch.id, branch_ids=[str(d.branch.id)])
    ops = User(tenant_id=d.t.id, email=f"{uuid.uuid4().hex}@example.test", full_name="QA-Ops", role="member", hashed_password="x",
               is_active=True, branch_id=d.branch.id, branch_ids=[str(d.branch.id)])
    ops.__dict__["_role_name"] = "Operations Manager"
    for boss in (d.owner, admin, ops):
        assert sees_every_branch(boss) and restricted_branches(boss) is None
    columns = {c["name"] for c in (await price_service.product_grid(db, d.t.id, admin, d.foil.id))["columns"]}
    assert columns >= {"Default", "QA-Main", "QA-Kigali"}
    assert (await branch_pricing.product_branches(db, admin, d.foil.id))["all_branches"] is True
