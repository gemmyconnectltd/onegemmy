"""Pharmacy insurance: optional for the customer, split at the sale, claimed from the insurer, and always balanced in the books."""
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import case, func, select

from app.core import access
from app.main import app
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.models.transaction_line import TransactionLine
from app.modules.inventory.models.category import Category
from app.modules.inventory.models.product import Product
from app.modules.pharmacy.models import InsuranceClaim
from app.modules.pharmacy.service.calculator import SaleLine, split_sale
from app.modules.sales.models.customer import Customer
from app.modules.tenants.models import Role
from app.modules.tenants.service.role import ensure_permissions_seeded
from tests.test_sales_team import API, team

INS = f"{API}/pharmacy/insurance"
TODAY = datetime.now(UTC).date()
D = Decimal


# ── The calculator ───────────────────────────────────────────────────────────

def rule(percent, product=None, category=None, cap=None, start=None, end=None, active=True):
    return SimpleNamespace(insurer_percent=D(percent), product_id=product, category_id=category, maximum_insurer_amount=None if cap is None else D(cap),
                           valid_from=start, valid_until=end, is_active=active)


def plan(percent, cap=None):
    return SimpleNamespace(default_insurer_percent=D(percent), maximum_insurer_amount=None if cap is None else D(cap))


def line(gross, product=None, category=None):
    return SaleLine(product_id=product, category_id=category, name="x", quantity=D(1), gross=D(gross))


def test_the_most_specific_rule_in_force_decides_each_line():
    p, c = uuid.uuid4(), uuid.uuid4()
    rules = [rule(10), rule(50, category=c), rule(90, product=p)]
    out = split_sale(plan(80), rules, [line(1000, p, c), line(1000, uuid.uuid4(), c), line(1000, uuid.uuid4())], TODAY, 0)
    assert [(x.insurer, x.basis) for x in out.lines] == [(D(900), "product"), (D(500), "category"), (D(100), "all_products")]
    assert split_sale(plan(80), [], [line(1000)], TODAY, 0).insurer == 800
    past = [rule(90, product=p, end=TODAY - timedelta(days=1)), rule(90, product=p, start=TODAY + timedelta(days=1)), rule(90, product=p, active=False)]
    assert split_sale(plan(80), past, [line(1000, p)], TODAY, 0).lines[0].basis == "plan"


def test_caps_limit_the_line_and_the_sale_and_the_parts_always_add_up():
    p = uuid.uuid4()
    out = split_sale(plan(80), [rule(90, product=p, cap=300)], [line(1000, p)], TODAY, 0)
    assert (out.insurer, out.patient, out.lines[0].capped) == (D(300), D(700), True)
    out = split_sale(plan(100, cap=1000), [], [line(999), line(999), line(999)], TODAY, 0)
    assert out.plan_capped and out.insurer == 1000 and out.patient == 1997 and all(x.insurer >= 0 for x in out.lines)
    assert split_sale(plan("33.3333"), [], [line(100)], TODAY, 0).insurer == 33
    assert split_sale(plan(0), [], [line(100)], TODAY, 0).eligible == 0


def test_only_approvers_answer_claims_and_record_the_insurers_money():
    claim = "/pharmacy/insurance/claims/1"
    held = ["pharmacy:update", "pharmacy:create"]
    assert access.decide("pharmacy", "POST", f"{claim}/submit", held)[0]
    for action in ("decision", "payment", "payment/reverse"):
        assert not access.decide("pharmacy", "POST", f"{claim}/{action}", held)[0]
        assert access.decide("pharmacy", "POST", f"{claim}/{action}", ["pharmacy:approve"])[0]
    assert access.decide("pharmacy", "POST", "/pharmacy/insurance/preview", [])[0]  # a calculator changes nothing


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
        values = {"customer_id": str(self.patient.id), "insurance_coverage_id": self.coverage["id"]} if insured else {}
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

    async def act(self, c, claim, action, body=None, status=200):
        res = await c.post(f"{INS}/claims/{claim['id']}/{action}", json=body or {})
        assert res.status_code == status, res.text
        return res.json().get("data") if status == 200 else res.json()


@pytest.fixture
async def world(db, monkeypatch):
    parts = await team(db, monkeypatch)
    w = World(db, parts)
    w.tenant.module_activation = {"pharmacy": True}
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
        w.provider = await make("providers", {"name": "Health Fund", "code": "hf", "email": "claims@hf.example"})
        w.plan = await make("plans", {"provider_id": w.provider["id"], "name": "Standard", "code": "std", "default_insurer_percent": 80})
        w.coverage = await make("patient-coverages", {"customer_id": str(w.patient.id), "plan_id": w.plan["id"], "member_number": "C-1", "insurance_type": "public"})
    yield w
    app.dependency_overrides.clear()


@pytest.mark.db
async def test_pharmacy_is_off_until_the_business_switches_it_on(db, monkeypatch):
    from app.modules.tenants.service.feature import module_status, set_module_activation
    tenant, _ann, _ben, owner, client, _sale = await team(db, monkeypatch)
    try:
        assert await module_status(db, tenant.id, "pharmacy") == "available"
        async with client(owner) as c:
            assert (await c.post(f"{INS}/providers", json={"name": "Fund", "code": "F"})).status_code == 403
            assert (await c.post(f"{API}/sales/customers", json={"name": "Shopper", "tin": "123456789"})).status_code in (200, 201)
        await set_module_activation(db, tenant.id, "pharmacy", True)
        assert await module_status(db, tenant.id, "pharmacy") == "enabled"
        await set_module_activation(db, tenant.id, "pharmacy", False)
        assert await module_status(db, tenant.id, "pharmacy") == "available"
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
    body = {"name": "New Member", "tin": "444555666", "insurance": {"plan_id": w.plan["id"], "member_number": "C-9", "insurance_type": "private"}}
    async with w.client(w.owner) as c:
        made = await c.post(f"{API}/sales/customers", json=body)
        assert made.status_code in (200, 201), made.text
        cards = (await c.get(f"{INS}/patient-coverages", params={"customer_id": made.json()["data"]["id"]})).json()["data"]["items"]
        assert [(x["member_number"], x["insurance_type"], x["unusable_reason"]) for x in cards] == [("C-9", "private", None)]
        found = (await c.get(f"{API}/sales/customers", params={"search": "C-9"})).json()["data"]["items"]
        assert [x["name"] for x in found] == ["New Member"]
        again = await c.post(f"{API}/sales/customers", json={**body, "name": "Copy", "tin": "777888999"})
        assert again.status_code == 409 and "insurance.member_number" in again.json()["field_errors"]


@pytest.mark.db
async def test_an_insured_sale_splits_the_money_and_opens_a_claim(world):
    w = world
    async with w.client(w.owner) as c:
        preview = await c.post(f"{INS}/preview", json={"coverage_id": w.coverage["id"], "customer_id": str(w.patient.id),
                                                        "items": [{"product_id": str(w.product.id), "product_name": "Widget", "line_total": 1000}]})
        assert preview.status_code == 200, preview.text
        assert D(preview.json()["data"]["insurer_amount"]) == 800
        body = w.body(10, expected_insurance_amount=800)
        order = (await c.post(f"{API}/sales/orders", json=body)).json()["data"]
        assert (order["total"], order["insurance_amount"], order["customer_total"], order["outstanding_balance"]) == (1000, 800, 200, 0)
        replay = (await c.post(f"{API}/sales/orders", json=body)).json()["data"]
        assert replay["id"] == order["id"]  # a retry never makes a second claim
        claim = await w.claim(c, order["id"])
        assert claim["status"] == "draft" and D(claim["insurer_amount"]) == 800 and D(claim["patient_amount"]) == 200 and len(claim["items"]) == 1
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
        assert (await c.patch(f"{INS}/plans/{w.plan['id']}", json={"default_insurer_percent": 100})).status_code == 200
        free = await w.sell(c, 10)
        assert free["insurance_amount"] == 1000 and free["customer_total"] == 0 and free["payment_status"] == "Paid"
        assert (await c.patch(f"{INS}/plans/{w.plan['id']}", json={"default_insurer_percent": 0})).status_code == 200
        nothing = await w.sell(c, 10)
        assert nothing["insurance_amount"] == 0 and nothing["amount_paid"] == 1000 and await w.claim(c, nothing["id"]) is None
    await w.ledger()


@pytest.mark.db
async def test_only_the_customers_own_valid_membership_can_be_used(world):
    w = world
    async with w.client(w.owner) as c:
        async def refused(**extra):
            res = await c.post(f"{API}/sales/orders", json=w.body(1, **extra))
            assert res.status_code == 422 and "insurance_coverage_id" in res.json()["field_errors"], res.text
        await refused(customer_id=str(w.other.id))
        await refused(customer_id=None)
        await refused(insurance_coverage_id=str(uuid.uuid4()))
        await c.patch(f"{INS}/patient-coverages/{w.coverage['id']}", json={"valid_until": (TODAY - timedelta(days=1)).isoformat()})
        await refused()
        await c.patch(f"{INS}/patient-coverages/{w.coverage['id']}", json={"valid_until": None})
        await c.patch(f"{INS}/providers/{w.provider['id']}", json={"is_active": False})
        await refused()
        assert (await c.post(f"{API}/sales/orders", json=w.body(1, insured=False, payment_method="insurance"))).status_code == 422
    w.ann.disabled_modules = ["pharmacy"]
    await w.db.flush()
    async with w.client(w.ann) as c:
        assert (await c.post(f"{API}/sales/orders", json=w.body(1))).status_code == 403
        assert (await c.post(f"{API}/sales/orders", json=w.body(1, insured=False))).status_code == 201


@pytest.mark.db
async def test_a_claim_goes_from_draft_to_paid_and_back(world):
    w = world
    async with w.client(w.owner) as c:
        claim = await w.claim(c, (await w.sell(c))["id"])
        await w.act(c, claim, "decision", {"decision": "approved"}, 409)  # not sent yet
        assert (await w.act(c, claim, "submit"))["actions"] == ["approve", "partially_approve", "reject", "cancel"]
        await w.act(c, claim, "submit", status=409)
        assert (await w.act(c, claim, "decision", {"decision": "approved"}))["status"] == "approved"
        pay = {"amount": 800, "paid_on": TODAY.isoformat(), "method": "bank", "reference": "TRX-1"}
        for wrong, field in (({"amount": 700}, "amount"), ({"reference": ""}, "reference"), ({"paid_on": (TODAY + timedelta(days=3)).isoformat()}, "paid_on")):
            assert field in (await w.act(c, claim, "payment", {**pay, **wrong}, 422))["field_errors"]
        paid = await w.act(c, claim, "payment", pay)
        assert paid["status"] == "paid" and D(paid["paid_amount"]) == 800
        await w.act(c, claim, "payment", pay, 409)
        book = await w.ledger()
        assert (book("1010"), book("1110")) == (800, 0)
        overview = (await c.get(f"{INS}/overview")).json()["data"]
        assert D(overview["paid_amount"]) == 800 and overview["owed_by_provider"] == [] and overview["patient_coverage_count"] == 1
        back = await w.act(c, claim, "payment/reverse", {"reason": "Wrong claim"})
        assert back["status"] == "approved" and back["paid_amount"] is None
        book = await w.ledger()
        assert (book("1010"), book("1110")) == (0, 800)
        assert (await w.act(c, claim, "payment", pay))["status"] == "paid"  # can be paid again
        book = await w.ledger()
        assert (book("1010"), book("1110")) == (800, 0)


@pytest.mark.db
async def test_what_the_insurer_refuses_becomes_the_customers_debt(world):
    w = world
    async with w.client(w.owner) as c:
        order = await w.sell(c)
        claim = await w.claim(c, order["id"])
        await w.act(c, claim, "submit")
        assert "reason" in (await w.act(c, claim, "decision", {"decision": "rejected"}, 422))["field_errors"]
        assert "approved_amount" in (await w.act(c, claim, "decision", {"decision": "partially_approved", "approved_amount": 800, "reason": "Too high"}, 422))["field_errors"]
        partial = await w.act(c, claim, "decision", {"decision": "partially_approved", "approved_amount": 500, "reason": "Price above tariff"})
        assert D(partial["share"]) == 500
        now = (await c.get(f"{API}/sales/orders/{order['id']}")).json()["data"]
        assert now["outstanding_balance"] == 300 and now["due_date"] and now["insurance_amount"] == 500
        book = await w.ledger()
        assert (book("1100"), book("1110")) == (300, 500)
        assert (await c.post(f"{API}/sales/orders/{order['id']}/payments", json={"amount": 300, "payment_method": "insurance"})).status_code == 422
        assert (await c.post(f"{API}/sales/orders/{order['id']}/payments", json={"amount": 300, "payment_method": "cash"})).status_code in (200, 201)
        rejected = await w.act(c, claim, "decision", {"decision": "rejected", "reason": "Card was suspended"})
        assert rejected["actions"] == [] and D(rejected["share"]) == 0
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
    from app.core.exceptions import ConflictError
    from app.modules.sales.service.order import void_order
    w = world
    async with w.client(w.owner) as c:
        first = await w.sell(c)
        await void_order(w.db, w.tenant.id, uuid.UUID(first["id"]), w.owner.id, "Owner", "Entered twice")
        assert (await w.claim(c, first["id"]))["status"] == "cancelled"
        book = await w.ledger()
        assert (book("1000"), book("1100"), book("1110"), book("4000")) == (0, 0, 0, 0)
        second = await w.sell(c)
        claim = await w.claim(c, second["id"])
        await w.act(c, claim, "submit")
        await w.act(c, claim, "decision", {"decision": "approved"})
        await w.act(c, claim, "payment", {"amount": 800, "paid_on": TODAY.isoformat(), "method": "bank", "reference": "T"})
        with pytest.raises(ConflictError, match="has paid claim"):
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
        assert D(claim["share"]) == 480 and D(claim["patient_amount"]) == 120 and D(claim["returned_amount"]) == 320 and D(claim["items"][0]["quantity"]) == 6
        book = await w.ledger()
        assert (book("1000"), book("1100"), book("1110")) == (120, 0, 480)
        # the rest is refused by the insurer: only what is left is owed by the customer
        await w.act(c, claim, "submit")
        await w.act(c, claim, "decision", {"decision": "rejected", "reason": "Not covered"})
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
        assert D((await w.claim(c, order["id"]))["share"]) == 800  # nothing moves before approval
        assert (await c.patch(f"{API}/sales/returns/{res.json()['data']['id']}", json={"status": "Approved"})).status_code == 200
        assert (await w.claim(c, order["id"]))["status"] == "cancelled"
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
        await w.act(c, await w.claim(c, order["id"]), "submit")
        with pytest.raises(ValidationError):
            await correct_order(w.db, w.tenant.id, oid, fix(20, customer_id=w.other.id), w.owner.id, "Owner")
        done = await correct_order(w.db, w.tenant.id, oid, fix(20), w.owner.id, "Owner")
        assert (done.total, done.insurance_amount, done.outstanding_balance) == (2000, 1600, 200)
        claim = await w.claim(c, order["id"])
        assert claim["status"] == "draft" and D(claim["insurer_amount"]) == 1600 and claim["submitted_at"] is None
        book = await w.ledger()
        assert (book("1000"), book("1100"), book("1110")) == (200, 200, 1600)
        await w.act(c, claim, "submit")
        await w.act(c, claim, "decision", {"decision": "approved"})
        with pytest.raises(ConflictError, match="already answered"):
            await correct_order(w.db, w.tenant.id, oid, fix(5), w.owner.id, "Owner")


@pytest.mark.db
async def test_a_held_sale_opens_its_claim_only_when_it_is_approved(world):
    w = world
    w.tenant.approval_rules = {"sale_approval": True}
    await w.db.flush()
    async with w.client(w.ann) as c:
        held = await w.sell(c)
        assert held["status"] == "Awaiting Approval" and held["insurance_coverage_id"] == w.coverage["id"]
    async with w.client(w.owner) as c:
        assert await w.claim(c, held["id"]) is None
        done = (await c.post(f"{API}/sales/orders/{held['id']}/approve", json={"note": "ok"})).json()["data"]
        assert done["status"] == "Completed" and done["insurance_amount"] == 800 and done["outstanding_balance"] == 0
        assert (await w.claim(c, held["id"]))["status"] == "draft"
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
        rule_ = {"plan_id": w.plan["id"], "category_id": str(category.id), "insurer_percent": 50}
        assert (await post("rules", {**rule_, "valid_until": "2026-01-31"}))[0] == 201
        assert (await post("rules", {**rule_, "valid_from": "2026-01-15"}))[0] == 409
        assert (await post("rules", {**rule_, "valid_from": "2026-02-01"}))[0] == 201
        assert (await post("rules", {"plan_id": w.plan["id"], "insurer_percent": 50}))[0] == 201  # another scope
        assert (await post("rules", {"plan_id": w.plan["id"], "insurer_percent": 60}))[0] == 409
        assert (await c.patch(f"{INS}/plans/{w.plan['id']}", json={"name": None})).status_code == 422
        old = await w_make(c, "plans", {"provider_id": w.provider["id"], "name": "Old", "code": "old", "default_insurer_percent": 10, "valid_until": "2020-01-01"})
        status, fields = await post("patient-coverages", {"customer_id": str(w.other.id), "plan_id": old["id"], "member_number": "X"})
        assert status == 422 and "plan_id" in fields
        await w.sell(c, 1)
        used = await c.patch(f"{INS}/patient-coverages/{w.coverage['id']}", json={"member_number": "C-2"})
        assert used.status_code == 409  # its claim was made with C-1
        second = await w_make(c, "patient-coverages", {"customer_id": str(w.patient.id), "plan_id": w.plan["id"], "member_number": "C-3"})
        cards = (await c.get(f"{INS}/patient-coverages", params={"customer_id": str(w.patient.id)})).json()["data"]["items"]
        assert [x["id"] for x in cards if x["is_primary"]] == [second["id"]]  # one main membership
        await c.patch(f"{INS}/providers/{w.provider['id']}", json={"is_active": False})
        assert (await post("plans", {"provider_id": w.provider["id"], "name": "New", "code": "new", "default_insurer_percent": 10}))[0] == 422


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
    tenant.module_activation = {"pharmacy": True}
    await db.flush()
    async with client(owner) as c:
        for path in ("providers", "plans", "patient-coverages", "rules", "claims"):
            assert (await c.get(f"{INS}/{path}")).json()["data"]["total"] == 0
        assert (await c.get(f"{INS}/claims/{claim['id']}")).status_code == 404
        assert (await c.post(f"{INS}/claims/{claim['id']}/submit", json={})).status_code == 404
        assert (await c.patch(f"{INS}/patient-coverages/{w.coverage['id']}", json={"is_active": False})).status_code == 404
        assert (await c.post(f"{API}/sales/orders", json=sale(1, insurance_coverage_id=w.coverage["id"]))).status_code == 422


@pytest.mark.db
async def test_staff_submit_claims_but_only_approvers_answer_them(world):
    w = world
    async with w.client(w.ann) as c:
        claim = await w.claim(c, (await w.sell(c))["id"])
        await w.act(c, claim, "submit")
        await w.act(c, claim, "decision", {"decision": "approved"}, 403)
        added = await c.post(f"{INS}/patient-coverages", json={"customer_id": str(w.other.id), "plan_id": w.plan["id"], "member_number": "C-7"})
        assert added.status_code == 201  # serving a customer includes recording their card
        assert (await c.post(f"{INS}/providers", json={"name": "Mine", "code": "M"})).status_code == 403
    catalog = {p.name: p for p in await ensure_permissions_seeded(w.db)}
    role = Role(tenant_id=w.tenant.id, name="Claims officer", permissions=[catalog["pharmacy:approve"]])
    w.db.add(role)
    await w.db.flush()
    w.ben.role_id = role.id
    await w.db.flush()
    w.db.expire(w.ben)
    await w.db.refresh(w.ben)
    async with w.client(w.ben) as c:
        assert (await w.act(c, claim, "decision", {"decision": "approved"}))["status"] == "approved"


@pytest.mark.db
async def test_claims_are_filtered_by_insurer_and_sale_date(world):
    w = world
    async with w.client(w.owner) as c:
        await w.sell(c)

        async def total(**params):
            return (await c.get(f"{INS}/claims", params=params)).json()["data"]["total"]
        assert await total(provider_id=w.provider["id"], date_from=TODAY.isoformat(), date_to=(TODAY + timedelta(days=1)).isoformat()) == 1
        assert await total(provider_id=str(uuid.uuid4())) == 0 and await total(date_to=date(2020, 1, 1).isoformat()) == 0
        assert await total(search="C-1", status="draft") == 1 and await total(status="paid") == 0 and await total(status="to_collect") == 0
    assert (await w.db.execute(select(func.count()).select_from(InsuranceClaim).where(InsuranceClaim.tenant_id == w.tenant.id))).scalar_one() == 1
