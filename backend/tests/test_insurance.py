"""Insurance: the insurer's share at the till, claims, the insurer's decision and its payments, on a real database."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import func, select

from app.core.exceptions import ValidationError
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.transaction import Transaction
from app.modules.accounting.models.transaction_line import TransactionLine
from app.modules.accounting.service.account import seed_default_accounts
from app.modules.insurance import service as ins
from app.modules.insurance.models import InsuranceClaim
from app.modules.insurance.schemas import CardIn, ProviderIn, RemittanceIn, RemittanceLineIn
from app.modules.inventory.models.product import Product
from app.modules.sales.models.customer import Customer
from app.modules.sales.models.order import Order
from app.modules.sales.schemas import OrderCreate, OrderItemCreate
from app.modules.sales.service import order as order_service
from app.modules.tenants.models import Tenant, User

pytestmark = pytest.mark.db


async def setup(db, coverage=80):
    t = Tenant(name=f"T-{uuid.uuid4().hex[:6]}", slug=f"t-{uuid.uuid4().hex[:10]}", currency="RWF", features={"insurance": True},
               debt_limit_per_client=10**11)
    db.add(t)
    await db.flush()
    u = User(email=f"{uuid.uuid4().hex[:8]}@test.local", hashed_password="x", full_name="Pharmacist", tenant_id=t.id, role="owner")
    db.add(u)
    await db.flush()
    await seed_default_accounts(db, t.id)
    p = Product(tenant_id=t.id, name="Amoxicillin", sku=f"A-{uuid.uuid4().hex[:6]}", price=10000, cost=1, stock=100)
    c = Customer(tenant_id=t.id, name="Patient")
    db.add_all([p, c])
    await db.flush()
    provider = await ins.save_provider(db, t.id, u, ProviderIn(name="RSSB", coverage_percent=coverage, payment_terms_days=30))
    card = await ins.save_card(db, t.id, u, CardIn(customer_id=c.id, provider_id=uuid.UUID(provider["id"]), member_number="M-1"))
    return t, u, p, c, provider, card


async def sell(db, t, u, p, c, card, amount=10000, **kw):
    data = OrderCreate(status="Completed", customer_id=c.id, payment_method="cash", insurance_card_id=uuid.UUID(card["id"]) if card else None,
                       items=[OrderItemCreate(product_id=p.id, product_name=p.name, unit_price=amount, quantity=1)], **kw)
    return await order_service.create_order(db, t.id, u.id, data)


async def balance(db, t, code):
    rows = (await db.execute(
        select(TransactionLine.type, func.sum(TransactionLine.amount))
        .join(Account, Account.id == TransactionLine.account_id).join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .where(Transaction.tenant_id == t.id, Account.code == code, Transaction.status == "Posted").group_by(TransactionLine.type))).all()
    d = {typ: D(v) for typ, v in rows}
    return d.get("debit", D(0)) - d.get("credit", D(0))


async def claim_of(db, order_id):
    return (await db.execute(select(InsuranceClaim).where(InsuranceClaim.order_id == order_id))).scalar_one()


async def test_patient_pays_only_the_copay_and_a_claim_is_opened(db):
    t, u, p, c, _, card = await setup(db)
    o = await sell(db, t, u, p, c, card)
    assert o.outstanding_balance == 0  # 2,000 cash + 8,000 insurance
    claim = await claim_of(db, o.id)
    assert (claim.status, D(claim.claimed_amount), D(claim.copay_amount)) == ("Pending", D(8000), D(2000))
    assert claim.due_date == claim.claim_date + timedelta(days=30)
    assert await balance(db, t, "1110") == D(8000)
    assert await balance(db, t, "1100") == D(0)


async def test_cash_tendered_is_capped_at_the_copay(db):
    t, u, p, c, _, card = await setup(db)
    o = await sell(db, t, u, p, c, card, amount_tendered=10000)
    assert [(pay.payment_method, pay.amount) for pay in sorted(o.payments, key=lambda x: x.payment_method)] == [("cash", 2000), ("insurance", 8000)]


async def test_card_of_another_patient_is_refused(db):
    t, u, p, _, _, card = await setup(db)
    other = Customer(tenant_id=t.id, name="Someone else")
    db.add(other)
    await db.flush()
    with pytest.raises(ValidationError):
        await sell(db, t, u, p, other, card)


async def test_partial_rejection_moves_the_rest_to_the_patient(db):
    t, u, p, c, _, card = await setup(db)
    o = await sell(db, t, u, p, c, card)
    claim = await claim_of(db, o.id)
    await ins.submit_claims(db, t.id, u, [claim.id], "BATCH-1")
    with pytest.raises(ValidationError):  # a rejection needs a reason
        await ins.decide_claim(db, t.id, u, claim.id, 6000, None, None)
    await ins.decide_claim(db, t.id, u, claim.id, 6000, "Not on the formulary", None)
    await db.refresh(claim)
    assert (claim.status, D(claim.approved_amount), D(claim.rejected_amount)) == ("Approved", D(6000), D(2000))
    order = await db.get(Order, o.id)
    await db.refresh(order)
    assert D(order.total) - D(order.amount_paid) == D(2000)  # the patient owes the rejected part
    assert await balance(db, t, "1110") == D(6000)
    assert await balance(db, t, "1100") == D(2000)


async def test_insurer_payment_clears_insurance_receivable(db):
    t, u, p, c, provider, card = await setup(db)
    o = await sell(db, t, u, p, c, card)
    claim = await claim_of(db, o.id)
    bank_before = await balance(db, t, "1010")
    await ins.record_remittance(db, t.id, u, RemittanceIn(provider_id=uuid.UUID(provider["id"]), amount=5000, payment_method="bank",
                                                           lines=[RemittanceLineIn(claim_id=claim.id, amount=5000)]))
    await db.refresh(claim)
    assert (claim.status, D(claim.paid_amount)) == ("PartlyPaid", D(5000))
    assert await balance(db, t, "1110") == D(3000)
    assert await balance(db, t, "1010") - bank_before == D(5000)
    with pytest.raises(ValidationError):  # more than is left on the claim
        await ins.record_remittance(db, t.id, u, RemittanceIn(provider_id=uuid.UUID(provider["id"]), amount=4000,
                                                               lines=[RemittanceLineIn(claim_id=claim.id, amount=4000)]))
    await ins.record_remittance(db, t.id, u, RemittanceIn(provider_id=uuid.UUID(provider["id"]), amount=3000,
                                                           lines=[RemittanceLineIn(claim_id=claim.id, amount=3000)]))
    await db.refresh(claim)
    assert claim.status == "Paid"
    assert await balance(db, t, "1110") == D(0)
    summary = await ins.summary(db, t.id)
    assert summary["open_claims"] == 0 and summary["received_this_month"] == 8000


async def test_voiding_the_sale_cancels_an_unpaid_claim(db):
    t, u, p, c, _, card = await setup(db)
    o = await sell(db, t, u, p, c, card)
    await order_service.void_order(db, t.id, o.id, u.id, "Pharmacist", "Wrong patient")
    claim = await claim_of(db, o.id)
    assert claim.status == "Cancelled"
    assert await balance(db, t, "1110") == D(0)


async def test_void_refused_once_the_insurer_paid(db):
    t, u, p, c, provider, card = await setup(db)
    o = await sell(db, t, u, p, c, card)
    claim = await claim_of(db, o.id)
    await ins.record_remittance(db, t.id, u, RemittanceIn(provider_id=uuid.UUID(provider["id"]), amount=1000,
                                                           lines=[RemittanceLineIn(claim_id=claim.id, amount=1000)]))
    with pytest.raises(ValidationError):
        await order_service.void_order(db, t.id, o.id, u.id, "Pharmacist", "Wrong patient")


async def test_expired_card_is_refused(db):
    t, u, p, c, _, card = await setup(db)
    from app.modules.insurance.models import InsuranceCard
    row = await db.get(InsuranceCard, uuid.UUID(card["id"]))
    row.expires_on = datetime.now(UTC).date() - timedelta(days=1)
    await db.flush()
    with pytest.raises(ValidationError):
        await sell(db, t, u, p, c, card)
