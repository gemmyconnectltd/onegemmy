"""Platform Usage › Business activity and transactions (Super Admin only).

One definition of a *qualifying transaction*, used by the overview, the business table and the one-business view, so the three
always reconcile:
  - Sale: a sales order with status "Completed", at its ordered_at. Pending, Awaiting Approval, Rejected and Cancelled (a void sets
    Cancelled) never count. Archived sales stay in the books, so they count.
  - Purchase: a purchase order received (Received, PartiallyReceived or Closed), at received_at (created_at for older rows).
    Draft, Approved, Sent and Cancelled never count.
  - Value: the document's own total in its own currency (currency_code, else the business's currency), as recorded. Amounts in
    different currencies are never added together.
An active business in a period or time bucket is a distinct business with at least one qualifying transaction in it: one business
with 100 sales in an hour is 1 active business and 100 transactions.

Every figure is a grouped query (never one per business). Times are bucketed in the administrator's time zone.
"""
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Query
from sqlalchemy import String, and_, func, literal, or_, select, union_all

from app.core.deps import DbSession, SuperUser
from app.core.exceptions import NotFoundError, ValidationError
from app.core.response import paginated_response, success_response
from app.modules.admin.repository import tenant_plan_labels
from app.modules.admin.usage import FEATURE_MODULES, MODULES, tenant_status
from app.modules.procurement.models.purchase_order import PurchaseOrder
from app.modules.sales.models.order import Order
from app.modules.tenants.models import Tenant, User

router = APIRouter(prefix="/admin/usage/transactions", tags=["Super Admin"])

SALE_STATUSES = ("Completed",)
PURCHASE_STATUSES = ("Received", "PartiallyReceived", "Closed")
DEFINITIONS = {
    "sales": "Completed sales orders. Pending, awaiting approval, rejected and cancelled (voided) sales are not counted.",
    "purchases": "Purchase orders received into stock (fully, partly or closed). Drafts, unsent and cancelled purchases are not counted.",
    "active": "A business with at least one qualifying transaction in the period (or time bucket), counted once however many it made.",
    "value": "Each document's own total in its own currency, as recorded. Currencies are never added together.",
}

Preset = Literal["today", "yesterday", "7d", "30d", "90d", "custom"]
Granularity = Literal["auto", "hour", "day", "week"]
Activity = Literal["all", "sales", "purchases"]
UNIT_STEP = {"hour": timedelta(hours=1), "day": timedelta(days=1), "week": timedelta(weeks=1)}
MAX_DAYS = 366
MAX_HOURLY_DAYS = 31


# ── The period ───────────────────────────────────────────────────────────────

@dataclass
class Window:
    zone: ZoneInfo
    tz: str
    start: datetime  # aware, UTC
    end: datetime
    prev_start: datetime
    prev_end: datetime
    unit: str
    first_day: date
    last_day: date


def make_window(period: Preset, date_from: date | None, date_to: date | None, tz: str, granularity: Granularity,
                now: datetime | None = None) -> Window:
    try:
        zone = ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValidationError("Unknown time zone") from exc
    today = (now or datetime.now(UTC)).astimezone(zone).date()
    if period == "custom":
        if date_from is None or date_to is None:
            raise ValidationError("Choose a start and an end date")
        if date_from > date_to:
            raise ValidationError("The start date is after the end date")
        first, last = date_from, date_to
    else:
        back = {"today": 0, "yesterday": 1, "7d": 6, "30d": 29, "90d": 89}[period]
        first, last = today - timedelta(days=back), today - timedelta(days=1 if period == "yesterday" else 0)
    days = (last - first).days + 1
    if days > MAX_DAYS:
        raise ValidationError(f"Choose at most {MAX_DAYS} days")
    unit = granularity if granularity != "auto" else "hour" if days <= 2 else "day" if days <= 62 else "week"
    if unit == "hour" and days > MAX_HOURLY_DAYS:
        raise ValidationError(f"Hourly grouping covers at most {MAX_HOURLY_DAYS} days. Choose daily or weekly.")
    start = datetime.combine(first, time(), zone).astimezone(UTC)
    end = datetime.combine(last + timedelta(days=1), time(), zone).astimezone(UTC)
    prev_start = datetime.combine(first - timedelta(days=days), time(), zone).astimezone(UTC)
    return Window(zone, tz, start, end, prev_start, start, unit, first, last)


def _bucket_floor(local: datetime, unit: str) -> datetime:
    local = local.replace(minute=0, second=0, microsecond=0, tzinfo=None)
    if unit == "hour":
        return local
    local = local.replace(hour=0)
    return local - timedelta(days=local.weekday()) if unit == "week" else local


def bucket_keys(w: Window) -> list[datetime]:
    """Every bucket of the period (naive local starts, Monday weeks as Postgres date_trunc), empty ones included."""
    cur, stop, keys = _bucket_floor(w.start.astimezone(w.zone), w.unit), w.end.astimezone(w.zone).replace(tzinfo=None), []
    while cur < stop:
        keys.append(cur)
        cur += UNIT_STEP[w.unit]
    return keys


def bucket_range(w: Window, bucket: datetime) -> tuple[datetime, datetime]:
    """The UTC range of one bucket (a clicked chart point), kept inside the period."""
    start = bucket.replace(tzinfo=w.zone).astimezone(UTC)
    end = (bucket + UNIT_STEP[w.unit]).replace(tzinfo=w.zone).astimezone(UTC)
    return max(start, w.start), min(end, w.end)


# ── Qualifying transactions ──────────────────────────────────────────────────

@dataclass
class Filters:
    industry: str | None = None
    tenant_id: uuid.UUID | None = None
    module: str | None = None
    activity: Activity = "all"


def tenant_conditions(f: Filters, start: datetime, end: datetime) -> list:
    out = []
    if f.industry:
        if f.industry == "Not specified":
            out.append(or_(Tenant.industry.is_(None), func.btrim(Tenant.industry) == ""))
        else:
            out.append(func.lower(func.btrim(Tenant.industry)) == f.industry.strip().lower())
    if f.tenant_id:
        out.append(Tenant.id == f.tenant_id)
    if f.module:
        if f.module not in MODULES:
            raise ValidationError("Unknown module")
        model = MODULES[f.module][1]
        # Businesses that used the module in the period: at least one record of its own created then.
        out.append(Tenant.id.in_(select(model.tenant_id).where(model.created_at >= start, model.created_at < end)))
    return out


def events(f: Filters, start: datetime, end: datetime):
    """Every qualifying transaction in [start, end): id, tenant_id, at, amount, currency, kind, reference, user_id."""
    tenants = tenant_conditions(f, start, end)
    parts = []
    if f.activity in ("all", "sales"):
        parts.append(select(
            Order.id.label("id"), Order.tenant_id.label("tenant_id"), Order.ordered_at.label("at"), Order.total.label("amount"),
            func.coalesce(Order.currency_code, Tenant.currency).label("currency"), literal("sale", String).label("kind"),
            Order.order_number.label("reference"), Order.created_by.label("user_id"),
        ).join(Tenant, Tenant.id == Order.tenant_id).where(
            Order.status.in_(SALE_STATUSES), Order.ordered_at >= start, Order.ordered_at < end, *tenants))
    if f.activity in ("all", "purchases"):
        at = func.coalesce(PurchaseOrder.received_at, PurchaseOrder.created_at)
        parts.append(select(
            PurchaseOrder.id.label("id"), PurchaseOrder.tenant_id.label("tenant_id"), at.label("at"), PurchaseOrder.total.label("amount"),
            func.coalesce(PurchaseOrder.currency_code, Tenant.currency).label("currency"), literal("purchase", String).label("kind"),
            PurchaseOrder.reference.label("reference"), PurchaseOrder.created_by.label("user_id"),
        ).join(Tenant, Tenant.id == PurchaseOrder.tenant_id).where(
            PurchaseOrder.status.in_(PURCHASE_STATUSES), at >= start, at < end, *tenants))
    return (parts[0] if len(parts) == 1 else union_all(*parts)).subquery("ev")


async def _totals(db, f: Filters, start: datetime, end: datetime) -> dict:
    ev = events(f, start, end)
    count, active = (await db.execute(select(func.count(), func.count(func.distinct(ev.c.tenant_id))))).one()
    values = (await db.execute(select(ev.c.currency, func.coalesce(func.sum(ev.c.amount), 0), func.count())
                               .group_by(ev.c.currency).order_by(ev.c.currency))).all()
    return {"transactions": count, "active_businesses": active,
            "value_by_currency": [{"currency": c, "value": float(v), "transactions": n} for c, v, n in values]}


async def _series(db, w: Window, f: Filters, keys: list[datetime] | None = None) -> list[dict]:
    ev = events(f, w.start, w.end)
    bucket = func.date_trunc(w.unit, func.timezone(w.tz, ev.c.at)).label("b")
    rows = {r.b: r for r in (await db.execute(select(bucket, func.count().label("n"), func.count(func.distinct(ev.c.tenant_id)).label("businesses"))
                                              .group_by(bucket))).all()}
    return [{"bucket": k.isoformat(), "transactions": rows[k].n if k in rows else 0, "active_businesses": rows[k].businesses if k in rows else 0}
            for k in (keys or bucket_keys(w))]


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


def _window_out(w: Window) -> dict:
    return {"from": w.first_day.isoformat(), "to": w.last_day.isoformat(), "start": w.start.isoformat(), "end": w.end.isoformat(),
            "previous_start": w.prev_start.isoformat(), "previous_end": w.prev_end.isoformat(), "granularity": w.unit, "timezone": w.tz}


def _parse_bucket(bucket: str | None, w: Window) -> tuple[datetime, datetime] | None:
    if not bucket:
        return None
    try:
        value = datetime.fromisoformat(bucket).replace(tzinfo=None)
    except ValueError as exc:
        raise ValidationError("Invalid time bucket") from exc
    if _bucket_floor(value, w.unit) != value:
        raise ValidationError("Invalid time bucket for this grouping")
    start, end = bucket_range(w, value)
    if start >= end:
        raise ValidationError("The time bucket is outside the period")
    return start, end


async def _modules_used(db, tenant_ids: list[uuid.UUID], start: datetime, end: datetime) -> dict[uuid.UUID, list[str]]:
    """Modules each business recorded something in during the period: one grouped query per module, never one per business."""
    used: dict[uuid.UUID, list[str]] = {t: [] for t in tenant_ids}
    if not tenant_ids:
        return used
    for key, _label, model, _description in FEATURE_MODULES:
        rows = (await db.execute(select(model.tenant_id).where(model.tenant_id.in_(tenant_ids), model.created_at >= start,
                                                               model.created_at < end).group_by(model.tenant_id))).scalars().all()
        for tenant_id in rows:
            used[tenant_id].append(key)
    return used


# ── Routes ───────────────────────────────────────────────────────────────────

def _params(period: Preset = "7d", date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
            tz: str = Query("UTC", max_length=64), granularity: Granularity = "auto", industry: str | None = Query(None, max_length=100),
            tenant_id: uuid.UUID | None = None, module: str | None = Query(None, max_length=30), activity: Activity = "all"):
    return make_window(period, date_from, date_to, tz, granularity), Filters(industry or None, tenant_id, module or None, activity)


@router.get("/options")
async def options(db: DbSession, _: SuperUser):
    """Choices for the filters: industries in use, every business (id and name), modules and activity types."""
    industry = func.btrim(Tenant.industry)
    industries = (await db.execute(select(industry).where(func.coalesce(industry, "") != "").group_by(industry).order_by(func.lower(industry)))).scalars().all()
    has_unset = (await db.execute(select(Tenant.id).where(or_(Tenant.industry.is_(None), func.btrim(Tenant.industry) == "")).limit(1))).first() is not None
    businesses = (await db.execute(select(Tenant.id, Tenant.name).order_by(func.lower(Tenant.name)).limit(5000))).all()
    return success_response(data={
        "industries": [*industries, *(["Not specified"] if has_unset else [])],
        "businesses": [{"id": str(i), "name": (n or "").strip()} for i, n in businesses],
        "modules": [{"key": k, "label": label} for k, label, _m, _d in FEATURE_MODULES],
        "activities": [{"key": "all", "label": "All activities"}, {"key": "sales", "label": "Sales"}, {"key": "purchases", "label": "Purchases"}],
        "definitions": DEFINITIONS,
    }, message="Options retrieved")


@router.get("/overview")
async def overview(db: DbSession, _: SuperUser, period: Preset = "7d", date_from: date | None = Query(None, alias="from"),
                   date_to: date | None = Query(None, alias="to"), tz: str = Query("UTC", max_length=64), granularity: Granularity = "auto",
                   industry: str | None = Query(None, max_length=100), tenant_id: uuid.UUID | None = None,
                   module: str | None = Query(None, max_length=30), activity: Activity = "all"):
    w, f = _params(period, date_from, date_to, tz, granularity, industry, tenant_id, module, activity)
    cur, prev = await _totals(db, f, w.start, w.end), await _totals(db, f, w.prev_start, w.prev_end)
    # Businesses and users that existed by the end of each period (the same business filters).
    scope = [c for c in tenant_conditions(Filters(f.industry, f.tenant_id, f.module), w.start, w.end)]

    async def existing(end: datetime) -> tuple[int, int]:
        businesses = (await db.execute(select(func.count()).select_from(Tenant).where(*scope, Tenant.created_at < end))).scalar_one()
        users = (await db.execute(select(func.count()).select_from(User).join(Tenant, Tenant.id == User.tenant_id)
                                  .where(*scope, User.created_at < end))).scalar_one()
        return businesses, users

    (businesses, users), (prev_businesses, prev_users) = await existing(w.end), await existing(w.prev_end)
    earliest = (await db.execute(select(func.min(Tenant.created_at)).where(*scope))).scalar_one()
    return success_response(data={
        "window": _window_out(w),
        # The previous period only compares when the platform already had businesses then.
        "has_previous": bool(earliest and earliest < w.prev_end),
        "kpis": {
            "total_businesses": {"value": businesses, "previous": prev_businesses},
            "total_users": {"value": users, "previous": prev_users},
            "transactions": {"value": cur["transactions"], "previous": prev["transactions"]},
            "active_businesses": {"value": cur["active_businesses"], "previous": prev["active_businesses"]},
            "value_by_currency": [{**c, "previous": next((p["value"] for p in prev["value_by_currency"] if p["currency"] == c["currency"]), 0.0)}
                                  for c in cur["value_by_currency"]],
        },
        "series": await _series(db, w, f),
        "definitions": DEFINITIONS,
    }, message="Transaction overview retrieved")


@router.get("/businesses")
async def businesses(db: DbSession, _: SuperUser, period: Preset = "7d", date_from: date | None = Query(None, alias="from"),
                     date_to: date | None = Query(None, alias="to"), tz: str = Query("UTC", max_length=64), granularity: Granularity = "auto",
                     industry: str | None = Query(None, max_length=100), tenant_id: uuid.UUID | None = None,
                     module: str | None = Query(None, max_length=30), activity: Activity = "all",
                     bucket: str | None = Query(None, max_length=32), q: str | None = Query(None, max_length=100),
                     currency: str | None = Query(None, min_length=3, max_length=3),
                     sort: Literal["orders", "value", "last", "name"] = "orders", direction: Literal["asc", "desc"] = Query("desc", alias="dir"),
                     page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), export: bool = False):
    """The businesses behind the transactions: one row per business and currency (a business trading in two currencies has two
    rows, so values are never mixed). bucket narrows to one chart point; the trend compares with the period (or bucket) before."""
    w, f = _params(period, date_from, date_to, tz, granularity, industry, tenant_id, module, activity)
    start, end = _parse_bucket(bucket, w) or (w.start, w.end)
    prev_start, prev_end = start - (end - start), start
    ev, pv = events(f, start, end), events(f, prev_start, prev_end)
    cur = select(ev.c.tenant_id, ev.c.currency, func.count().label("orders"), func.coalesce(func.sum(ev.c.amount), 0).label("value"),
                 func.max(ev.c.at).label("last")).group_by(ev.c.tenant_id, ev.c.currency).subquery("cur")
    prev = select(pv.c.tenant_id, pv.c.currency, func.count().label("orders"), func.coalesce(func.sum(pv.c.amount), 0).label("value")
                  ).group_by(pv.c.tenant_id, pv.c.currency).subquery("prev")
    status = tenant_status(Tenant.is_active, Tenant.subscription_status)
    base = select(Tenant.id, Tenant.name, Tenant.slug, Tenant.industry, Tenant.subscription_plan, status.label("status"), cur.c.currency,
                  cur.c.orders, cur.c.value, cur.c.last, func.coalesce(prev.c.orders, 0).label("prev_orders"),
                  func.coalesce(prev.c.value, 0).label("prev_value")
                  ).select_from(cur).join(Tenant, Tenant.id == cur.c.tenant_id).outerjoin(
        prev, and_(prev.c.tenant_id == cur.c.tenant_id, prev.c.currency == cur.c.currency))
    if q and q.strip():
        term = f"%{q.strip().replace('%', '').replace('_', '')}%"
        base = base.where(or_(Tenant.name.ilike(term), Tenant.slug.ilike(term)))
    if currency:
        base = base.where(cur.c.currency == currency.upper())
    sub = base.subquery()
    total = (await db.execute(select(func.count()).select_from(sub))).scalar_one()
    currencies = (await db.execute(select(cur.c.currency).group_by(cur.c.currency).order_by(cur.c.currency))).scalars().all()
    column = {"orders": sub.c.orders, "value": sub.c.value, "last": sub.c.last, "name": func.lower(sub.c.name)}[sort]
    ordering = [column.desc() if direction == "desc" else column.asc()]
    if sort == "value" and not currency:
        ordering.insert(0, sub.c.currency)  # amounts are compared only within one currency
    query = select(sub).order_by(*ordering, sub.c.id, sub.c.currency)
    rows = (await db.execute(query.limit(5000) if export else query.offset((page - 1) * page_size).limit(page_size))).all()
    modules = await _modules_used(db, list({r.id for r in rows}), start, end)
    plans = await tenant_plan_labels(db)
    labels = {k: label for k, label, _m, _d in FEATURE_MODULES}
    items = [{
        "id": str(r.id), "name": (r.name or "").strip(), "slug": r.slug, "industry": (r.industry or "").strip() or None,
        "plan": r.subscription_plan, "plan_name": plans.get(r.subscription_plan, r.subscription_plan), "status": r.status,
        "currency": r.currency, "orders": r.orders, "value": float(r.value), "last_transaction": _iso(r.last),
        "previous_orders": r.prev_orders, "previous_value": float(r.prev_value),
        "modules": [{"key": k, "label": labels[k]} for k in modules.get(r.id, [])],
    } for r in rows]
    return paginated_response(items=items, total=total, page=1 if export else page, page_size=len(items) if export else page_size,
                              message="Business transactions retrieved", summary={
                                  "window": _window_out(w), "range": {"start": start.isoformat(), "end": end.isoformat()},
                                  "bucket": bucket, "currencies": list(currencies)})


@router.get("/businesses/{business_id}")
async def business_detail(business_id: uuid.UUID, db: DbSession, _: SuperUser, period: Preset = "7d",
                          date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
                          tz: str = Query("UTC", max_length=64), granularity: Granularity = "auto", activity: Activity = "all"):
    """One business's transactions for the period: only its own figures, on the same definitions as the platform view."""
    tenant = (await db.execute(select(Tenant).where(Tenant.id == business_id))).scalar_one_or_none()
    if tenant is None:
        raise NotFoundError("Business not found")
    w = make_window(period, date_from, date_to, tz, granularity)
    f = Filters(tenant_id=business_id, activity=activity)
    cur, prev = await _totals(db, f, w.start, w.end), await _totals(db, f, w.prev_start, w.prev_end)
    ev = events(f, w.start, w.end)
    last_tx = (await db.execute(select(func.max(ev.c.at)))).scalar_one()
    acting = (await db.execute(select(func.count(func.distinct(ev.c.user_id))).where(ev.c.user_id.is_not(None)))).scalar_one()
    users, logged_in, last_login = (await db.execute(select(
        func.count(), func.count().filter(User.last_login >= w.start, User.last_login < w.end), func.max(User.last_login)
    ).where(User.tenant_id == business_id))).one()
    recent = (await db.execute(select(ev).order_by(ev.c.at.desc()).limit(20))).all()
    modules = []
    for key, label, model, _description in FEATURE_MODULES:
        n, last = (await db.execute(select(func.count().filter(model.created_at >= w.start, model.created_at < w.end), func.max(model.created_at))
                                    .where(model.tenant_id == business_id))).one()
        modules.append({"key": key, "label": label, "records": n, "last_activity": _iso(last)})
    plans = await tenant_plan_labels(db)
    return success_response(data={
        "window": _window_out(w),
        "business": {"id": str(tenant.id), "name": (tenant.name or "").strip(), "slug": tenant.slug, "industry": (tenant.industry or "").strip() or None,
                     "plan": tenant.subscription_plan, "plan_name": plans.get(tenant.subscription_plan, tenant.subscription_plan),
                     "status": "active" if tenant.is_active else "pending" if tenant.subscription_status == "pending" else "suspended",
                     "currency": tenant.currency, "timezone": tenant.timezone, "created_at": _iso(tenant.created_at)},
        "kpis": {"transactions": {"value": cur["transactions"], "previous": prev["transactions"]},
                 "value_by_currency": [{**c, "previous": next((p["value"] for p in prev["value_by_currency"] if p["currency"] == c["currency"]), 0.0)}
                                       for c in cur["value_by_currency"]],
                 "users": users, "users_signed_in": logged_in, "users_transacting": acting,
                 "last_transaction": _iso(last_tx), "last_login": _iso(last_login)},
        "series": await _series(db, w, f),
        "modules": modules,
        "recent": [{"id": str(r.id), "kind": r.kind, "reference": r.reference, "at": _iso(r.at), "amount": float(r.amount or 0), "currency": r.currency}
                   for r in recent],
        "definitions": DEFINITIONS,
    }, message="Business transactions retrieved")
