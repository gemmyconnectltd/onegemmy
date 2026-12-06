"""Till Management: a session's expected cash comes from the records that already exist, cash changing hands is acknowledged,
closing differences are reviewed, and nothing here touches the books. The end-to-end chain follows the specification's example:
open with 50,000, sell 150,000 in cash, pay a 20,000 expense from the till, count 180,000, hand it to finance, bank the sales."""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.modules.accounting.models.expense import Expense
from app.modules.accounting.schemas.cash_control import (
    Acknowledge,
    HandoverInput,
    MovementCreate,
    TillClose,
    TillOpen,
    TillReview,
)
from app.modules.accounting.service import cash_control as cc
from app.modules.accounting.service import cash_tills as tills
from app.modules.accounting.service.transaction import post_journal
from tests.test_cash_control import (  # noqa: F401 - the shared business fixture and helpers
    balance,
    deposit,
    sell,
    shop,
)


@pytest.fixture(autouse=True)
def _till_management_on(monkeypatch):
    """These tests cover Till Management, which is behind FEATURE_TILL_MANAGEMENT (off by default)."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "FEATURE_TILL_MANAGEMENT", True)


def key() -> str:
    return uuid.uuid4().hex


async def pay_expense(db, tenant, branch, cashier, amount):
    """An expense paid in cash from the till, as the Expenses module records and posts it."""
    now = datetime.now(UTC)
    db.add(Expense(tenant_id=tenant.id, reference=f"EXP-{key()[:6]}", title="Fuel", amount=amount, base_amount=Decimal(amount), expense_date=now.date(),
                   category="Transport", status="Approved", branch_id=branch.id, payment_method="Cash", created_by=cashier.id, created_at=now, paid_at=now))
    await post_journal(db, tenant.id, cashier.id, type="expense", description="Fuel", branch_id=branch.id,
                       lines=[("5100", "Operating Expenses", "debit", Decimal(amount), "Fuel"), ("1000", "Cash", "credit", Decimal(amount), "Cash")])
    await db.flush()


@pytest.mark.db
async def test_the_cash_chain_from_till_to_bank_never_counts_cash_twice(db, shop):  # noqa: F811
    tenant, kigali, _, p, a = shop
    cash_before = await balance(db, tenant, a["1000"])
    opened = await tills.open_session(db, p["cashier"], TillOpen(client_key=key(), till_label="Till 1", opening_float=Decimal(50000)))
    assert opened["status"] == "open" and opened["branch_id"] == kigali.id and opened["expected"] == 50000
    sales = [await sell(db, tenant, kigali, p["cashier"], 100000), await sell(db, tenant, kigali, p["cashier"], 50000)]
    await sell(db, tenant, kigali, p["cashier"], 30000, method="bank")  # bank money never enters the till
    await pay_expense(db, tenant, kigali, p["cashier"], 20000)
    live = await tills.session_detail(db, p["cashier"], opened["id"])
    assert (live["live"]["cash_sales"], live["live"]["cash_expenses"], live["live"]["expected"]) == (150000, 20000, 180000)

    closed = await tills.close_session(db, p["cashier"], opened["id"], TillClose(counted=Decimal(180000),
                                       handover=HandoverInput(amount=Decimal(180000), to_user_id=p["finance"].id)))
    assert (closed["status"], closed["variance"], closed["review_status"]) == ("closed", 0, "none")
    handover = next(m for m in closed["movements"] if m["kind"] == "handover")
    assert handover["ack_status"] == "pending" and handover["waiting_for"] == "Finance"
    with pytest.raises(ForbiddenError):
        await tills.acknowledge(db, p["manager"], handover["id"], Acknowledge(amount=Decimal(180000)))
    acked = await tills.acknowledge(db, p["finance"], handover["id"], Acknowledge(amount=Decimal(180000)))
    assert acked["ack_status"] == "acknowledged"

    # Finance banks the 150,000 of sales cash from the handover: the deposit names it, so the chain is kept.
    carried = await tills.handover_payments(db, p["finance"], handover["id"])
    assert set(carried["payment_ids"]) == {s.id for s in sales}
    made = await cc.create_deposit(db, p["finance"], deposit(sales, 150000, a["1010"]).model_copy(update={"handover_id": handover["id"]}))
    assert made["status"] == "confirmed"
    assert (await tills.session_detail(db, p["finance"], opened["id"]))["deposits_from_handover"][0]["reference"] == made["reference"]
    assert (await cc.collections(db, p["finance"], {}, 0, 50))["summary"]["outstanding"] == 0
    # The books: cash rose by the cash sales less the cash expense, then the deposit moved 150,000 to the bank. The till, the
    # handover and the acknowledgement posted nothing, and the float was never counted as new money.
    assert await balance(db, tenant, a["1000"]) == cash_before + 150000 - 20000 - 150000
    assert await balance(db, tenant, a["1010"]) == 30000 + 150000


@pytest.mark.db
async def test_a_closing_difference_must_be_explained_and_reviewed_by_someone_else(db, shop):  # noqa: F811
    tenant, kigali, _, p, _ = shop
    s = await tills.open_session(db, p["cashier"], TillOpen(client_key=key(), till_label="Till 2", opening_float=Decimal(10000)))
    await sell(db, tenant, kigali, p["cashier"], 5000)
    with pytest.raises(ValidationError, match="short by 1,000.00"):
        await tills.close_session(db, p["cashier"], s["id"], TillClose(counted=Decimal(14000)))
    closed = await tills.close_session(db, p["cashier"], s["id"], TillClose(counted=Decimal(14000), variance_reason="A 1,000 note was torn and returned"))
    assert (closed["expected"], closed["variance"], closed["review_status"]) == (15000, -1000, "pending_review")
    again = await tills.close_session(db, p["cashier"], s["id"], TillClose(counted=Decimal(1)))  # a repeated close changes nothing
    assert again["counted"] == 14000
    with pytest.raises(ForbiddenError):
        await tills.review_session(db, p["cashier"], s["id"], TillReview(action="approve"))
    inbox = await tills.inbox_extras(db, p["manager"])  # the routes add the till queues to the inbox when Till Management is on
    assert [t["id"] for t in inbox["tills"]] == [s["id"]]
    with pytest.raises(ValidationError, match="comment"):
        await tills.review_session(db, p["manager"], s["id"], TillReview(action="reject"))
    ok = await tills.review_session(db, p["manager"], s["id"], TillReview(action="approve", comment="Checked the torn note"))
    assert ok["review_status"] == "approved" and ok["variance"] == -1000  # approved, never adjusted away
    report = await tills.report(db, p["manager"], "till_variances", {})
    assert [r["reference"] for r in report["items"]] == [s["reference"]]


@pytest.mark.db
async def test_cash_in_counts_once_acknowledged_and_drops_leave_the_till(db, shop):  # noqa: F811
    tenant, kigali, _, p, _ = shop
    s = await tills.open_session(db, p["manager"], TillOpen(client_key=key(), till_label="Till 3", cashier_id=p["cashier"].id, opening_float=Decimal(0)))
    await sell(db, tenant, kigali, p["cashier"], 40000)
    given = await tills.record_movement(db, p["manager"], s["id"], MovementCreate(client_key=key(), kind="float_in", amount=Decimal(5000), reason="Change for the day"))
    assert given["live"]["expected"] == 40000 and given["live"]["cash_in_pending"] == 5000  # not in the till until the cashier confirms it
    float_in = given["movements"][0]
    with pytest.raises(ForbiddenError):
        await tills.acknowledge(db, p["manager"], float_in["id"], Acknowledge(amount=Decimal(5000)))  # not the one who gave it
    await tills.acknowledge(db, p["cashier"], float_in["id"], Acknowledge(amount=Decimal(5000)))
    with pytest.raises(ValidationError, match="can't take out"):
        await tills.record_movement(db, p["cashier"], s["id"], MovementCreate(client_key=key(), kind="drop", amount=Decimal(50000), to_location="Safe", reason="Too much cash"))
    dropped = await tills.record_movement(db, p["cashier"], s["id"], MovementCreate(client_key=key(), kind="drop", amount=Decimal(30000), to_location="Safe", reason="Too much cash"))
    assert dropped["live"]["expected"] == 15000
    drop = next(m for m in dropped["movements"] if m["kind"] == "drop")
    with pytest.raises(ForbiddenError):
        await tills.acknowledge(db, p["cashier"], drop["id"], Acknowledge(amount=Decimal(30000)))  # the sender can't confirm the safe
    with pytest.raises(ValidationError, match="explain the difference"):
        await tills.acknowledge(db, p["manager"], drop["id"], Acknowledge(amount=Decimal(29000)))
    disputed = await tills.acknowledge(db, p["manager"], drop["id"], Acknowledge(amount=Decimal(29000), note="Counted 29,000 in the bag"))
    assert disputed["ack_status"] == "disputed" and disputed["difference"] == -1000
    assert (await tills.report(db, p["finance"], "handovers", {}))["items"][0]["ack_status"] in ("disputed", "acknowledged")


@pytest.mark.db
async def test_one_open_till_per_cashier_and_per_name_retries_and_branch_limits(db, shop):  # noqa: F811
    _, _, _, p, _ = shop
    body = TillOpen(client_key=key(), till_label="Front", opening_float=Decimal(1000))
    first = await tills.open_session(db, p["cashier"], body)
    assert (await tills.open_session(db, p["cashier"], body))["id"] == first["id"]  # the same submit again
    with pytest.raises(ConflictError, match="already has an open till"):
        await tills.open_session(db, p["cashier"], TillOpen(client_key=key(), till_label="Back"))
    with pytest.raises(ConflictError, match="already open"):
        await tills.open_session(db, p["manager"], TillOpen(client_key=key(), till_label="front"))
    with pytest.raises(ForbiddenError):
        await tills.open_session(db, p["cashier"], TillOpen(client_key=key(), till_label="X", cashier_id=p["manager"].id))
    with pytest.raises(NotFoundError):
        await tills.session_detail(db, p["other"], first["id"])  # another branch's cashier
    with pytest.raises((ForbiddenError, NotFoundError)):
        await tills.close_session(db, p["other"], first["id"], TillClose(counted=Decimal(1000)))
    assert [t["id"] for t in (await tills.sessions(db, p["cashier"], {}, 0, 10))["items"]] == [first["id"]]
    overview = await tills.till_overview(db, p["manager"])
    assert overview["kpis"]["open_tills"] == 1 and overview["kpis"]["cash_in_tills"] == 1000
