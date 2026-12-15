"""Reset Business Data covers every table a business owns: a full wipe of a test business with sales, batches, containers, tax records and a
completed work order has no blockers and leaves nothing behind, while users, branches, settings, the subscription and the audit trail stay.
Every reset here runs on disposable businesses created inside the test."""
import io
import json
import uuid
import zipfile
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert, select, text

from app.core.database import Base
from app.core.security import create_access_token
from app.main import app
from app.modules.admin.data_management import reset
from app.modules.admin.data_management.permissions import ALL
from app.modules.admin.models import TenantExport
from app.modules.inventory.models.product import Product
from app.modules.manufacturing.schemas import ProductionItemCreate, ProductionOrderCreate
from app.modules.manufacturing.schemas.bom import BomCreate, BomItemCreate
from app.modules.manufacturing.service.bom import create_bom
from app.modules.manufacturing.service.production_order import (
    complete_production_order,
    create_production_order,
)
from app.modules.tenants.models import Branch
from tests.test_data_management import DM, as_admin, platform_admin, world
from tests.test_manufacturing_integrity import approved
from tests.test_reset_business_data import (  # noqa: F401 - inline is a fixture
    inline,
    prepare,
    run_it,
    seed,
    tables_of,
)

T = Base.metadata.tables
pytestmark = pytest.mark.usefixtures("inline")


async def add(db, table, **values):
    """Insert one row through the table definition, so column defaults apply, and return its id."""
    values.setdefault("id", uuid.uuid4())
    await db.execute(insert(T[table]).values(**values))
    return values["id"]


async def busy_business(db, monkeypatch, test_business=True):
    """The shared sales world plus batches with events and a sale allocation, a container ledger row, tax ledger records and a completed work order."""
    tenant, owner, customer, _spare, product, _unsold, paid, _draft = await world(db, monkeypatch)
    await seed(db, tenant, product)
    tenant.features = {**(tenant.features or {}), "manufacturing": True, **({"test_business": True} if test_business else {})}
    branch = (await db.execute(select(Branch).where(Branch.tenant_id == tenant.id))).scalars().first()
    raw = Product(tenant_id=tenant.id, name="Preform", stock=50, cost=2)
    db.add(raw)
    await db.flush()
    order = await create_production_order(db, tenant.id, ProductionOrderCreate(product_id=product.id, quantity=2, items=[ProductionItemCreate(product_id=raw.id, quantity_required=4)]))
    await approved(db, tenant, order)
    assert (await complete_production_order(db, tenant.id, order.id)).status == "completed"
    batch = await add(db, "inventory_batches", tenant_id=tenant.id, product_id=product.id, batch_number=f"B-{uuid.uuid4().hex[:6]}", quantity=10, quantity_remaining=8,
                      branch_id=branch.id, production_order_id=order.id)
    await add(db, "inventory_batch_events", tenant_id=tenant.id, batch_id=batch, kind="output", quantity=10)
    item = (await db.execute(text("select id from sales_order_items where order_id = :o"), {"o": paid["id"]})).scalars().first()
    await add(db, "inventory_batch_allocations", tenant_id=tenant.id, batch_id=batch, kind="sale", quantity=2, order_item_id=item)
    await add(db, "sales_container_ledger", tenant_id=tenant.id, customer_id=customer.id, product_id=product.id, asset_type="20L jar", kind="issue", quantity=2, amount=1000)
    journal = await add(db, "accounting_transactions", tenant_id=tenant.id, reference=f"JV-{uuid.uuid4().hex[:6]}", type="Journal", status="Posted",
                        transaction_date=date.today(), order_id=uuid.UUID(paid["id"]))
    await add(db, "tax_ledger_entries", tenant_id=tenant.id, entry_no=1, event_type="sale", source_module="sales", line_key="vat-1", tax_type="vat", direction="output",
              taxable_amount=200, tax_amount=36, journal_id=journal, transaction_date=date.today(), period=date.today().strftime("%Y-%m"))
    await db.execute(insert(T["tax_ledger_sources"]).values(journal_id=journal, tenant_id=tenant.id, entries=1))
    await db.flush()
    return tenant, owner, branch


def kept_rows(tenant_id):
    """Things a reset never touches, counted for one business."""
    return text("""select (select count(*) from users where tenant_id = :t), (select count(*) from branches where tenant_id = :t),
                          (select count(*) from audit_logs where tenant_id = :t), (select count(*) from tenants where id = :t),
                          (select count(*) from billing_subscriptions where tenant_id = :t), (select count(*) from roles where tenant_id = :t)""").bindparams(t=tenant_id)


def test_every_table_a_business_owns_is_in_a_reset_group_or_marked_always_kept():
    """Read the database models: a table with tenant_id, or a child of such a table, must be in a reset group or explicitly always kept."""
    grouped = {t for g in reset.GROUPS for t in g.tables}
    owned = {name for name, table in T.items() if "tenant_id" in table.c}
    changed = True
    while changed:  # children reached through a foreign key from a business-owned table
        changed = False
        for name, table in T.items():
            if name not in owned and any(fk.column.table.name in owned and fk.column.table.name != "tenants" for fk in table.foreign_keys) and "tenant_id" not in table.c:
                if any(fk.column.table.name in owned - {"users", "branches"} for fk in table.foreign_keys if fk.ondelete == "CASCADE" or not fk.parent.nullable):
                    owned.add(name)
                    changed = True
    missing = sorted(owned - grouped - reset.ALWAYS_KEPT_TABLES - {"tenants"})
    assert missing == [], f"Put these tables in a reset group or in ALWAYS_KEPT_TABLES: {', '.join(missing)}"
    assert not grouped & reset.ALWAYS_KEPT_TABLES, "a table cannot be both reset and always kept"


@pytest.mark.db
async def test_full_wipe_of_a_test_business_with_everything_leaves_nothing_and_touches_no_other_business(db, monkeypatch):
    a, owner, branch = await busy_business(db, monkeypatch)
    b, *_ = await busy_business(db, monkeypatch)
    a_id, b_id = a.id, b.id
    solo = await platform_admin(db, "Solo", list(ALL))
    before = await tables_of(db, a_id)
    for t in ("inventory_batch_events", "inventory_batch_allocations", "sales_container_ledger", "tax_ledger_entries", "tax_ledger_sources", "manufacturing_production_orders"):
        assert before[t] >= 1, t
    b_before = await tables_of(db, b_id)
    kept_before = (await db.execute(kept_rows(a_id))).one()
    try:
        async with as_admin(solo) as c:
            op = await prepare(c, a, {"keep": []})
            assert op["analysis"]["blockers"] == [], op["analysis"]["blockers"]
            done = (await run_it(c, a, op)).json()["data"]
            assert done["status"] == "Completed", done["result"]
        left = {t: n for t, n in (await tables_of(db, a_id)).items() if n}
        assert left == {}, left
        assert (await db.execute(kept_rows(a_id))).one()[:2] == kept_before[:2] and (await db.execute(kept_rows(a_id))).one()[3:] == kept_before[3:]
        assert (await db.execute(kept_rows(a_id))).one()[2] >= kept_before[2]  # the audit trail stays and gains the reset entry
        assert await tables_of(db, b_id) == b_before

        export = await db.get(TenantExport, uuid.UUID(done["result"]["export_id"]))  # the backup holds every deleted row
        with open(export.file_path, "rb") as backup:
            manifest = json.loads(zipfile.ZipFile(io.BytesIO(backup.read())).read("manifest.json"))
        assert {t: n for t, n in manifest["rows"].items() if n} == {t: n for t, n in before.items() if n}

        # the business can start again: a product, a recipe, a work order and a sale
        bottle = Product(tenant_id=a_id, name="Fresh bottle", price=100, cost=40, stock=20)
        cap = Product(tenant_id=a_id, name="Fresh cap", stock=100, cost=1)
        db.add_all([bottle, cap])
        await db.flush()
        await create_bom(db, a_id, BomCreate(name="Fresh bottle recipe", product_id=bottle.id, items=[BomItemCreate(component_product_id=cap.id, quantity_required=1)]))
        await create_production_order(db, a_id, ProductionOrderCreate(product_id=bottle.id, quantity=1, items=[ProductionItemCreate(product_id=cap.id, quantity_required=1)]))
        token = create_access_token(str(owner.id), {"tenant_id": str(a_id)})
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t",
                               headers={"Authorization": f"Bearer {token}", "X-Branch-Id": str(branch.id)}) as shop:
            sold = await shop.post("/api/v1/tenants/sales/orders", json={"status": "Completed", "client_order_id": uuid.uuid4().hex, "payment_method": "cash", "amount_paid": 100,
                                                                 "amount_tendered": 100, "items": [{"product_id": str(bottle.id), "product_name": bottle.name, "unit_price": 100, "quantity": 1}]})
            assert sold.status_code in (200, 201), sold.text
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_keeping_the_chart_of_accounts_and_warehouses_keeps_both(db, monkeypatch):
    a, *_ = await busy_business(db, monkeypatch)
    solo = await platform_admin(db, "Solo", list(ALL))
    before = await tables_of(db, a.id)
    keep = ["chart_of_accounts", "warehouses"]
    assert set(keep) <= set(reset.BY_KEY)
    try:
        async with as_admin(solo) as c:
            op = await prepare(c, a, {"keep": keep})
            assert op["analysis"]["blockers"] == [], op["analysis"]["blockers"]
            assert (await run_it(c, a, op)).json()["data"]["status"] == "Completed"
        after = await tables_of(db, a.id)
        for key in keep:
            for t in reset.BY_KEY[key].tables:
                assert after[t] == before[t], t
        assert before["inventory_warehouses"] >= 1 and before["accounting_accounts"] >= 1
        assert after["sales_orders"] == 0 and after["tax_ledger_entries"] == 0
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_tax_records_of_a_real_business_block_the_wipe_with_a_clear_message(db, monkeypatch):
    a, *_ = await busy_business(db, monkeypatch, test_business=False)
    solo = await platform_admin(db, "Solo", list(ALL))
    try:
        async with as_admin(solo) as c:
            op = await prepare(c, a, {"keep": []})
            assert any("kept by law" in b["message"] for b in op["analysis"]["blockers"])
            refused = await run_it(c, a, op)
            assert refused.status_code == 422
            assert (await tables_of(db, a.id))["tax_ledger_entries"] >= 1
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_a_dependent_group_kept_while_its_source_is_deleted_names_both_groups(db, monkeypatch):
    a, *_ = await busy_business(db, monkeypatch)
    solo = await platform_admin(db, "Solo", list(ALL))
    try:
        async with as_admin(solo) as c:
            op = await prepare(c, a, {"keep": ["stock"]})  # batch allocations (stock) point at sale lines (sales)
            hit = [b for b in op["analysis"]["blockers"] if b["kept_table"] == "inventory_batch_allocations" and b["deleted_table"] == "sales_order_items"]
            assert hit, op["analysis"]["blockers"]
            assert "keep sales & pos" in hit[0]["message"].lower() and "stock movements" in hit[0]["message"].lower()
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_only_platform_admins_with_permission_can_reset(db, monkeypatch):
    a, owner, _ = await busy_business(db, monkeypatch)
    bare = await platform_admin(db, "Bare", [])
    try:
        async with as_admin(bare) as c:
            assert (await c.post(f"{DM}/businesses/{a.id}/operations", json={"module": "business", "operation": "reset_data", "payload": {"keep": []}})).status_code == 403
        token = create_access_token(str(owner.id), {"tenant_id": str(a.id)})
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t", headers={"Authorization": f"Bearer {token}"}) as c:
            assert (await c.post(f"{DM}/businesses/{a.id}/operations", json={"module": "business", "operation": "reset_data", "payload": {"keep": []}})).status_code == 403
    finally:
        app.dependency_overrides.clear()
