"""Insurance: insurers, patients' cards, claims made at the till, insurers' decisions and their payments.

Accounting (all through the existing sales and ledger code):
- At checkout the insurer's share is a sale payment of method "insurance": Debit 1110 Insurance Receivable, Credit 1100 Accounts
  Receivable. The patient owes only the co-pay.
- An insurer that rejects all or part of a claim: the insurance payment is reversed and, for the part approved, recorded again, so the
  rejected part is owed by the patient again on the sale (Debit 1100, Credit 1110, net).
- An insurer's payment (remittance) over one or more claims: Debit the account the money landed in, Credit 1110.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.insurance.models import (
    OPEN_STATUSES,
    InsuranceCard,
    InsuranceClaim,
    InsuranceProvider,
    InsuranceRemittance,
    InsuranceRemittanceLine,
)
from app.modules.sales.models.customer import Customer
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_payment import OrderPayment

INSURANCE_METHOD = "insurance"
REMITTANCE_ACCOUNTS = {"cash": ("1000", "Cash"), "bank": ("1010", "Bank"), "mobile": ("1020", "Mobile Money")}
CENT = Decimal("0.01")


def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _today() -> date:
    return datetime.now(UTC).date()


async def _audit(db, tenant_id, user_id, user_name, action, entity_type, entity_id, summary, changes=None) -> None:
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user_id, actor_name=user_name, action=action, entity_type=entity_type,
                       entity_id=str(entity_id), summary=summary, changes=changes or {})


async def _next_reference(db: AsyncSession, tenant_id: uuid.UUID, model, prefix: str) -> str:
    count = (await db.execute(select(func.count()).select_from(model).where(model.tenant_id == tenant_id))).scalar_one()
    while True:
        count += 1
        reference = f"{prefix}-{count:05d}"
        taken = (await db.execute(select(model.id).where(model.tenant_id == tenant_id, model.reference == reference))).first()
        if not taken:
            return reference


# ── Insurers ────────────────────────────────────────────────────────────────

def provider_read(p: InsuranceProvider, stats: dict | None = None) -> dict:
    stats = stats or {}
    return {
        "id": str(p.id), "name": p.name, "code": p.code, "coverage_percent": float(p.coverage_percent), "payment_terms_days": p.payment_terms_days,
        "phone": p.phone, "email": p.email, "notes": p.notes, "is_active": p.is_active,
        "open_claims": stats.get("open_claims", 0), "outstanding": stats.get("outstanding", 0.0), "overdue": stats.get("overdue", 0.0),
        "cards": stats.get("cards", 0),
    }


async def _provider_stats(db: AsyncSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, dict]:
    owed = func.coalesce(InsuranceClaim.approved_amount, InsuranceClaim.claimed_amount) - InsuranceClaim.paid_amount
    rows = (await db.execute(
        select(InsuranceClaim.provider_id, func.count(), func.coalesce(func.sum(owed), 0),
               func.coalesce(func.sum(owed).filter(InsuranceClaim.due_date < _today()), 0))
        .where(InsuranceClaim.tenant_id == tenant_id, InsuranceClaim.status.in_(OPEN_STATUSES))
        .group_by(InsuranceClaim.provider_id)
    )).all()
    stats = {pid: {"open_claims": n, "outstanding": float(out), "overdue": float(over)} for pid, n, out, over in rows}
    for pid, n in (await db.execute(
        select(InsuranceCard.provider_id, func.count()).where(InsuranceCard.tenant_id == tenant_id, InsuranceCard.is_active.is_(True))
        .group_by(InsuranceCard.provider_id))).all():
        stats.setdefault(pid, {})["cards"] = n
    return stats


async def list_providers(db: AsyncSession, tenant_id: uuid.UUID, active_only: bool = False) -> list[dict]:
    query = select(InsuranceProvider).where(InsuranceProvider.tenant_id == tenant_id).order_by(InsuranceProvider.name)
    if active_only:
        query = query.where(InsuranceProvider.is_active.is_(True))
    stats = await _provider_stats(db, tenant_id)
    return [provider_read(p, stats.get(p.id)) for p in (await db.execute(query)).scalars().all()]


async def _provider(db: AsyncSession, tenant_id: uuid.UUID, provider_id: uuid.UUID) -> InsuranceProvider:
    p = await db.get(InsuranceProvider, provider_id)
    if p is None or p.tenant_id != tenant_id:
        raise NotFoundError("Insurer not found")
    return p


async def save_provider(db: AsyncSession, tenant_id: uuid.UUID, user, data, provider_id: uuid.UUID | None = None) -> dict:
    values = data.model_dump(exclude_unset=provider_id is not None)
    if "name" in values:
        clash = (await db.execute(select(InsuranceProvider.id).where(
            InsuranceProvider.tenant_id == tenant_id, func.lower(InsuranceProvider.name) == values["name"].lower(),
            InsuranceProvider.id != provider_id if provider_id else True))).first()
        if clash:
            message = f"There is already an insurer called {values['name']}."
            raise ConflictError(message, field_errors={"name": [message]})
    if provider_id:
        p = await _provider(db, tenant_id, provider_id)
        before = {k: getattr(p, k) for k in values}
        for k, v in values.items():
            setattr(p, k, v)
        action, summary = "insurance.provider_update", f"Insurer {p.name} updated"
    else:
        p = InsuranceProvider(tenant_id=tenant_id, **values)
        db.add(p)
        before, action, summary = {}, "insurance.provider_create", f"Insurer {values['name']} added"
    await db.flush()
    await _audit(db, tenant_id, user.id, user.full_name, action, "insurance_provider", p.id, summary,
                 {"before": {k: str(v) for k, v in before.items()}, "after": {k: str(v) for k, v in values.items()}})
    await db.commit()
    return provider_read(p, (await _provider_stats(db, tenant_id)).get(p.id))


# ── Cards ───────────────────────────────────────────────────────────────────

def card_read(c: InsuranceCard, customer_name: str | None = None) -> dict:
    pct = c.coverage_percent if c.coverage_percent is not None else c.provider.coverage_percent
    return {
        "id": str(c.id), "customer_id": str(c.customer_id), "customer_name": customer_name, "provider_id": str(c.provider_id),
        "provider_name": c.provider.name, "member_number": c.member_number, "holder_name": c.holder_name,
        "relationship_to_holder": c.relationship_to_holder, "coverage_percent": float(c.coverage_percent) if c.coverage_percent is not None else None,
        "effective_coverage_percent": float(pct), "expires_on": c.expires_on.isoformat() if c.expires_on else None,
        "is_active": c.is_active, "expired": bool(c.expires_on and c.expires_on < _today()),
    }


async def list_cards(db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID | None = None, q: str | None = None,
                     provider_id: uuid.UUID | None = None, limit: int = 50) -> list[dict]:
    query = (select(InsuranceCard, Customer.name).join(Customer, Customer.id == InsuranceCard.customer_id)
             .where(InsuranceCard.tenant_id == tenant_id).order_by(Customer.name).limit(limit))
    if customer_id:
        query = query.where(InsuranceCard.customer_id == customer_id)
    if provider_id:
        query = query.where(InsuranceCard.provider_id == provider_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(InsuranceCard.member_number.ilike(like), Customer.name.ilike(like), Customer.phone.ilike(like)))
    return [card_read(c, name) for c, name in (await db.execute(query)).all()]


async def _card(db: AsyncSession, tenant_id: uuid.UUID, card_id: uuid.UUID) -> InsuranceCard:
    c = await db.get(InsuranceCard, card_id)
    if c is None or c.tenant_id != tenant_id:
        raise NotFoundError("Insurance card not found")
    return c


async def save_card(db: AsyncSession, tenant_id: uuid.UUID, user, data, card_id: uuid.UUID | None = None) -> dict:
    values = data.model_dump(exclude_unset=card_id is not None)
    card = await _card(db, tenant_id, card_id) if card_id else None
    customer_id = values.get("customer_id", card.customer_id if card else None)
    provider_id = values.get("provider_id", card.provider_id if card else None)
    customer = await db.get(Customer, customer_id) if customer_id else None
    if customer is None or customer.tenant_id != tenant_id:
        raise ValidationError("Choose the patient from your customers.", field_errors={"customer_id": ["Choose the patient from your customers."]})
    provider = await _provider(db, tenant_id, provider_id)
    if not provider.is_active and (card is None or "provider_id" in values):
        raise ValidationError(f"{provider.name} is switched off. Switch it on in Insurers first.", field_errors={"provider_id": [f"{provider.name} is switched off."]})
    member = values.get("member_number", card.member_number if card else None)
    clash = (await db.execute(select(InsuranceCard.id).where(
        InsuranceCard.tenant_id == tenant_id, InsuranceCard.provider_id == provider_id, func.lower(InsuranceCard.member_number) == member.lower(),
        InsuranceCard.id != card_id if card_id else True))).first()
    if clash:
        message = f"{provider.name} member number {member} is already on another card."
        raise ConflictError(message, field_errors={"member_number": [message]})
    if card:
        before = {k: str(getattr(card, k)) for k in values}
        for k, v in values.items():
            setattr(card, k, v)
        action = "insurance.card_update"
    else:
        card = InsuranceCard(tenant_id=tenant_id, **values)
        db.add(card)
        before, action = {}, "insurance.card_create"
    await db.flush()
    await db.refresh(card)
    await _audit(db, tenant_id, user.id, user.full_name, action, "insurance_card", card.id, f"{provider.name} card {member} for {customer.name}",
                 {"before": before, "after": {k: str(v) for k, v in values.items()}})
    await db.commit()
    return card_read(card, customer.name)


# ── At the till ─────────────────────────────────────────────────────────────

async def checkout_cover(db: AsyncSession, tenant_id: uuid.UUID, card_id: uuid.UUID, customer_id: uuid.UUID | None,
                         total: float, on: date | None = None) -> tuple[InsuranceCard, Decimal, Decimal]:
    """The card used at checkout and the insurer's share of `total`: (card, coverage %, amount). Refuses a card that is not the
    patient's, switched off, expired or with a switched-off insurer."""
    card = await _card(db, tenant_id, card_id)
    if customer_id is None or card.customer_id != customer_id:
        raise ValidationError("Choose the patient on the sale: the insurance card belongs to them.")
    if not card.is_active:
        raise ValidationError("This insurance card is switched off.")
    if card.expires_on and card.expires_on < (on or _today()):
        raise ValidationError(f"This insurance card expired on {card.expires_on.isoformat()}. Update the card or take the full payment.")
    if not card.provider.is_active:
        raise ValidationError(f"{card.provider.name} is switched off in Insurers.")
    pct = money(card.coverage_percent if card.coverage_percent is not None else card.provider.coverage_percent)
    return card, pct, money(Decimal(str(total)) * pct / 100)


async def attach_claim(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, order: Order, card: InsuranceCard, pct: Decimal,
                       insured: Decimal, branch_id: uuid.UUID | None, client_order_id: str | None) -> InsuranceClaim:
    """Record the insurer's share on the completed sale (an "insurance" payment) and open its claim. Inside the sale's transaction."""
    from app.modules.sales.schemas.order_payment import OrderPaymentCreate
    from app.modules.sales.service.order_payment import record_payment

    await record_payment(db, tenant_id, user_id, None, order.id, OrderPaymentCreate(
        amount=float(insured), payment_method=INSURANCE_METHOD, reference_number=card.member_number, paid_at=order.ordered_at,
        branch_id=branch_id, notes=f"{card.provider.name} share ({pct}%)",
        client_payment_id=f"{client_order_id}:insurance" if client_order_id else None,
    ), commit=False)
    payment = (await db.execute(select(OrderPayment).where(
        OrderPayment.order_id == order.id, OrderPayment.payment_method == INSURANCE_METHOD, OrderPayment.status == "Completed")
        .order_by(OrderPayment.created_at.desc()))).scalars().first()
    claim_date = (order.ordered_at or datetime.now(UTC)).date()
    claim = InsuranceClaim(
        tenant_id=tenant_id, reference=await _next_reference(db, tenant_id, InsuranceClaim, "CLM"), status="Pending",
        provider_id=card.provider_id, card_id=card.id, customer_id=order.customer_id, order_id=order.id,
        order_payment_id=payment.id if payment else None, branch_id=branch_id, member_number=card.member_number, coverage_percent=pct,
        sale_total=money(order.total), claimed_amount=insured, copay_amount=money(order.total) - insured,
        claim_date=claim_date, due_date=claim_date + timedelta(days=card.provider.payment_terms_days or 30), created_by=user_id,
    )
    db.add(claim)
    await db.flush()
    await _audit(db, tenant_id, user_id, None, "insurance.claim_create", "insurance_claim", claim.id,
                 f"Claim {claim.reference} of {insured} to {card.provider.name} for sale {order.order_number}",
                 {"order_id": str(order.id), "claimed": str(insured), "coverage_percent": str(pct)})
    return claim


async def on_sale_voided(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> None:
    """A voided sale cancels its claim, unless the insurer has already paid some of it."""
    claim = (await db.execute(select(InsuranceClaim).where(InsuranceClaim.tenant_id == tenant_id, InsuranceClaim.order_id == order_id))).scalars().first()
    if claim is None or claim.status == "Cancelled":
        return
    if money(claim.paid_amount) > 0:
        raise ValidationError(f"{claim.provider.name} has already paid part of claim {claim.reference}. Record a return instead of voiding the sale.")
    claim.status = "Cancelled"


# ── Claims ──────────────────────────────────────────────────────────────────

def _target(claim: InsuranceClaim) -> Decimal:
    return money(claim.approved_amount if claim.approved_amount is not None else claim.claimed_amount)


def claim_read(c: InsuranceClaim, customer_name: str | None = None, order_number: str | None = None) -> dict:
    owed = _target(c) - money(c.paid_amount) if c.status in OPEN_STATUSES else Decimal(0)
    return {
        "id": str(c.id), "reference": c.reference, "status": c.status, "provider_id": str(c.provider_id), "provider_name": c.provider.name,
        "card_id": str(c.card_id) if c.card_id else None, "customer_id": str(c.customer_id) if c.customer_id else None, "customer_name": customer_name,
        "order_id": str(c.order_id), "order_number": order_number, "member_number": c.member_number, "coverage_percent": float(c.coverage_percent),
        "sale_total": float(c.sale_total), "claimed_amount": float(c.claimed_amount), "copay_amount": float(c.copay_amount),
        "approved_amount": float(c.approved_amount) if c.approved_amount is not None else None, "rejected_amount": float(c.rejected_amount),
        "paid_amount": float(c.paid_amount), "outstanding": float(owed), "claim_date": c.claim_date.isoformat(), "due_date": c.due_date.isoformat(),
        "overdue": bool(c.status in OPEN_STATUSES and c.due_date < _today() and owed > 0), "insurer_reference": c.insurer_reference,
        "submitted_at": c.submitted_at.isoformat() if c.submitted_at else None, "decided_at": c.decided_at.isoformat() if c.decided_at else None,
        "rejection_reason": c.rejection_reason, "notes": c.notes,
    }


def _claims_query(tenant_id, status=None, provider_id=None, q=None, overdue=False, branch_ids=None):
    query = (select(InsuranceClaim, Customer.name, Order.order_number)
             .outerjoin(Customer, Customer.id == InsuranceClaim.customer_id).join(Order, Order.id == InsuranceClaim.order_id)
             .where(InsuranceClaim.tenant_id == tenant_id))
    if status == "open":
        query = query.where(InsuranceClaim.status.in_(OPEN_STATUSES))
    elif status:
        query = query.where(InsuranceClaim.status == status)
    if provider_id:
        query = query.where(InsuranceClaim.provider_id == provider_id)
    if overdue:
        query = query.where(InsuranceClaim.status.in_(OPEN_STATUSES), InsuranceClaim.due_date < _today())
    if branch_ids is not None:
        query = query.where(InsuranceClaim.branch_id.in_(branch_ids))
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(InsuranceClaim.reference.ilike(like), InsuranceClaim.member_number.ilike(like), Customer.name.ilike(like),
                                Order.order_number.ilike(like), InsuranceClaim.insurer_reference.ilike(like)))
    return query


async def list_claims(db: AsyncSession, tenant_id: uuid.UUID, *, status=None, provider_id=None, q=None, overdue=False, branch_ids=None,
                      offset=0, limit=50) -> tuple[list[dict], int]:
    query = _claims_query(tenant_id, status, provider_id, q, overdue, branch_ids)
    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    rows = (await db.execute(query.order_by(InsuranceClaim.claim_date.desc(), InsuranceClaim.reference.desc()).offset(offset).limit(limit))).all()
    return [claim_read(c, name, number) for c, name, number in rows], total


async def _claim(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID, lock: bool = False) -> InsuranceClaim:
    query = select(InsuranceClaim).where(InsuranceClaim.id == claim_id, InsuranceClaim.tenant_id == tenant_id)
    claim = (await db.execute(query.with_for_update(of=InsuranceClaim) if lock else query)).scalars().first()
    if claim is None:
        raise NotFoundError("Claim not found")
    return claim


async def get_claim(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID) -> dict:
    row = (await db.execute(_claims_query(tenant_id).where(InsuranceClaim.id == claim_id))).first()
    if row is None:
        raise NotFoundError("Claim not found")
    data = claim_read(*row)
    lines = (await db.execute(
        select(InsuranceRemittance, InsuranceRemittanceLine.amount).join(InsuranceRemittanceLine, InsuranceRemittanceLine.remittance_id == InsuranceRemittance.id)
        .where(InsuranceRemittanceLine.claim_id == claim_id).order_by(InsuranceRemittance.paid_on))).all()
    data["payments"] = [{"reference": r.reference, "paid_on": r.paid_on.isoformat(), "amount": float(a), "payment_method": r.payment_method,
                         "payment_reference": r.payment_reference} for r, a in lines]
    return data


async def submit_claims(db: AsyncSession, tenant_id: uuid.UUID, user, claim_ids: list[uuid.UUID], insurer_reference: str | None) -> int:
    claims = (await db.execute(select(InsuranceClaim).where(InsuranceClaim.tenant_id == tenant_id, InsuranceClaim.id.in_(claim_ids)))).scalars().all()
    if len(claims) != len(set(claim_ids)):
        raise NotFoundError("Some claims were not found")
    not_pending = [c.reference for c in claims if c.status != "Pending"]
    if not_pending:
        raise ValidationError(f"Only pending claims can be sent: {', '.join(not_pending[:5])} already moved on.")
    now = datetime.now(UTC)
    for c in claims:
        c.status, c.submitted_at = "Submitted", now
        if insurer_reference:
            c.insurer_reference = insurer_reference
    await _audit(db, tenant_id, user.id, user.full_name, "insurance.claims_submit", "insurance_claim", claims[0].id if claims else "",
                 f"{len(claims)} claim(s) sent to the insurer", {"claims": [c.reference for c in claims], "insurer_reference": insurer_reference})
    await db.commit()
    return len(claims)


async def _move_share(db: AsyncSession, tenant_id: uuid.UUID, user, claim: InsuranceClaim, new_share: Decimal, reason: str) -> None:
    """Change the insurer's share carried on the sale: reverse its insurance payment and record the new share again. What is no
    longer the insurer's becomes the patient's balance on the sale (Debit Accounts Receivable, Credit Insurance Receivable)."""
    from app.modules.sales.schemas.order_payment import OrderPaymentCreate, OrderPaymentReverse
    from app.modules.sales.service.order_payment import record_payment, reverse_payment

    order = await db.get(Order, claim.order_id)
    if claim.order_payment_id:
        await reverse_payment(db, tenant_id, user.id, user.full_name, claim.order_payment_id, OrderPaymentReverse(reason=reason), commit=False)
    claim.order_payment_id = None
    if new_share > 0:
        await record_payment(db, tenant_id, user.id, user.full_name, claim.order_id, OrderPaymentCreate(
            amount=float(new_share), payment_method=INSURANCE_METHOD, reference_number=claim.member_number,
            branch_id=claim.branch_id, notes=f"{claim.provider.name} approved share",
        ), commit=False)
        payment = (await db.execute(select(OrderPayment).where(
            OrderPayment.order_id == claim.order_id, OrderPayment.payment_method == INSURANCE_METHOD, OrderPayment.status == "Completed")
            .order_by(OrderPayment.created_at.desc()))).scalars().first()
        claim.order_payment_id = payment.id if payment else None
    if order is not None and order.due_date is None:
        order.due_date = _today()  # the patient's part is due now


async def decide_claim(db: AsyncSession, tenant_id: uuid.UUID, user, claim_id: uuid.UUID, approved: float, reason: str | None,
                       insurer_reference: str | None) -> dict:
    claim = await _claim(db, tenant_id, claim_id, lock=True)
    if claim.status not in ("Pending", "Submitted"):
        raise ValidationError(f"Claim {claim.reference} is {claim.status}: the insurer's decision is already recorded.")
    approved_amount = money(approved)
    claimed = money(claim.claimed_amount)
    if approved_amount < 0 or approved_amount > claimed:
        message = f"The approved amount must be between 0 and the {claimed} claimed."
        raise ValidationError(message, field_errors={"approved_amount": [message]})
    rejected = claimed - approved_amount
    if rejected > 0 and not (reason or "").strip():
        message = "Say why the insurer rejected it, so the patient can be told."
        raise ValidationError(message, field_errors={"reason": [message]})
    if rejected > 0:
        await _move_share(db, tenant_id, user, claim, approved_amount, f"Insurer rejected {rejected} of claim {claim.reference}")
    claim.approved_amount, claim.rejected_amount = approved_amount, rejected
    claim.status = "Rejected" if approved_amount == 0 else "Approved"
    claim.decided_at = datetime.now(UTC)
    claim.rejection_reason = (reason or "").strip() or None
    if insurer_reference:
        claim.insurer_reference = insurer_reference
    await _audit(db, tenant_id, user.id, user.full_name, "insurance.claim_decide", "insurance_claim", claim.id,
                 f"Claim {claim.reference}: {approved_amount} approved, {rejected} rejected",
                 {"approved": str(approved_amount), "rejected": str(rejected), "reason": claim.rejection_reason})
    await db.commit()
    return await get_claim(db, tenant_id, claim.id)


# ── Insurers' payments ──────────────────────────────────────────────────────

async def _post_remittance(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, remittance: InsuranceRemittance, provider_name: str) -> uuid.UUID:
    from app.modules.accounting.models.transaction import Transaction
    from app.modules.accounting.models.transaction_line import TransactionLine
    from app.modules.accounting.repository import TransactionRepository
    from app.modules.accounting.service.transaction import _ledger_currency, _posting_account

    repo = TransactionRepository(db)
    await repo.assert_period_open(tenant_id, remittance.paid_on)
    code, label = REMITTANCE_ACCOUNTS[remittance.payment_method]
    cash_id = await _posting_account(db, tenant_id, code, label)
    receivable_id = await _posting_account(db, tenant_id, "1110", "Insurance Receivable")
    txn = await repo.save(Transaction(
        tenant_id=tenant_id, currency_code=await _ledger_currency(db, tenant_id), reference=await repo.next_reference(tenant_id),
        type="customer_payment", status="Posted", transaction_date=remittance.paid_on,
        description=f"Insurance payment {remittance.reference} from {provider_name}", created_by=user_id,
    ))
    amount = money(remittance.amount)
    db.add(TransactionLine(transaction_id=txn.id, account_id=cash_id, type="debit", amount=amount, description=label))
    db.add(TransactionLine(transaction_id=txn.id, account_id=receivable_id, type="credit", amount=amount, description="Insurance Receivable"))
    return txn.id


async def record_remittance(db: AsyncSession, tenant_id: uuid.UUID, user, data) -> dict:
    from app.modules.accounting.repository.reporting import ReportingRepository

    await ReportingRepository(db).lock_tenant(tenant_id)
    provider = await _provider(db, tenant_id, data.provider_id)
    if not data.lines:
        raise ValidationError("Choose the claims this payment covers.", field_errors={"lines": ["Choose the claims this payment covers."]})
    total = money(sum(money(line.amount) for line in data.lines))
    if money(data.amount) != total:
        message = f"The amounts given to claims add up to {total}, not the {money(data.amount)} received."
        raise ValidationError(message, field_errors={"amount": [message]})
    if len({line.claim_id for line in data.lines}) != len(data.lines):
        raise ValidationError("Each claim can appear once in a payment.")
    claims = {}
    for line in data.lines:
        claim = await _claim(db, tenant_id, line.claim_id, lock=True)
        if claim.provider_id != provider.id:
            raise ValidationError(f"Claim {claim.reference} is for {claim.provider.name}, not {provider.name}.")
        if claim.status not in OPEN_STATUSES:
            raise ValidationError(f"Claim {claim.reference} is {claim.status} and takes no more payments.")
        left = _target(claim) - money(claim.paid_amount)
        if money(line.amount) > left:
            raise ValidationError(f"Claim {claim.reference} has {left} left to pay, less than {money(line.amount)}.")
        claims[claim.id] = claim
    remittance = InsuranceRemittance(
        tenant_id=tenant_id, reference=await _next_reference(db, tenant_id, InsuranceRemittance, "IPY"), provider_id=provider.id,
        amount=total, payment_method=data.payment_method, payment_reference=data.payment_reference, paid_on=data.paid_on or _today(),
        notes=data.notes, received_by=user.id,
        lines=[InsuranceRemittanceLine(claim_id=line.claim_id, amount=money(line.amount)) for line in data.lines],
    )
    db.add(remittance)
    await db.flush()
    remittance.accounting_transaction_id = await _post_remittance(db, tenant_id, user.id, remittance, provider.name)
    for line in data.lines:
        claim = claims[line.claim_id]
        if claim.approved_amount is None:  # paid before a decision was recorded: the insurer accepted the claim
            claim.approved_amount, claim.decided_at = money(claim.claimed_amount), datetime.now(UTC)
        claim.paid_amount = money(claim.paid_amount) + money(line.amount)
        claim.status = "Paid" if claim.paid_amount >= _target(claim) else "PartlyPaid"
    await _audit(db, tenant_id, user.id, user.full_name, "insurance.remittance_create", "insurance_remittance", remittance.id,
                 f"{provider.name} paid {total} ({remittance.reference}) over {len(data.lines)} claim(s)",
                 {"lines": [{"claim": claims[line.claim_id].reference, "amount": str(money(line.amount))} for line in data.lines]})
    await db.commit()
    return {"id": str(remittance.id), "reference": remittance.reference, "amount": float(total), "claims": len(data.lines)}


async def summary(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    owed = func.coalesce(InsuranceClaim.approved_amount, InsuranceClaim.claimed_amount) - InsuranceClaim.paid_amount
    open_ = InsuranceClaim.status.in_(OPEN_STATUSES)
    row = (await db.execute(select(
        func.count().filter(open_), func.coalesce(func.sum(owed).filter(open_), 0),
        func.coalesce(func.sum(owed).filter(open_, InsuranceClaim.due_date < _today()), 0),
        func.count().filter(InsuranceClaim.status == "Pending"),
        func.coalesce(func.sum(InsuranceClaim.rejected_amount), 0),
    ).where(InsuranceClaim.tenant_id == tenant_id))).one()
    month_start = _today().replace(day=1)
    received = (await db.execute(select(func.coalesce(func.sum(InsuranceRemittance.amount), 0)).where(
        InsuranceRemittance.tenant_id == tenant_id, InsuranceRemittance.paid_on >= month_start))).scalar_one()
    return {"open_claims": row[0], "outstanding": float(row[1]), "overdue": float(row[2]), "to_send": row[3], "rejected_total": float(row[4]),
            "received_this_month": float(received)}
