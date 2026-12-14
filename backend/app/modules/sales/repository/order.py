import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import Integer, cast, func, or_, select
from sqlalchemy.orm import lazyload, selectinload

from app.core.period import DatePeriod
from app.core.repository import BaseRepository
from app.modules.sales.models.customer import Customer
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_item import OrderItem
from app.modules.sales.models.order_payment import OrderPayment


def _with_relations():
    return [
        selectinload(Order.customer),
        selectinload(Order.salesperson),
        selectinload(Order.creator),
        selectinload(Order.items).selectinload(OrderItem.product),
        selectinload(Order.payments).selectinload(OrderPayment.receiver),
    ]


def _list_relations():
    """What a list row (`OrderRead`) shows: customer, salesperson, lines, payments and applied discounts. Returns and each
    line's product, variant and return lines are not part of it, so they are left for the single-order flows that use them."""
    return [
        selectinload(Order.customer),
        selectinload(Order.salesperson),
        selectinload(Order.creator),
        selectinload(Order.items).options(lazyload(OrderItem.product), lazyload(OrderItem.variant), lazyload(OrderItem.return_items)),
        selectinload(Order.payments).selectinload(OrderPayment.receiver),
        lazyload(Order.returns),
    ]


def apply_filters(stmt, tenant_id: uuid.UUID, *, status: str | None = None, search: str | None = None, payment_status: str | None = None,
                  branch_id: uuid.UUID | None = None, period: DatePeriod | None = None, archived: bool = False,
                  salesperson_id: uuid.UUID | None = None, payment_method: str | None = None, own_user_id: uuid.UUID | None = None,
                  backdated: bool | None = None):
    """The Sales History filters, shared by the list, its count and its summary so they always describe the same sales.
    `own_user_id`: someone limited to their own sales sees the sales they recorded or are the salesperson on, plus a receipt
    searched by its full number. `backdated`: only
    sales recorded for an earlier day (True) or not (False)."""
    stmt = stmt.where(Order.tenant_id == tenant_id, Order.archived_at.is_not(None) if archived else Order.archived_at.is_(None))
    if branch_id is not None:
        stmt = stmt.where(Order.branch_id == branch_id)
    if salesperson_id is not None:
        stmt = stmt.where(Order.salesperson_id == salesperson_id)
    if own_user_id is not None:
        # A receipt scanned or typed by its full number is found whoever sold it: any role can look a receipt up.
        number = (search or "").strip().lower()
        stmt = stmt.where(or_(Order.salesperson_id == own_user_id, Order.created_by == own_user_id,
                              *([func.lower(Order.order_number) == number] if number else [])))
    if backdated is not None:
        stmt = stmt.where(Order.backdated.is_(backdated))
    if status:
        stmt = stmt.where(Order.status == status)
    if payment_method:
        stmt = stmt.where(func.lower(Order.payment_method) == payment_method.lower())
    if search:
        like = f"%{search}%"
        stmt = stmt.outerjoin(Customer, Order.customer_id == Customer.id).where(
            or_(Order.order_number.ilike(like), Customer.name.ilike(like), Customer.phone.ilike(like))
        )
    stmt = _payment_status_filter(stmt, payment_status, datetime.now(UTC).date())
    if period:
        stmt = period.apply(stmt, Order.ordered_at)
    return stmt


def _payment_status_filter(stmt, payment_status: str | None, today: date):
    if payment_status == "Unpaid":
        return stmt.where(Order.amount_paid <= 0)
    if payment_status == "PartiallyPaid":
        return stmt.where(Order.amount_paid > 0, Order.amount_paid < Order.total)
    if payment_status == "Paid":
        return stmt.where(Order.amount_paid >= Order.total)
    if payment_status == "Overdue":
        return stmt.where(
            Order.due_date.isnot(None), Order.due_date < today, Order.amount_paid < Order.total,
        )
    return stmt


class OrderRepository(BaseRepository[Order]):
    model = Order

    async def get_by_id_for_tenant(self, tenant_id: uuid.UUID, id: uuid.UUID) -> Order | None:
        result = await self.db.execute(
            select(Order).options(*_with_relations())
            .where(Order.id == id, Order.tenant_id == tenant_id)
            # populate_existing: this is called to re-fetch an Order right
            # after inserting a sibling row (e.g. a new OrderPayment) in the
            # same session — without this, SQLAlchemy's identity map would
            # hand back the Order instance with its `payments` collection
            # still cached from before that insert, silently hiding the row
            # that was just committed.
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def list_for_tenant(
        self,
        tenant_id: uuid.UUID,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
        search: str | None = None,
        payment_status: str | None = None,
        branch_id: uuid.UUID | None = None,
        period: DatePeriod | None = None,
        archived: bool = False,
        salesperson_id: uuid.UUID | None = None,
        payment_method: str | None = None,
        own_user_id: uuid.UUID | None = None,
        backdated: bool | None = None,
    ) -> list[Order]:
        stmt = apply_filters(select(Order).options(*_list_relations()), tenant_id, status=status, search=search, payment_status=payment_status,
                             branch_id=branch_id, period=period, archived=archived, salesperson_id=salesperson_id, payment_method=payment_method,
                             own_user_id=own_user_id, backdated=backdated)
        stmt = stmt.order_by(Order.ordered_at.desc()).offset(offset).limit(limit).execution_options(populate_existing=True)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def count_for_tenant(
        self,
        tenant_id: uuid.UUID,
        status: str | None = None,
        search: str | None = None,
        payment_status: str | None = None,
        branch_id: uuid.UUID | None = None,
        period: DatePeriod | None = None,
        archived: bool = False,
        salesperson_id: uuid.UUID | None = None,
        payment_method: str | None = None,
        own_user_id: uuid.UUID | None = None,
        backdated: bool | None = None,
    ) -> int:
        stmt = apply_filters(select(func.count()).select_from(Order), tenant_id, status=status, search=search, payment_status=payment_status,
                             branch_id=branch_id, period=period, archived=archived, salesperson_id=salesperson_id, payment_method=payment_method,
                             own_user_id=own_user_id, backdated=backdated)
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def find_by_client_order_id(self, tenant_id: uuid.UUID, client_order_id: str) -> Order | None:
        result = await self.db.execute(
            select(Order).options(*_with_relations())
            .where(Order.tenant_id == tenant_id, Order.client_order_id == client_order_id)
        )
        return result.scalar_one_or_none()

    async def next_order_number(self, tenant_id: uuid.UUID, series: str = "INV") -> str:
        # A completed sale's number is its invoice number: INV-0001, INV-0002… Older sales keep the ORD- number they were
        # issued with; both prefixes are 4 characters, so the invoice counter carries on from either. A sale saved before it
        # is completed is a sales order with its own series, SO-0001… (quotations have their own QUO- numbers).
        # MAX of the existing numeric suffix, not COUNT(*) — COUNT undercounts
        # (and collides with a still-existing higher number) as soon as any
        # order has ever been deleted for this tenant.
        # INV- and ORD- (POS sales) share one counter, so a number is never used twice across them.
        pattern, start = (r"^SO-[0-9]+$", 4) if series == "SO" else (r"^(INV|ORD)-[0-9]+$", 5)
        result = await self.db.execute(
            select(func.max(cast(func.substring(Order.order_number, start), Integer)))
            .where(Order.tenant_id == tenant_id, Order.order_number.op("~")(pattern))
        )
        current_max = result.scalar_one() or 0
        return f"{series if series in ('SO', 'ORD') else 'INV'}-{str(current_max + 1).zfill(4)}"

    async def lock_financial_writes(self, tenant_id: uuid.UUID) -> None:
        # One transaction lock orders idempotency, numbering, policy checks and decisions.
        # All create/update/approve/reject paths acquire this before reading mutable state.
        from sqlalchemy import text
        await self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {
            "key": int.from_bytes(tenant_id.bytes[:8], "big", signed=True),
        })

    async def credit_granted_on(self, tenant_id: uuid.UUID, customer_id: uuid.UUID, day: date, timezone: str = "UTC") -> Decimal:
        """Credit (base currency) already granted to one customer on one calendar day by completed sales."""
        start = datetime.combine(day, time.min, ZoneInfo(timezone))
        end = datetime.combine(day + timedelta(days=1), time.min, ZoneInfo(timezone))
        granted_at = func.coalesce(Order.credit_granted_at, Order.ordered_at)
        stmt = select(func.coalesce(func.sum(Order.credit_base), 0)).where(
            Order.tenant_id == tenant_id,
            Order.customer_id == customer_id,
            Order.status == "Completed",
            granted_at >= start, granted_at < end,
        )
        return Decimal((await self.db.execute(stmt)).scalar_one())

    async def list_for_customer(self, tenant_id: uuid.UUID, customer_id: uuid.UUID) -> list[Order]:
        result = await self.db.execute(
            select(Order).options(*_with_relations())
            .where(Order.tenant_id == tenant_id, Order.customer_id == customer_id)
            .order_by(Order.ordered_at.desc())
            .execution_options(populate_existing=True)
        )
        return list(result.scalars().all())

    async def receivables_summary(self, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None) -> dict:
        """Aggregate outstanding-balance figures for the Accounting >
        Receivables view — computed straight from Order.amount_paid/total/
        due_date, the same ground truth every other view reads, never a
        separately-maintained number.

        Figures are in the tenant's BASE currency: each order's outstanding
        balance (in the order's own currency) is converted at that order's
        frozen exchange rate before summing, so a USD invoice is never added to
        an RWF one as if they were the same unit. Orders from before
        multi-currency have no rate and count at 1."""
        today = datetime.now(UTC).date()
        outstanding = (Order.total - Order.amount_paid) * func.coalesce(Order.exchange_rate, 1)
        unpaid_condition = [Order.tenant_id == tenant_id, Order.status == "Completed", Order.amount_paid < Order.total]
        if branch_id:
            unpaid_condition.append(Order.branch_id == branch_id)

        result = await self.db.execute(
            select(func.coalesce(func.sum(outstanding), 0)).where(*unpaid_condition)
        )
        total_receivables = float(result.scalar_one() or 0)

        result = await self.db.execute(
            select(func.coalesce(func.sum(outstanding), 0))
            .where(*unpaid_condition, Order.due_date.isnot(None), Order.due_date < today)
        )
        overdue_receivables = float(result.scalar_one() or 0)

        result = await self.db.execute(
            select(func.count()).where(*unpaid_condition, Order.amount_paid > 0)
        )
        partially_paid_count = result.scalar_one()

        result = await self.db.execute(
            select(func.count()).where(*unpaid_condition, Order.amount_paid <= 0)
        )
        unpaid_count = result.scalar_one()

        return {
            "total_receivables": round(total_receivables, 2),
            "overdue_receivables": round(overdue_receivables, 2),
            "partially_paid_count": partially_paid_count,
            "unpaid_count": unpaid_count,
        }
