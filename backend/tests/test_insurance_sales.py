"""Insurance and the sale: optional for the customer, split at the sale, claimed from the insurer, and always balanced in the books."""
import io
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import case, func, select

from app.core import access
from app.core.config import settings
from app.main import app
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.models.transaction_line import TransactionLine
from app.modules.insurance.calculator import Cover, SaleLine, split_sale
from app.modules.insurance.models import InsuranceClaim
from app.modules.insurance.report import HEADERS, split_batches
from app.modules.inventory.models.category import Category
from app.modules.inventory.models.product import Product
from app.modules.sales.models.customer import Customer
from app.modules.tenants.models import Role
from app.modules.tenants.service.role import ensure_permissions_seeded
from tests.test_sales_team import API, team

INS = f"{API}/insurance"
TODAY = datetime.now(UTC).date()
D = Decimal


# ── The calculator ───────────────────────────────────────────────────────────

def rule(percent, product=None, category=None, cap=None, start=None, end=None, active=True, plan_id=None):
    return SimpleNamespace(coverage_percent=D(percent), plan_id=plan_id, product_id=product, category_id=category, maximum_amount=None if cap is None else D(cap),
                           valid_from=start, valid_until=end, is_active=active)


def plan(percent, cap=None):
    return Cover(D(percent), None if cap is None else D(cap))


def line(gross, product=None, category=None):
    return SaleLine(product_id=product, category_id=category, name="x", quantity=D(1), gross=D(gross))


def test_the_most_specific_rule_in_force_decides_each_line():
    p, c = uuid.uuid4(), uuid.uuid4()
    rules = [rule(10), rule(50, category=c), rule(90, product=p)]
    out = split_sale(plan(80), rules, [line(1000, p, c), line(1000, uuid.uuid4(), c), line(1000, uuid.uuid4())], TODAY, 0)
    assert [(x.insurer, x.basis) for x in out.lines] == [(D(900), "product"), (D(500), "category"), (D(100), "all_products")]
    assert split_sale(plan(80), [], [line(1000)], TODAY, 0).insurer == 800
    past = [rule(90, product=p, end=TODAY - timedelta(days=1)), rule(90, product=p, start=TODAY + timedelta(days=1)), rule(90, product=p, active=False)]
    assert split_sale(plan(80), past, [line(1000, p)], TODAY, 0).lines[0].basis == "cover"
    # at the same level the rule of the card's own plan beats one for all of the insurer's cards; a closer level still wins
    mine = [rule(60, product=p), rule(70, product=p, plan_id=uuid.uuid4()), rule(95, plan_id=uuid.uuid4())]
    assert split_sale(plan(80), mine, [line(1000, p)], TODAY, 0).insurer == 700


def test_caps_limit_the_line_and_the_sale_and_the_parts_always_add_up():
    p = uuid.uuid4()
    out = split_sale(plan(80), [rule(90, product=p, cap=300)], [line(1000, p)], TODAY, 0)
    assert (out.insurer, out.patient, out.lines[0].capped) == (D(300), D(700), True)
    out = split_sale(plan(100, cap=1000), [], [line(999), line(999), line(999)], TODAY, 0)
    assert out.sale_capped and out.insurer == 1000 and out.patient == 1997 and all(x.insurer >= 0 for x in out.lines)
    assert split_sale(plan("33.3333"), [], [line(100)], TODAY, 0).insurer == 33
    assert split_sale(plan(0), [], [line(100)], TODAY, 0).eligible == 0


def test_only_approvers_set_up_answer_and_record_the_insurers_money():
    held = ["insurance:update", "insurance:create"]
    assert access.decide("insurance", "POST", "/insurance/claims/submit", held)[0]
    for path in ("claims/1/decision", "remittances", "remittances/1/reverse", "providers", "providers/common", "plans", "rules"):
        assert not access.decide("insurance", "POST", f"/insurance/{path}", held)[0], path
        assert access.decide("insurance", "POST", f"/insurance/{path}", ["insurance:approve"])[0], path
    for path in ("plans/1", "rules/1"):
        assert not access.decide("insurance", "PATCH", f"/insurance/{path}", held)[0], path
    assert access.decide("insurance", "POST", "/insurance/preview", ["pos:create"])[0]  # the till shows the split before charging
    assert not access.decide("insurance", "POST", "/insurance/preview", ["hr:read"])[0]


# ── Through the API ──────────────────────────────────────────────────────────

class World:
    """A pharmacy with an 80% plan, one insured customer and one without insurance."""

    def __init__(self, db, parts):
        self.db = db
        self.tenant, self.ann, self.ben, self.owner, self.client, self._sale = parts

    async def ledger(self):
        signed = func.sum(case((TransactionLine.type == "debit", TransactionLine.amount), else_=-TransactionLine.amount))
        rows = (await self.db.execute(select(Account.code, signed).select_from(TransactionLine).join(Transaction, Transaction.id == TransactionLine.transaction_id)
                                      .join(Account, Account.id == TransactionLine.account_id).where(Transaction.tenant_id == self.tenant.id, Transaction.status == "Posted")
                                      .group_by(Account.code))).all()
        out = {code: D(amount) for code, amount in rows}
        assert sum(out.values()) == 0, out  # every journal balances
        return lambda code: out.get(code, D(0))

    def body(self, qty=10, insured=True, **extra):
        values = {"customer_id": str(self.patient.id), "insurance_card_id": self.coverage["id"]} if insured else {}
        out = self._sale(qty, **{**values, **extra})
        if insured and "amount_paid" not in extra:
            out.pop("amount_paid")
            out.pop("amount_tendered")
        return out

    async def sell(self, c, qty=10, **extra):
        made = await c.post(f"{API}/sales/orders", json=self.body(qty, **extra))
        assert made.status_code == 201, made.text
        return made.json()["data"]

    async def claim(self, c, order_id):
        found = (await c.get(f"{INS}/claims")).json()["data"]["items"]
        mine = next((x for x in found if x["order_id"] == order_id), None)
        return (await c.get(f"{INS}/claims/{mine['id']}")).json()["data"] if mine else None

    async def send(self, c, claim, status=200):
        res = await c.post(f"{INS}/claims/submit", json={"claim_ids": [claim["id"]]})
        assert res.status_code == status, res.text
        return await self.claim(c, claim["order_id"]) if status == 200 else res.json()

    async def answer(self, c, claim, approved, reason=None, status=200):
        res = await c.post(f"{INS}/claims/{claim['id']}/decision", json={"approved_amount": approved, "reason": reason})
        assert res.status_code == status, res.text
        return res.json()["data"] if status == 200 else res.json()

    async def pay(self, c, claim, amount, status=200, **extra):
        res = await c.post(f"{INS}/remittances", json={"provider_id": self.provider["id"], "amount": amount, "payment_reference": "TRX-1",
                                                       "lines": [{"claim_id": claim["id"], "amount": amount}], **extra})
        assert res.status_code == status, res.text
        return res.json()["data"] if status == 200 else res.json()


@pytest.fixture
async def world(db, monkeypatch):
    parts = await team(db, monkeypatch)
    w = World(db, parts)
    w.tenant.features = {"insurance": True}
    w.patient = Customer(tenant_id=w.tenant.id, name="Insured Patient", customer_type="individual")
    w.other = Customer(tenant_id=w.tenant.id, name="Cash Patient", customer_type="individual")
    db.add_all([w.patient, w.other])
    await db.flush()
    w.product = (await db.execute(select(Product).where(Product.tenant_id == w.tenant.id))).scalar_one()
    async with w.client(w.owner) as c:
        async def make(path, body):
            res = await c.post(f"{INS}/{path}", json=body)
            assert res.status_code == 201, res.text
            return res.json()["data"]
        w.make = make
        w.provider = await make("providers", {"name": "Health Fund", "code": "hf", "coverage_percent": 100, "email": "claims@hf.example"})
        w.plan = await make("plans", {"provider_id": w.provider["id"], "name": "Standard", "code": "std", "coverage_percent": 80})
        w.coverage = await make("cards", {"customer_id": str(w.patient.id), "provider_id": w.provider["id"], "plan_id": w.plan["id"], "member_number": "C-1", "insurance_type": "public"})
    yield w
    app.dependency_overrides.clear()


@pytest.mark.db
async def test_insurance_is_off_until_the_business_switches_it_on(db, monkeypatch):
    from app.modules.tenants.service.feature import module_status, set_module_activation
    tenant, _ann, _ben, owner, client, _sale = await team(db, monkeypatch)
    monkeypatch.setattr(settings, "ENFORCE_PLAN_ENTITLEMENTS", True)
    try:
        assert await module_status(db, tenant.id, "insurance") == "not_included"
        async with client(owner) as c:
            assert (await c.post(f"{INS}/providers", json={"name": "Fund", "code": "F"})).status_code == 403
            assert (await c.post(f"{API}/sales/customers", json={"name": "Shopper", "tin": "123456789"})).status_code in (200, 201)
        tenant.features = {"insurance": True}  # Pesaa includes it for this business
        await db.flush()
        assert await module_status(db, tenant.id, "insurance") == "enabled"
        await set_module_activation(db, tenant.id, "insurance", False)
        assert await module_status(db, tenant.id, "insurance") == "available"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.db
async def test_customers_without_insurance_are_saved_and_pay_100_percent(world):
    w = world
    async with w.client(w.owner) as c:
        saved = await c.post(f"{API}/sales/customers", json={"name": "No Card", "tin": "111222333"})
        assert saved.status_code in (200, 201), saved.text
        order = await w.sell(c, 10, insured=False, customer_id=saved.json()["data"]["id"])
        assert order["amount_paid"] == 1000 and order["insurance_amount"] == 0 and order["customer_total"] == 1000 and order["payment_status"] == "Paid"
        assert await w.claim(c, order["id"]) is None
        # an insured customer may still pay everything themselves
        assert (await w.sell(c, 1, insured=False, customer_id=str(w.patient.id)))["insurance_amount"] == 0
    book = await w.ledger()
    assert book("1000") == 1100 and book("1110") == 0


@pytest.mark.db
async def test_a_customer_and_their_card_are_saved_together_or_not_at_all(world):
    w = world
    body = {"name": "New Member", "tin": "444555666", "insurance": {"provider_id": w.provider["id"], "plan_id": w.plan["id"], "member_number": "C-9", "insurance_type": "private"}}
    async with w.client(w.owner) as c:
        made = await c.post(f"{API}/sales/customers", json=body)
        assert made.status_code in (200, 201), made.text
        cards = (await c.get(f"{INS}/cards", params={"customer_id": made.json()["data"]["id"]})).json()["data"]
        assert [(x["member_number"], x["insurance_type"], x["unusable_reason"]) for x in cards] == [("C-9", "private", None)]
        found = (await c.get(f"{API}/sales/customers", params={"search": "C-9"})).json()["data"]["items"]
        assert [x["name"] for x in found] == ["New Member"]
        again = await c.post(f"{API}/sales/customers", json={**body, "name": "Copy", "tin": "777888999"})
        assert again.status_code == 409 and "insurance.member_number" in again.json()["field_errors"]
        born = await c.post(f"{API}/sales/customers", json={"name": "Born", "source": "pos", "birthday": "1990-05-02"})
        assert born.status_code in (200, 201), born.text
        assert (await w.db.get(Customer, uuid.UUID(born.json()["data"]["id"]))).birthday.isoformat() == "1990-05-02"
        unborn = await c.post(f"{API}/sales/customers", json={"name": "Later", "source": "pos", "birthday": "2999-01-01"})
        assert unborn.status_code == 422 and "birthday" in unborn.json()["field_errors"]


@pytest.mark.db
async def test_an_insured_sale_splits_the_money_and_opens_a_claim(world):
    w = world
    async with w.client(w.owner) as c:
        preview = await c.post(f"{INS}/preview", json={"card_id": w.coverage["id"], "customer_id": str(w.patient.id),
                                                        "items": [{"product_id": str(w.product.id), "product_name": "Widget", "line_total": 1000}]})
        assert preview.status_code == 200, preview.text
        assert D(preview.json()["data"]["insurer_amount"]) == 800
        body = w.body(10, expected_insurance_amount=800)
        order = (await c.post(f"{API}/sales/orders", json=body)).json()["data"]
        assert (order["total"], order["insurance_amount"], order["customer_total"], order["outstanding_balance"]) == (1000, 800, 200, 0)
        replay = (await c.post(f"{API}/sales/orders", json=body)).json()["data"]
        assert replay["id"] == order["id"]  # a retry never makes a second claim
        claim = await w.claim(c, order["id"])
        assert claim["status"] == "Pending" and D(claim["claimed_amount"]) == 800 and D(claim["copay_amount"]) == 200 and len(claim["items"]) == 1
        assert (await c.get(f"{INS}/claims")).json()["data"]["total"] == 1
        book = await w.ledger()
        assert (book("1000"), book("1100"), book("1110")) == (200, 0, 800)
        # the till's figure no longer matches: nobody is charged a surprise
        stale = await c.post(f"{API}/sales/orders", json=w.body(10, expected_insurance_amount=500))
        assert stale.status_code == 409 and stale.json()["code"] == "INSURANCE_CHANGED"


@pytest.mark.db
async def test_the_printed_receipt_says_who_pays_what(world, monkeypatch):
    from app.modules.sales.service import receipt_pdf
    seen: list[tuple[str, str]] = []
    rows = receipt_pdf._rows
    monkeypatch.setattr(receipt_pdf, "_rows", lambda pairs, *a, **k: (seen.extend(pairs), rows(pairs, *a, **k))[1])
    w = world
    async with w.client(w.owner) as c:
        for insured in (True, False):
            seen.clear()
            order = await w.sell(c, insured=insured)
            res = await c.get(f"{API}/sales/orders/{order['id']}/receipt.pdf")
            assert res.status_code == 200 and res.content[:4] == b"%PDF", res.text[:300]
            labels = [label for label, _ in seen]
            assert ("Insurance covers" in labels, "Customer paid (Cash)" in labels, "Payment Method" in labels) == (insured, insured, not insured)


@pytest.mark.db
async def test_full_cover_credit_and_split_payments_only_concern_the_customers_part(world):
    w = world
    async with w.client(w.owner) as c:
        too_much = await c.post(f"{API}/sales/orders", json=w.body(10, payments=[{"method": "cash", "amount": 150}, {"method": "mobile", "amount": 100}]))
        assert too_much.status_code == 422
        part = await w.sell(c, 10, payments=[{"method": "cash", "amount": 150}, {"method": "mobile", "amount": 50}])
        assert part["outstanding_balance"] == 0 and len(part["payments"]) == 3
        owed = await w.sell(c, 10, amount_paid=50, due_date=(TODAY + timedelta(days=7)).isoformat())
        assert owed["outstanding_balance"] == 150 and float(owed["credit_base"]) == 150
        assert (await c.patch(f"{INS}/plans/{w.plan['id']}", json={"coverage_percent": 100})).status_code == 200
        free = await w.sell(c, 10)
        assert free["insurance_amount"] == 1000 and free["customer_total"] == 0 and free["payment_status"] == "Paid"
        assert (await c.patch(f"{INS}/plans/{w.plan['id']}", json={"coverage_percent": 0})).status_code == 200
        nothing = await w.sell(c, 10)
        assert nothing["insurance_amount"] == 0 and nothing["amount_paid"] == 1000 and await w.claim(c, nothing["id"]) is None
    await w.ledger()


@pytest.mark.db
async def test_only_the_customers_own_valid_membership_can_be_used(world):
    w = world
    async with w.client(w.owner) as c:
        async def refused(**extra):
            res = await c.post(f"{API}/sales/orders", json=w.body(1, **extra))
            assert res.status_code == 422 and "insurance_card_id" in res.json()["field_errors"], res.text
        await refused(customer_id=str(w.other.id))
        await refused(customer_id=None)
        await refused(insurance_card_id=str(uuid.uuid4()))
        await c.patch(f"{INS}/cards/{w.coverage['id']}", json={"expires_on": (TODAY - timedelta(days=1)).isoformat()})
        await refused()
        await c.patch(f"{INS}/cards/{w.coverage['id']}", json={"expires_on": None})
        await c.patch(f"{INS}/providers/{w.provider['id']}", json={"is_active": False})
        await refused()
        assert (await c.post(f"{API}/sales/orders", json=w.body(1, insured=False, payment_method="insurance"))).status_code == 422
    w.ann.disabled_modules = ["insurance"]
    await w.db.flush()
    async with w.client(w.ann) as c:
        assert (await c.post(f"{API}/sales/orders", json=w.body(1))).status_code == 403
        assert (await c.post(f"{API}/sales/orders", json=w.body(1, insured=False))).status_code == 201


@pytest.mark.db
async def test_a_claim_is_sent_accepted_paid_and_the_payment_undone(world):
    w = world
    async with w.client(w.owner) as c:
        claim = await w.claim(c, (await w.sell(c))["id"])
        assert (await w.send(c, claim))["status"] == "Submitted"
        await w.send(c, claim, 422)
        assert (await w.answer(c, claim, 800))["status"] == "Approved"
        assert "paid_on" in (await w.pay(c, claim, 800, 422, paid_on=(TODAY + timedelta(days=3)).isoformat()))["field_errors"]
        await w.pay(c, claim, 900, 422)
        first = await w.pay(c, claim, 300)
        part = await w.claim(c, claim["order_id"])
        assert part["status"] == "PartlyPaid" and part["outstanding"] == 500
        await w.pay(c, claim, 500)
        assert (await w.claim(c, claim["order_id"]))["status"] == "Paid"
        book = await w.ledger()
        assert (book("1010"), book("1110")) == (800, 0)
        total = (await c.get(f"{INS}/summary")).json()["data"]
        assert total["paid_amount"] == total["received_this_month"] == 800 and total["owed_by"] == [] and total["setup"]["cards"]["active"] == 1

        undo = f"{INS}/remittances/{first['id']}/reverse"
        assert (await c.post(undo, json={"reason": ""})).status_code == 422
        assert (await c.post(undo, json={"reason": "Wrong claim"})).status_code == 200
        assert (await c.post(undo, json={"reason": "Wrong claim"})).status_code == 409
        back = await w.claim(c, claim["order_id"])
        assert back["status"] == "PartlyPaid" and back["paid_amount"] == 500 and [bool(p["reversed_at"]) for p in back["payments"]].count(True) == 1
        book = await w.ledger()
        assert (book("1010"), book("1110")) == (500, 300)
        assert (await c.get(f"{INS}/summary")).json()["data"]["received_this_month"] == 500
        await w.pay(c, claim, 300)  # can be paid again
        book = await w.ledger()
        assert (book("1010"), book("1110")) == (800, 0)


@pytest.mark.db
async def test_what_the_insurer_refuses_becomes_the_customers_debt(world):
    w = world
    async with w.client(w.owner) as c:
        order = await w.sell(c)
        claim = await w.claim(c, order["id"])
        await w.send(c, claim)
        assert "reason" in (await w.answer(c, claim, 0, status=422))["field_errors"]
        assert "approved_amount" in (await w.answer(c, claim, 801, "Too high", 422))["field_errors"]
        partial = await w.answer(c, claim, 500, "Price above tariff")
        assert (partial["status"], partial["outstanding"], partial["rejected_amount"]) == ("Approved", 500, 300)
        now = (await c.get(f"{API}/sales/orders/{order['id']}")).json()["data"]
        assert now["outstanding_balance"] == 300 and now["due_date"] and now["insurance_amount"] == 500
        book = await w.ledger()
        assert (book("1100"), book("1110")) == (300, 500)
        assert (await c.post(f"{API}/sales/orders/{order['id']}/payments", json={"amount": 300, "payment_method": "insurance"})).status_code == 422
        assert (await c.post(f"{API}/sales/orders/{order['id']}/payments", json={"amount": 300, "payment_method": "cash"})).status_code in (200, 201)
        assert "approved_amount" in (await w.answer(c, claim, 600, "More", 422))["field_errors"]  # an answer can only be lowered
        assert (await w.answer(c, claim, 0, "Card was suspended"))["status"] == "Rejected"
        book = await w.ledger()
        assert (book("1000"), book("1100"), book("1110")) == (500, 500, 0)


@pytest.mark.db
async def test_the_insurers_share_cannot_be_reversed_as_an_ordinary_payment(world):
    w = world
    async with w.client(w.owner) as c:
        order = await w.sell(c)
        share = next(p for p in (await c.get(f"{API}/sales/orders/{order['id']}/payments")).json()["data"] if p["payment_method"] == "insurance")
        res = await c.post(f"{API}/sales/payments/{share['id']}/reverse", json={"reason": "try"})
        assert res.status_code in (404, 422)
    from app.core.exceptions import ValidationError
    from app.modules.sales.schemas import OrderPaymentReverse
    from app.modules.sales.service.order_payment import reverse_payment
    with pytest.raises(ValidationError, match="insurer's share"):
        await reverse_payment(w.db, w.tenant.id, w.owner.id, None, uuid.UUID(share["id"]), OrderPaymentReverse(reason="try"))


@pytest.mark.db
async def test_a_void_cancels_an_unpaid_claim_and_is_refused_once_it_is_paid(world):
    from app.core.exceptions import ValidationError
    from app.modules.sales.service.order import void_order
    w = world
    async with w.client(w.owner) as c:
        first = await w.sell(c)
        await void_order(w.db, w.tenant.id, uuid.UUID(first["id"]), w.owner.id, "Owner", "Entered twice")
        assert (await w.claim(c, first["id"]))["status"] == "Cancelled"
        book = await w.ledger()
        assert (book("1000"), book("1100"), book("1110"), book("4000")) == (0, 0, 0, 0)
        second = await w.sell(c)
        claim = await w.claim(c, second["id"])
        await w.answer(c, claim, 800)
        await w.pay(c, claim, 800)
        with pytest.raises(ValidationError, match="already paid part of claim"):
            await void_order(w.db, w.tenant.id, uuid.UUID(second["id"]), w.owner.id, "Owner", "Entered twice")


@pytest.mark.db
async def test_a_return_gives_the_customer_only_their_part_and_reduces_the_claim(world):
    w = world
    async with w.client(w.owner) as c:
        order = await w.sell(c)
        item = order["items"][0]

        async def give_back(qty):
            res = await c.post(f"{API}/sales/returns", json={
                "order_id": order["id"], "customer_id": str(w.patient.id), "status": "Approved", "return_date": TODAY.isoformat(), "refund_method": "cash",
                "items": [{"order_item_id": item["id"], "product_id": item["product_id"], "product_name": item["product_name"], "quantity": qty, "refund_per_unit": 100}]})
            assert res.status_code == 201, res.text
            return res.json()["data"]
        returned = await give_back(4)
        assert returned["refund_amount"] == 400 and D(returned["insurance_refund_amount"]) == 320
        claim = await w.claim(c, order["id"])
        assert D(claim["outstanding"]) == 480 and D(claim["copay_amount"]) == 120 and D(claim["returned_amount"]) == 320 and D(claim["items"][0]["quantity"]) == 6
        book = await w.ledger()
        assert (book("1000"), book("1100"), book("1110")) == (120, 0, 480)
        # the rest is refused by the insurer: only what is left is owed by the customer
        await w.answer(c, claim, 0, "Not covered")
        book = await w.ledger()
        assert (book("1100"), book("1110")) == (480, 0)
        assert (await c.get(f"{API}/sales/orders/{order['id']}")).json()["data"]["outstanding_balance"] == 480


@pytest.mark.db
async def test_returning_everything_cancels_the_claim(world):
    w = world
    async with w.client(w.owner) as c:
        order = await w.sell(c)
        item = order["items"][0]
        res = await c.post(f"{API}/sales/returns", json={
            "order_id": order["id"], "customer_id": str(w.patient.id), "status": "Pending", "return_date": TODAY.isoformat(), "refund_method": "cash",
            "items": [{"order_item_id": item["id"], "product_id": item["product_id"], "product_name": "Widget", "quantity": 10, "refund_per_unit": 100}]})
        assert D((await w.claim(c, order["id"]))["outstanding"]) == 800  # nothing moves before approval
        assert (await c.patch(f"{API}/sales/returns/{res.json()['data']['id']}", json={"status": "Approved"})).status_code == 200
        assert (await w.claim(c, order["id"]))["status"] == "Cancelled"
    book = await w.ledger()
    assert (book("1000"), book("1100"), book("1110")) == (0, 0, 0)


@pytest.mark.db
async def test_a_correction_rewrites_an_unanswered_claim(world):
    from app.core.exceptions import ConflictError, ValidationError
    from app.modules.sales.schemas.order import OrderCorrection
    from app.modules.sales.service.order import correct_order
    w = world

    def fix(qty, **extra):
        return OrderCorrection(reason="Wrong quantity", items=[{"product_id": w.product.id, "product_name": "Widget", "unit_price": 100, "quantity": qty}], **extra)
    async with w.client(w.owner) as c:
        order = await w.sell(c)
        oid = uuid.UUID(order["id"])
        await w.send(c, await w.claim(c, order["id"]))
        with pytest.raises(ValidationError):
            await correct_order(w.db, w.tenant.id, oid, fix(20, customer_id=w.other.id), w.owner.id, "Owner")
        done = await correct_order(w.db, w.tenant.id, oid, fix(20), w.owner.id, "Owner")
        assert (done.total, done.insurance_amount, done.outstanding_balance) == (2000, 1600, 200)
        claim = await w.claim(c, order["id"])
        assert claim["status"] == "Pending" and D(claim["claimed_amount"]) == 1600 and claim["submitted_at"] is None
        book = await w.ledger()
        assert (book("1000"), book("1100"), book("1110")) == (200, 200, 1600)
        await w.answer(c, claim, 1600)
        with pytest.raises(ConflictError, match="already answered"):
            await correct_order(w.db, w.tenant.id, oid, fix(5), w.owner.id, "Owner")


@pytest.mark.db
async def test_a_held_sale_opens_its_claim_only_when_it_is_approved(world):
    w = world
    w.tenant.approval_rules = {"sale_approval": True}
    await w.db.flush()
    async with w.client(w.ann) as c:
        held = await w.sell(c)
        assert held["status"] == "Awaiting Approval" and held["insurance_card_id"] == w.coverage["id"]
    async with w.client(w.owner) as c:
        assert await w.claim(c, held["id"]) is None
        done = (await c.post(f"{API}/sales/orders/{held['id']}/approve", json={"note": "ok"})).json()["data"]
        assert done["status"] == "Completed" and done["insurance_amount"] == 800 and done["outstanding_balance"] == 0
        assert (await w.claim(c, held["id"]))["status"] == "Pending"
    book = await w.ledger()
    assert (book("1000"), book("1110")) == (200, 800)


@pytest.mark.db
async def test_setup_refuses_what_would_make_the_split_unclear(world):
    w = world
    category = Category(tenant_id=w.tenant.id, name="Medicine")
    w.db.add(category)
    await w.db.flush()
    async with w.client(w.owner) as c:
        async def post(path, body):
            res = await c.post(f"{INS}/{path}", json=body)
            return res.status_code, res.json().get("field_errors") or {}
        assert (await post("providers", {"name": "Bad", "code": "B", "email": "not-an-email"}))[0] == 422
        rule_ = {"provider_id": w.provider["id"], "plan_id": w.plan["id"], "category_id": str(category.id), "coverage_percent": 50}
        assert (await post("rules", {**rule_, "valid_until": "2026-01-31"}))[0] == 201
        assert (await post("rules", {**rule_, "valid_from": "2026-01-15"}))[0] == 409
        assert (await post("rules", {**rule_, "valid_from": "2026-02-01"}))[0] == 201
        assert (await post("rules", {"provider_id": w.provider["id"], "plan_id": w.plan["id"], "coverage_percent": 50}))[0] == 201  # another scope
        assert (await post("rules", {"provider_id": w.provider["id"], "plan_id": w.plan["id"], "coverage_percent": 60}))[0] == 409
        assert (await c.patch(f"{INS}/plans/{w.plan['id']}", json={"name": None})).status_code == 422
        old = await w_make(c, "plans", {"provider_id": w.provider["id"], "name": "Old", "code": "old", "coverage_percent": 10, "valid_until": "2020-01-01"})
        status, fields = await post("cards", {"customer_id": str(w.other.id), "provider_id": w.provider["id"], "plan_id": old["id"], "member_number": "X"})
        assert status == 422 and "plan_id" in fields
        await w.sell(c, 1)
        assert (await c.patch(f"{INS}/cards/{w.coverage['id']}", json={"member_number": "C-2"})).status_code == 409  # used: a new card is added instead
        assert (await c.get(f"{INS}/claims")).json()["data"]["items"][0]["member_number"] == "C-1"  # a claim keeps the number it was made with
        assert "plan_id" in (await post("cards", {"customer_id": str(w.patient.id), "provider_id": w.provider["id"], "member_number": "C-4"}))[1]  # this insurer has plans
        second = await w_make(c, "cards", {"customer_id": str(w.patient.id), "provider_id": w.provider["id"], "plan_id": w.plan["id"], "member_number": "C-3", "is_primary": True})
        cards = (await c.get(f"{INS}/cards", params={"customer_id": str(w.patient.id)})).json()["data"]
        assert [x["id"] for x in cards if x["is_primary"]] == [second["id"]]  # one main membership
        await c.patch(f"{INS}/providers/{w.provider['id']}", json={"is_active": False})
        assert (await post("plans", {"provider_id": w.provider["id"], "name": "New", "code": "new", "coverage_percent": 10}))[0] == 422


async def w_make(c, path, body):
    res = await c.post(f"{INS}/{path}", json=body)
    assert res.status_code == 201, res.text
    return res.json()["data"]


@pytest.mark.db
async def test_another_business_sees_and_touches_nothing(world, db, monkeypatch):
    w = world
    async with w.client(w.owner) as c:
        claim = await w.claim(c, (await w.sell(c))["id"])
    tenant, _a, _b, owner, client, sale = await team(db, monkeypatch)
    tenant.features = {"insurance": True}
    await db.flush()
    async with client(owner) as c:
        for path in ("providers", "cards"):
            assert (await c.get(f"{INS}/{path}")).json()["data"] == []
        for path in ("plans", "rules", "claims"):
            assert (await c.get(f"{INS}/{path}")).json()["data"]["total"] == 0
        assert (await c.get(f"{INS}/claims/{claim['id']}")).status_code == 404
        await w.answer(c, claim, 0, "No", 404)
        assert (await c.post(f"{INS}/claims/submit", json={"claim_ids": [claim["id"]]})).status_code in (404, 422)
        assert (await c.patch(f"{INS}/cards/{w.coverage['id']}", json={"is_active": False})).status_code == 404
        assert (await c.post(f"{API}/sales/orders", json=sale(1, insurance_card_id=w.coverage["id"]))).status_code == 422


@pytest.mark.db
async def test_staff_submit_claims_but_only_approvers_answer_them(world):
    w = world
    async with w.client(w.ann) as c:
        claim = await w.claim(c, (await w.sell(c))["id"])
        await w.send(c, claim)
        await w.answer(c, claim, 800, status=403)
        added = await c.post(f"{INS}/cards", json={"customer_id": str(w.other.id), "provider_id": w.provider["id"], "plan_id": w.plan["id"], "member_number": "C-7"})
        assert added.status_code == 201  # serving a customer includes recording their card
        assert (await c.post(f"{INS}/providers", json={"name": "Mine", "code": "M"})).status_code == 403
    catalog = {p.name: p for p in await ensure_permissions_seeded(w.db)}
    role = Role(tenant_id=w.tenant.id, name="Claims officer", permissions=[catalog["insurance:approve"]])
    w.db.add(role)
    await w.db.flush()
    w.ben.role_id = role.id
    await w.db.flush()
    w.db.expire(w.ben)
    await w.db.refresh(w.ben)
    async with w.client(w.ben) as c:
        assert (await w.answer(c, claim, 800))["status"] == "Approved"


@pytest.mark.db
async def test_claims_are_filtered_by_insurer_and_sale_date(world):
    w = world
    async with w.client(w.owner) as c:
        await w.sell(c)

        async def total(**params):
            return (await c.get(f"{INS}/claims", params=params)).json()["data"]["total"]
        assert await total(provider_id=w.provider["id"], date_from=TODAY.isoformat(), date_to=(TODAY + timedelta(days=1)).isoformat()) == 1
        assert await total(provider_id=str(uuid.uuid4())) == 0 and await total(date_to=date(2020, 1, 1).isoformat()) == 0
        assert await total(q="C-1", status="Pending") == 1 and await total(status="Paid") == 0 and await total(status="to_collect") == 0
    assert (await w.db.execute(select(func.count()).select_from(InsuranceClaim).where(InsuranceClaim.tenant_id == w.tenant.id))).scalar_one() == 1


@pytest.mark.db
async def test_an_insurer_without_plans_uses_its_own_share_limit_and_rules(world):
    w = world
    async with w.client(w.owner) as c:
        async def make(path, body):
            return await w_make(c, path, body)
        fund = await make("providers", {"name": "No Plans", "coverage_percent": 70, "maximum_amount": 500})
        card = await make("cards", {"customer_id": str(w.other.id), "provider_id": fund["id"], "member_number": "N-1"})
        assert card["plan_id"] is None and card["effective_coverage_percent"] == 70

        async def covered(qty):
            made = await w.sell(c, qty, customer_id=str(w.other.id), insurance_card_id=card["id"])
            return made["insurance_amount"]
        assert await covered(5) == 350 and await covered(10) == 500  # at most 500 a sale
        await make("rules", {"provider_id": fund["id"], "product_id": str(w.product.id), "coverage_percent": 20})
        assert await covered(10) == 200
        # the card's own share is only the default: the rule still decides this product
        card = await make("cards", {"customer_id": str(w.other.id), "provider_id": fund["id"], "member_number": "N-1", "coverage_percent": 90})
        assert card["effective_coverage_percent"] == 90
        assert await covered(10) == 200
        # a card can't take another insurer's plan
        card = await make("cards", {"customer_id": str(w.other.id), "provider_id": fund["id"], "member_number": "N-2"})
        res = await c.patch(f"{INS}/cards/{card['id']}", json={"plan_id": w.plan["id"]})
        assert res.status_code == 422 and "plan_id" in res.json()["field_errors"]


@pytest.mark.db
async def test_one_payment_settles_several_claims_and_a_partly_paid_claim_limits_returns(world):
    w = world
    async with w.client(w.owner) as c:
        orders = [await w.sell(c), await w.sell(c, 5)]
        claims = [await w.claim(c, o["id"]) for o in orders]
        for x in claims:
            await w.answer(c, x, x["claimed_amount"])
        await w.pay(c, claims[0], 1000, lines=[{"claim_id": claims[0]["id"], "amount": 600}, {"claim_id": claims[1]["id"], "amount": 400}])
        assert [(await w.claim(c, o["id"]))["status"] for o in orders] == ["PartlyPaid", "Paid"]

        async def give_back(order, qty):
            item = order["items"][0]
            return await c.post(f"{API}/sales/returns", json={
                "order_id": order["id"], "customer_id": str(w.patient.id), "status": "Approved", "return_date": TODAY.isoformat(), "refund_method": "cash",
                "items": [{"order_item_id": item["id"], "product_id": item["product_id"], "product_name": "Widget", "quantity": qty, "refund_per_unit": 100}]})
        assert (await give_back(orders[1], 1)).status_code == 409  # fully paid: undo the payment first
        assert (await give_back(orders[0], 2)).status_code == 201  # 160 of the 200 still owed
        left = await w.claim(c, orders[0]["id"])
        assert (left["status"], left["outstanding"]) == ("PartlyPaid", 40)
        assert (await give_back(orders[0], 1)).status_code == 409
    book = await w.ledger()
    assert (book("1010"), book("1110")) == (1000, 40)


@pytest.mark.db
async def test_older_claims_without_lines_can_still_be_returned(world):
    w = world
    async with w.client(w.owner) as c:
        order = await w.sell(c)
        claim = (await w.db.execute(select(InsuranceClaim).where(InsuranceClaim.order_id == uuid.UUID(order["id"])))).scalar_one()
        claim.items = []
        await w.db.flush()
        item = order["items"][0]
        res = await c.post(f"{API}/sales/returns", json={
            "order_id": order["id"], "customer_id": str(w.patient.id), "status": "Approved", "return_date": TODAY.isoformat(), "refund_method": "cash",
            "items": [{"order_item_id": item["id"], "product_id": item["product_id"], "product_name": "Widget", "quantity": 4, "refund_per_unit": 100}]})
        assert res.status_code == 201 and D(res.json()["data"]["insurance_refund_amount"]) == 320, res.text
        assert (await w.claim(c, order["id"]))["outstanding"] == 480


@pytest.mark.db
async def test_claims_of_other_branches_are_out_of_reach(world):
    from app.core.exceptions import AppError
    from app.modules.insurance import service
    from app.modules.insurance.schemas import RemittanceIn
    w = world
    async with w.client(w.owner) as c:
        claim = await w.claim(c, (await w.sell(c))["id"])
    cid, elsewhere = uuid.UUID(claim["id"]), [uuid.uuid4()]
    assert (await service.list_claims(w.db, w.tenant.id, branch_ids=elsewhere))[1] == 0
    assert (await service.summary(w.db, w.tenant.id, elsewhere))["open_claims"] == 0
    pay = RemittanceIn(provider_id=w.provider["id"], amount=1, lines=[{"claim_id": cid, "amount": 1}])
    for attempt in (service.get_claim(w.db, w.tenant.id, cid, elsewhere), service.decide_claim(w.db, w.tenant.id, w.owner, cid, 0, "No", None, None, elsewhere),
                    service.submit_claims(w.db, w.tenant.id, w.owner, [cid], None, elsewhere), service.save_notes(w.db, w.tenant.id, w.owner, cid, "x", elsewhere),
                    service.record_remittance(w.db, w.tenant.id, w.owner, pay, elsewhere)):
        with pytest.raises(AppError):
            await attempt


def test_a_line_sold_from_two_batches_is_split_and_still_adds_up():
    assert split_batches(D(3), D("100.00"), [("A", D(1)), ("B", D(1))]) == [("A", D(1), D("33.33")), ("B", D(1), D("33.33")), ("", D(1), D("33.34"))]
    assert split_batches(D(2), D(80), [("A", D(5))]) == [("A", D(2), D(80))]


@pytest.mark.db
async def test_the_general_report_lists_each_medicine_with_its_batch_and_the_insurers_part(world, db):
    from openpyxl import load_workbook

    from app.modules.inventory.models.batch import InventoryBatch
    w = world
    w.tenant.industry, w.tenant.timezone, w.product.tracks_expiry = "Pharmacy", "Africa/Kigali", True
    w.patient.name = "=NDAYISABA Jean Marie"
    db.add_all([InventoryBatch(tenant_id=w.tenant.id, product_id=w.product.id, is_lot=True, batch_number=number, quantity=q, quantity_remaining=q, unit_cost=50,
                               status="released", expiry_date=TODAY + timedelta(days=days)) for number, q, days in (("SHD5", 4, 40), ("FRF5", 20, 300))])
    await db.flush()

    async def report(c, **params):
        res = await c.get(f"{INS}/claims/general-report", params=params)
        assert res.status_code == 200, res.text
        assert "General Report" in res.headers["content-disposition"]
        return [list(r) for r in load_workbook(io.BytesIO(res.content)).active.iter_rows(values_only=True)]

    async with w.client(w.owner) as c:
        sold = await w.sell(c, 10)
        await w.sell(c, 1, insured=False)
        claim = await w.claim(c, sold["id"])
        head, *rows = await report(c, provider_id=w.provider["id"], date_from=str(TODAY - timedelta(days=1)), date_to=str(TODAY + timedelta(days=1)))
        assert head == list(HEADERS)
        assert [(r[4], r[5]) for r in rows] == [("SHD5", 4), ("FRF5", 6)]
        assert sum(r[8] for r in rows) == claim["claimed_amount"] and all(abs(r[5] * r[6] - r[8]) < 0.01 for r in rows)
        first = rows[0]
        assert first[2] == w.product.sku
        assert (first[0], first[1].date().isoformat(), first[3], first[11], first[13], first[14], first[15], first[17], first[18]) == (
            sold["order_number"], claim["claim_date"], w.product.name, "C-1", "=NDAYISABA", "Jean Marie", 20, w.provider["code"], claim["copay_amount"])
        assert await report(c, status="Paid") == [head] and await report(c, q="nobody") == [head]


@pytest.mark.db
async def test_rwandas_common_insurers_are_added_in_one_go(world):
    w = world
    async with w.client(w.owner) as c:
        await c.post(f"{INS}/providers", json={"name": "RSSB", "coverage_percent": 85})  # already added by hand, without a code
        listed = (await c.get(f"{INS}/providers/common")).json()["data"]
        assert {x["code"] for x in listed} >= {"RSSB", "CBHI", "MMI", "RADIANT", "SANLAM", "BRITAM"}
        assert [x["added"] for x in listed if x["code"] == "RSSB"] == [True]
        res = await c.post(f"{INS}/providers/common", json={"codes": ["RSSB", "CBHI", "MMI"]})
        assert res.status_code == 201 and res.json()["data"] == {"added": ["Mutuelle de Santé (CBHI)", "MMI (Military Medical Insurance)"], "skipped": 1}
        again = await c.post(f"{INS}/providers/common", json={"codes": ["CBHI"]})
        assert again.status_code == 200 and again.json()["data"]["added"] == []
        assert (await c.post(f"{INS}/providers/common", json={"codes": ["NOPE"]})).status_code == 422
        mine = {p["code"]: p["coverage_percent"] for p in (await c.get(f"{INS}/providers")).json()["data"]}
        assert mine["CBHI"] == 90 and mine["MMI"] == 85 and mine[None] == 85 and "RSSB" not in mine


@pytest.mark.db
async def test_a_new_card_goes_on_top_and_the_old_one_keeps_its_sales(world):
    w, url = world, f"{INS}/cards/{world.coverage['id']}"
    new = {"customer_id": str(w.patient.id), "provider_id": w.provider["id"], "plan_id": w.plan["id"], "member_number": "C-1", "coverage_percent": 50}
    async with w.client(w.owner) as c:
        order = await w.sell(c)
        for change in ({"member_number": "C-2"}, {"coverage_percent": 90}, {"expires_on": TODAY.isoformat()}):
            res = await c.patch(url, json=change)
            assert res.status_code == 409 and res.json()["code"] == "CARD_USED", res.text
        card = await w_make(c, "cards", new)  # a renewed card often keeps its number
        top, old = (await c.get(f"{INS}/cards", params={"customer_id": str(w.patient.id)})).json()["data"]
        assert top["id"] == card["id"] and top["is_primary"] and top["unusable_reason"] is None
        assert old["id"] == w.coverage["id"] and old["replaced_at"] and not old["is_primary"] and old["effective_coverage_percent"] == 80
        assert (await c.patch(url, json={"is_active": True})).json()["code"] == "CARD_REPLACED"
        claim = await w.claim(c, order["id"])
        assert claim["member_number"] == "C-1" and D(claim["claimed_amount"]) == 800
        res = await c.post(f"{API}/sales/orders", json=w.body())
        assert res.status_code == 422 and "replaced" in res.json()["message"], res.text
        w.coverage = card
        assert D((await w.claim(c, (await w.sell(c))["id"]))["claimed_amount"]) == 500
        fund = await w_make(c, "providers", {"name": "Second Fund", "coverage_percent": 70})
        await w_make(c, "cards", {"customer_id": str(w.patient.id), "provider_id": fund["id"], "member_number": "S-1"})
        cards = (await c.get(f"{INS}/cards", params={"customer_id": str(w.patient.id)})).json()["data"]
        assert sorted(x["member_number"] for x in cards if not x["unusable_reason"]) == ["C-1", "S-1"]  # another insurer's card stays in use


@pytest.mark.db
async def test_a_refused_new_card_leaves_the_current_one_in_use(world):
    w = world
    async with w.client(w.owner) as c:
        mine = {"customer_id": str(w.patient.id), "provider_id": w.provider["id"], "plan_id": w.plan["id"]}
        await w_make(c, "cards", {**mine, "customer_id": str(w.other.id), "member_number": "C-9"})
        for body, field, status in (({"member_number": "C-9"}, "member_number", 409), ({"member_number": "C-1", "valid_from": (TODAY + timedelta(days=9)).isoformat()}, "valid_from", 422)):
            async with w.db.begin_nested() as nested:  # on the server the request's session closes without saving
                res = await c.post(f"{INS}/cards", json={**mine, **body})
                await nested.rollback()
            assert res.status_code == status and field in res.json()["field_errors"], res.text
            w.db.expire_all()
            for row in (w.tenant, w.owner, w.patient, w.other):
                await w.db.refresh(row)
        card = (await c.get(f"{INS}/cards", params={"customer_id": mine["customer_id"]})).json()["data"][0]
        assert card["replaced_at"] is None and card["unusable_reason"] is None
