"""Platform Usage › business activity and transactions (app/modules/admin/transactions.py).

Each test scopes itself to its own industry, so other data in the database never changes the figures. Runs in a rolled-back
transaction (see conftest)."""
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.exceptions import ValidationError
from app.modules.admin import transactions as tx
from app.modules.procurement.models.purchase_order import PurchaseOrder
from app.modules.sales.models.order import Order
from app.modules.tenants.models import Tenant, User

pytestmark = pytest.mark.db
DAY = date(2026, 3, 10)  # a Tuesday
KIGALI = "Africa/Kigali"  # UTC+2


def _body(resp) -> dict:
    return json.loads(resp.body)


async def _world(db):
    industry = f"test-industry-{uuid.uuid4().hex[:8]}"
    admin = User(email=f"{uuid.uuid4().hex}@pesaa.test", full_name="Platform Admin", role="superadmin", is_superuser=True, hashed_password="x")
    db.add(admin)
    await db.flush()
    return industry, admin


async def _business(db, industry, name, currency="RWF", created=datetime(2025, 1, 1, tzinfo=UTC)):
    t = Tenant(name=name, slug=uuid.uuid4().hex, currency=currency, industry=industry, created_at=created)
    db.add(t)
    await db.flush()
    return t


_n = iter(range(1, 10**9))


def _sale(t, at, total=1000, status="Completed", currency=None):
    return Order(tenant_id=t.id, order_number=f"T-{next(_n)}", status=status, subtotal=total, total=Decimal(total), ordered_at=at, created_at=at,
                 currency_code=currency or t.currency)


def _local(day: date, hour: int, minute: int = 0) -> datetime:
    """A Kigali wall-clock time, stored in UTC."""
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC) - timedelta(hours=2)


async def _overview(db, admin, industry, **kw):
    args = {"period": "custom", "date_from": DAY, "date_to": DAY, "tz": KIGALI, "granularity": "auto", "industry": industry, "tenant_id": None,
                "module": None, "activity": "all"} | kw
    return _body(await tx.overview(db=db, _=admin, **args))["data"]


async def _table(db, admin, industry, **kw):
    args = {"period": "custom", "date_from": DAY, "date_to": DAY, "tz": KIGALI, "granularity": "auto", "industry": industry, "tenant_id": None, "module": None,
                "activity": "all", "bucket": None, "q": None, "currency": None, "sort": "orders", "direction": "desc", "page": 1, "page_size": 25, "export": False} | kw
    return _body(await tx.businesses(db=db, _=admin, **args))


def _point(series, hour):
    return next(p for p in series if p["bucket"] == f"{DAY.isoformat()}T{hour:02d}:00:00")


async def test_one_business_100_transactions_in_an_hour_is_one_active_business(db):
    industry, admin = await _world(db)
    t = await _business(db, industry, "Busy Shop")
    db.add_all([_sale(t, _local(DAY, 9, i % 60)) for i in range(100)])
    await db.flush()
    data = await _overview(db, admin, industry)
    assert data["window"]["granularity"] == "hour" and len(data["series"]) == 24
    assert _point(data["series"], 9) == {"bucket": f"{DAY}T09:00:00", "transactions": 100, "active_businesses": 1}
    assert data["kpis"]["transactions"]["value"] == 100 and data["kpis"]["active_businesses"]["value"] == 1


async def test_five_businesses_in_the_same_hour_and_idle_businesses_do_not_count(db):
    industry, admin = await _world(db)
    shops = [await _business(db, industry, f"Shop {i}") for i in range(5)]
    idle = await _business(db, industry, "Idle Shop")
    db.add_all([_sale(t, _local(DAY, 14, 5 + i)) for i, t in enumerate(shops)])
    await db.flush()
    data = await _overview(db, admin, industry)
    assert _point(data["series"], 14)["active_businesses"] == 5
    assert data["kpis"]["active_businesses"]["value"] == 5 and data["kpis"]["total_businesses"]["value"] == 6
    table = await _table(db, admin, industry)
    assert idle.name not in {r["name"] for r in table["data"]["items"]} and table["data"]["total"] == 5


async def test_cancelled_pending_and_unreceived_transactions_never_count(db):
    industry, admin = await _world(db)
    t = await _business(db, industry, "Careful Shop")
    db.add_all([_sale(t, _local(DAY, 10)), _sale(t, _local(DAY, 10), status="Cancelled"), _sale(t, _local(DAY, 10), status="Pending"),
                _sale(t, _local(DAY, 10), status="Awaiting Approval"), _sale(t, _local(DAY, 10), status="Rejected"),
                PurchaseOrder(tenant_id=t.id, reference="PO-1", status="Received", total=500, received_at=_local(DAY, 11), currency_code="RWF"),
                PurchaseOrder(tenant_id=t.id, reference="PO-2", status="Draft", total=500, currency_code="RWF", created_at=_local(DAY, 11)),
                PurchaseOrder(tenant_id=t.id, reference="PO-3", status="Cancelled", total=500, currency_code="RWF", created_at=_local(DAY, 11))])
    await db.flush()
    data = await _overview(db, admin, industry)
    assert data["kpis"]["transactions"]["value"] == 2  # the completed sale and the received purchase
    assert (await _overview(db, admin, industry, activity="sales"))["kpis"]["transactions"]["value"] == 1
    purchases = await _overview(db, admin, industry, activity="purchases")
    assert purchases["kpis"]["value_by_currency"] == [{"currency": "RWF", "value": 500.0, "transactions": 1, "previous": 0.0}]


async def test_currencies_are_never_added_together(db):
    industry, admin = await _world(db)
    rw = await _business(db, industry, "Kigali Shop")
    us = await _business(db, industry, "Dollar Shop", currency="USD")
    db.add_all([_sale(rw, _local(DAY, 9), 5000), _sale(rw, _local(DAY, 9), 20, currency="USD"), _sale(us, _local(DAY, 9), 30)])
    await db.flush()
    data = await _overview(db, admin, industry)
    assert {c["currency"]: c["value"] for c in data["kpis"]["value_by_currency"]} == {"RWF": 5000.0, "USD": 50.0}
    table = await _table(db, admin, industry, sort="value")
    rows = [(r["name"], r["currency"], r["value"]) for r in table["data"]["items"]]
    # One row per business and currency; value sorting compares within a currency.
    assert rows == [("Kigali Shop", "RWF", 5000.0), ("Dollar Shop", "USD", 30.0), ("Kigali Shop", "USD", 20.0)]
    assert table["data"]["summary"]["currencies"] == ["RWF", "USD"]
    only_usd = await _table(db, admin, industry, currency="USD", sort="value")
    assert [r["value"] for r in only_usd["data"]["items"]] == [30.0, 20.0]


async def test_grouping_switches_between_hours_days_and_weeks(db):
    industry, admin = await _world(db)
    t = await _business(db, industry, "Weekly Shop")
    db.add_all([_sale(t, _local(DAY, 9)), _sale(t, _local(DAY, 15)), _sale(t, _local(DAY + timedelta(days=1), 9)),
                _sale(t, _local(DAY + timedelta(days=7), 9))])
    await db.flush()
    week = {"date_from": DAY, "date_to": DAY + timedelta(days=13)}
    daily = await _overview(db, admin, industry, granularity="day", **week)
    assert len(daily["series"]) == 14 and [p["transactions"] for p in daily["series"][:2]] == [2, 1]
    weekly = await _overview(db, admin, industry, granularity="week", **week)
    # Weeks start on Monday: 9 March holds the 10th and 11th, 16 March the 17th.
    assert [(p["bucket"][:10], p["transactions"], p["active_businesses"]) for p in weekly["series"]] == [
        ("2026-03-09", 3, 1), ("2026-03-16", 1, 1), ("2026-03-23", 0, 0)]
    hourly = await _overview(db, admin, industry, granularity="hour", **week)
    assert len(hourly["series"]) == 14 * 24 and sum(p["transactions"] for p in hourly["series"]) == 4
    with pytest.raises(ValidationError):
        await _overview(db, admin, industry, granularity="hour", date_from=DAY, date_to=DAY + timedelta(days=40))


async def test_a_chart_point_filters_the_business_table_to_its_bucket(db):
    industry, admin = await _world(db)
    morning, evening = await _business(db, industry, "Morning Shop"), await _business(db, industry, "Evening Shop")
    db.add_all([_sale(morning, _local(DAY, 8)), _sale(morning, _local(DAY, 8, 30)), _sale(evening, _local(DAY, 19)), _sale(morning, _local(DAY, 7))])
    await db.flush()
    table = await _table(db, admin, industry, bucket=f"{DAY}T08:00:00")
    assert [(r["name"], r["orders"], r["previous_orders"]) for r in table["data"]["items"]] == [("Morning Shop", 2, 1)]  # 07:00 is the bucket before
    assert (await _table(db, admin, industry))["data"]["total"] == 2
    with pytest.raises(ValidationError):
        await _table(db, admin, industry, bucket=f"{DAY}T08:30:00")


async def test_time_zone_boundaries(db):
    industry, admin = await _world(db)
    t = await _business(db, industry, "Midnight Shop")
    # 23:30 on the 9th in Kigali is 21:30 UTC; 00:30 on the 10th in Kigali is 22:30 UTC on the 9th.
    db.add_all([_sale(t, _local(DAY - timedelta(days=1), 23, 30)), _sale(t, _local(DAY, 0, 30))])
    await db.flush()
    kigali = await _overview(db, admin, industry)
    assert kigali["kpis"]["transactions"]["value"] == 1 and _point(kigali["series"], 0)["transactions"] == 1
    assert kigali["kpis"]["transactions"]["previous"] == 1  # the 9th is the previous equivalent period
    utc = await _overview(db, admin, industry, tz="UTC", date_from=DAY - timedelta(days=1), date_to=DAY - timedelta(days=1))
    assert utc["kpis"]["transactions"]["value"] == 2  # both fall on the 9th in UTC
    with pytest.raises(ValidationError):
        await _overview(db, admin, industry, tz="Mars/Olympus")


async def test_one_business_view_shows_only_that_business(db):
    industry, admin = await _world(db)
    mine, other = await _business(db, industry, "My Shop"), await _business(db, industry, "Other Shop")
    cashier = User(tenant_id=mine.id, email=f"{uuid.uuid4().hex}@pesaa.test", full_name="Cashier", role="cashier", hashed_password="x",
                   last_login=_local(DAY, 7))
    db.add(cashier)
    await db.flush()
    sale = _sale(mine, _local(DAY, 9), 700)
    sale.created_by = cashier.id
    db.add_all([sale, _sale(other, _local(DAY, 9), 900), _sale(other, _local(DAY, 10), 900)])
    await db.flush()
    data = _body(await tx.business_detail(business_id=mine.id, db=db, _=admin, period="custom", date_from=DAY, date_to=DAY, tz=KIGALI,
                                          granularity="auto", activity="all"))["data"]
    assert data["business"]["name"] == "My Shop" and data["kpis"]["transactions"]["value"] == 1
    assert data["kpis"]["value_by_currency"][0]["value"] == 700.0
    assert data["kpis"]["users"] == 1 and data["kpis"]["users_signed_in"] == 1 and data["kpis"]["users_transacting"] == 1
    assert [r["reference"] for r in data["recent"]] == [sale.order_number]
    assert next(m for m in data["modules"] if m["key"] == "sales")["records"] == 1
    filtered = await _overview(db, admin, industry, tenant_id=mine.id)
    assert filtered["kpis"]["transactions"]["value"] == 1 and filtered["kpis"]["total_businesses"]["value"] == 1


def test_period_presets_use_the_administrators_calendar():
    now = datetime(2026, 3, 10, 22, 30, tzinfo=UTC)  # already the 11th in Kigali
    w = tx.make_window("today", None, None, KIGALI, "auto", now=now)
    assert (w.first_day, w.last_day, w.unit) == (date(2026, 3, 11), date(2026, 3, 11), "hour")
    assert w.start == datetime(2026, 3, 10, 22, tzinfo=UTC) and w.prev_start == datetime(2026, 3, 9, 22, tzinfo=UTC)
    assert tx.make_window("yesterday", None, None, KIGALI, "auto", now=now).first_day == date(2026, 3, 10)
    seven = tx.make_window("7d", None, None, KIGALI, "auto", now=now)
    assert (seven.first_day, seven.unit, len(tx.bucket_keys(seven))) == (date(2026, 3, 5), "day", 7)
    assert tx.make_window("90d", None, None, KIGALI, "auto", now=now).unit == "week"
