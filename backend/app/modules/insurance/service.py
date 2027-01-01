"""Insurance: insurers, patients' cards, claims made at the till, insurers' decisions and their payments.

Accounting (all through the existing sales and ledger code):
- At checkout the insurer's share is a sale payment of method "insurance": Debit 1110 Insurance Receivable, Credit 1100 Accounts
  Receivable. The patient owes only the co-pay.
- An insurer that rejects all or part of a claim: the insurance payment is reversed and, for the part approved, recorded again, so the
  rejected part is owed by the patient again on the sale (Debit 1100, Credit 1110, net).
- An insurer's payment (remittance) over one or more claims: Debit the account the money landed in, Credit 1110. Undoing it reverses
  that journal and the claims are owed again.

How much the insurer covers is worked out in calculator.py; the sale, its void, corrections and returns are in checkout.py; plans and
coverage rules are in setup.py.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.insurance.checkout import (
    card_problem,
    cover_of,
    price_sale,
    record_share,
    release_share,
)
from app.modules.insurance.models import (
    OPEN_STATUSES,
    InsuranceCard,
    InsuranceClaim,
    InsurancePlan,
    InsuranceProvider,
    InsuranceRemittance,
    InsuranceRemittanceLine,
    InsuranceRule,
)
from app.modules.insurance.setup import (
    check_range,
    field_error,
    has_open_plans,
    open_plan,
    open_provider,
)
from app.modules.sales.models.customer import Customer
from app.modules.sales.models.order import Order

REMITTANCE_ACCOUNTS = {"cash": ("1000", "Cash"), "bank": ("1010", "Bank"), "mobile": ("1020", "Mobile Money")}
CENT = Decimal("0.01")
DEBT_DAYS = 14  # to pay a part the insurer refused, unless another date is given


def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


async def business_today(db: AsyncSession, tenant_id: uuid.UUID) -> date:
    from app.modules.sales.service.order import _business_day
    return await _business_day(db, tenant_id, datetime.now(UTC))


async def lock_money(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """The business's money writes one at a time, so two people can't answer or pay a claim at once."""
    from app.modules.sales.repository import OrderRepository
    await OrderRepository(db).lock_financial_writes(tenant_id)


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
        "maximum_amount": float(p.maximum_amount) if p.maximum_amount is not None else None, "contact_name": p.contact_name,
        "phone": p.phone, "email": p.email, "notes": p.notes, "is_active": p.is_active,
        "open_claims": stats.get("open_claims", 0), "outstanding": stats.get("outstanding", 0.0), "overdue": stats.get("overdue", 0.0),
        "cards": stats.get("cards", 0), "plans": stats.get("plans", 0),
    }


async def _provider_stats(db: AsyncSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, dict]:
    today = await business_today(db, tenant_id)
    owed = func.coalesce(InsuranceClaim.approved_amount, InsuranceClaim.claimed_amount) - InsuranceClaim.paid_amount
    rows = (await db.execute(
        select(InsuranceClaim.provider_id, func.count(), func.coalesce(func.sum(owed), 0),
               func.coalesce(func.sum(owed).filter(InsuranceClaim.due_date < today), 0))
        .where(InsuranceClaim.tenant_id == tenant_id, InsuranceClaim.status.in_(OPEN_STATUSES))
        .group_by(InsuranceClaim.provider_id)
    )).all()
    stats = {pid: {"open_claims": n, "outstanding": float(out), "overdue": float(over)} for pid, n, out, over in rows}
    for key, model in (("cards", InsuranceCard), ("plans", InsurancePlan)):
        for pid, n in (await db.execute(select(model.provider_id, func.count()).where(model.tenant_id == tenant_id, model.is_active.is_(True))
                                        .group_by(model.provider_id))).all():
            stats.setdefault(pid, {})[key] = n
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


# Rwanda's common health insurers, to add in one go. The share is a starting point: each business checks it against its agreement
# with the insurer and edits it, like any insurer it adds itself. (code, name, share the insurer pays %, kind, what it is)
COMMON_RW = (
    ("RSSB", "RSSB Medical Scheme (RAMA)", 85, "public", "Public servants and employees of member companies; the patient pays 15%."),
    ("CBHI", "Mutuelle de Santé (CBHI)", 90, "community", "Community-based health insurance run by RSSB; the patient pays 10%."),
    ("MMI", "MMI (Military Medical Insurance)", 85, "public", "Military, police and their families; the patient pays 15%."),
    ("MIS-UR", "MIS-UR (University of Rwanda)", 80, "employer", "University of Rwanda staff and students' medical scheme."),
    ("RADIANT", "Radiant Insurance", 80, "private", "Private insurer: the share depends on the member's scheme."),
    ("SANLAM", "Sanlam Allianz", 80, "private", "Private insurer (formerly Sanlam and Allianz Rwanda): the share depends on the scheme."),
    ("BRITAM", "Britam Insurance", 80, "private", "Private insurer: the share depends on the member's scheme."),
    ("PRIME", "Prime Insurance", 80, "private", "Private insurer: the share depends on the member's scheme."),
    ("OLDMUTUAL", "Old Mutual Insurance (formerly UAP)", 80, "private", "Private insurer: the share depends on the member's scheme."),
    ("SONARWA", "SONARWA General Insurance", 80, "private", "Private insurer: the share depends on the member's scheme."),
    ("BKGI", "BK General Insurance", 80, "private", "Private insurer: the share depends on the member's scheme."),
    ("EDENCARE", "Eden Care Medical", 80, "private", "Private health insurer: the share depends on the member's plan."),
    ("MAYFAIR", "Mayfair Insurance", 80, "private", "Private insurer: the share depends on the member's scheme."),
)


async def _have(db: AsyncSession, tenant_id: uuid.UUID) -> tuple[set[str], set[str]]:
    rows = (await db.execute(select(InsuranceProvider.code, InsuranceProvider.name).where(InsuranceProvider.tenant_id == tenant_id))).all()
    return {(c or "").strip().upper() for c, _ in rows if c}, {n.strip().lower() for _, n in rows}


def _already(code: str, name: str, codes: set[str], names: set[str]) -> bool:
    """Added already: same code, same name, or an insurer named by the code alone (an "RSSB" added by hand is RSSB)."""
    return code in codes or name.lower() in names or code.lower() in names


async def common_providers(db: AsyncSession, tenant_id: uuid.UUID) -> list[dict]:
    """The common insurers, each marked if the business already has it (same code or name)."""
    codes, names = await _have(db, tenant_id)
    return [{"code": c, "name": n, "coverage_percent": pct, "kind": kind, "description": text, "added": _already(c, n, codes, names)}
            for c, n, pct, kind, text in COMMON_RW]


async def add_common_providers(db: AsyncSession, tenant_id: uuid.UUID, user, picked: list[str]) -> dict:
    """Add the chosen common insurers in one save; one the business already has is left as it is."""
    known = {c: (n, pct, text) for c, n, pct, _, text in COMMON_RW}
    unknown = [c for c in picked if c not in known]
    if unknown:
        raise ValidationError(f"Unknown insurer: {', '.join(unknown)}.", field_errors={"codes": ["Choose insurers from the list."]})
    codes, names = await _have(db, tenant_id)
    added = []
    for code in dict.fromkeys(picked):
        name, pct, text = known[code]
        if _already(code, name, codes, names):
            continue
        p = InsuranceProvider(tenant_id=tenant_id, name=name, code=code, coverage_percent=pct, payment_terms_days=30,
                              notes=f"{text} Check the share and payment days against your agreement.")
        db.add(p)
        added.append(p)
    await db.flush()
    for p in added:
        await _audit(db, tenant_id, user.id, user.full_name, "insurance.provider_create", "insurance_provider", p.id, f"Insurer {p.name} added (common in Rwanda)",
                     {"after": {"name": p.name, "code": p.code, "coverage_percent": str(p.coverage_percent)}})
    await db.commit()
    return {"added": [p.name for p in added], "skipped": len(dict.fromkeys(picked)) - len(added)}


# ── Cards ───────────────────────────────────────────────────────────────────

def _on_a_sale():
    """Whether a card was used: on a sale (one waiting for approval too) or on a claim."""
    return or_(select(Order.id).where(Order.insurance_card_id == InsuranceCard.id).exists(), select(InsuranceClaim.id).where(InsuranceClaim.card_id == InsuranceCard.id).exists())


def card_read(c: InsuranceCard, customer_name: str | None = None, today: date | None = None) -> dict:
    today = today or datetime.now(UTC).date()
    return {
        "id": str(c.id), "customer_id": str(c.customer_id), "customer_name": customer_name, "provider_id": str(c.provider_id),
        "provider_name": c.provider.name, "plan_id": str(c.plan_id) if c.plan_id else None, "plan_name": c.plan.name if c.plan else None,
        "member_number": c.member_number, "insurance_type": c.insurance_type, "holder_name": c.holder_name,
        "relationship_to_holder": c.relationship_to_holder, "coverage_percent": float(c.coverage_percent) if c.coverage_percent is not None else None,
        "effective_coverage_percent": float(cover_of(c).coverage_percent), "valid_from": c.valid_from.isoformat() if c.valid_from else None,
        "expires_on": c.expires_on.isoformat() if c.expires_on else None, "notes": c.notes, "is_active": c.is_active, "is_primary": c.is_primary,
        "expired": bool(c.expires_on and c.expires_on < today), "unusable_reason": card_problem(c, today),
        "replaced_at": c.replaced_at.isoformat() if c.replaced_at else None,
    }


async def list_cards(db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID | None = None, q: str | None = None,
                     provider_id: uuid.UUID | None = None, limit: int = 50) -> list[dict]:
    query = (select(InsuranceCard, Customer.name).join(Customer, Customer.id == InsuranceCard.customer_id)
             .where(InsuranceCard.tenant_id == tenant_id)
             .order_by(Customer.name, InsuranceCard.replaced_at.desc().nulls_first(), InsuranceCard.is_primary.desc(), InsuranceCard.created_at.desc()).limit(limit))
    if customer_id:
        query = query.where(InsuranceCard.customer_id == customer_id)
    if provider_id:
        query = query.where(InsuranceCard.provider_id == provider_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(InsuranceCard.member_number.ilike(like), Customer.name.ilike(like), Customer.phone.ilike(like)))
    today = await business_today(db, tenant_id)
    return [card_read(c, name, today) for c, name in (await db.execute(query)).all()]


async def _card(db: AsyncSession, tenant_id: uuid.UUID, card_id: uuid.UUID) -> tuple[InsuranceCard, bool]:
    """A card about to change, locked, and whether it was used. A replaced card never changes again."""
    c = (await db.execute(select(InsuranceCard).where(InsuranceCard.id == card_id, InsuranceCard.tenant_id == tenant_id)
                          .with_for_update(of=InsuranceCard).execution_options(populate_existing=True))).scalar_one_or_none()
    if c is None:
        raise NotFoundError("Insurance card not found")
    if c.replaced_at:
        raise ConflictError("This is an old insurance card, kept as it was for its past sales. Use the customer's new card.", code="CARD_REPLACED")
    return c, bool((await db.execute(select(_on_a_sale()).where(InsuranceCard.id == card_id))).scalar_one())


# What may still change on a card already used in a sale: the rest is what its past sales were made with.
CARD_SWITCHES = {"is_active", "is_primary", "notes"}


def _same(old, new) -> bool:
    return old == new or (isinstance(new, float) and old is not None and Decimal(str(old)) == Decimal(str(new)))


async def save_card(db: AsyncSession, tenant_id: uuid.UUID, user, data, card_id: uuid.UUID | None = None, *, commit: bool = True, prefix: str = "") -> dict:
    """Add or change an insurance card. A patient's new card with an insurer goes on top of their card there: the new one is used from now on
    and the old one is kept as it was for its past sales. commit=False joins the caller's transaction (a customer created together with their card);
    `prefix` is where the card's fields sit in the caller's form."""
    values = data.model_dump(exclude_unset=card_id is not None)
    card, used = await _card(db, tenant_id, card_id) if card_id else (None, False)
    if card and used and any(not _same(getattr(card, k), v) for k, v in values.items() if k not in CARD_SWITCHES):
        raise ConflictError("This insurance card was already used in a sale, so its details can't change. Add the new card; this one is kept for its past sales.",
                            code="CARD_USED")
    today = await business_today(db, tenant_id)
    customer_id = card.customer_id if card else values["customer_id"]
    customer = await db.get(Customer, customer_id)
    if customer is None or customer.tenant_id != tenant_id:
        raise field_error(ValidationError, "customer_id", "Choose the patient from your customers.")
    provider_id = values.get("provider_id", card.provider_id if card else None)
    moved = card is not None and provider_id != card.provider_id
    if moved:
        values.setdefault("plan_id", None)  # a plan belongs to its insurer
    plan_id = values.get("plan_id", card.plan_id if card else None)
    provider = card.provider if card and not moved else await open_provider(db, tenant_id, provider_id, f"{prefix}provider_id")
    if plan_id and (card is None or plan_id != card.plan_id):
        await open_plan(db, tenant_id, provider, plan_id, today, f"{prefix}plan_id")
    if not plan_id and (card is None or moved or card.plan_id) and await has_open_plans(db, tenant_id, provider.id, today):
        raise field_error(ValidationError, f"{prefix}plan_id", f"Choose the {provider.name} plan on the card.")
    check_range(values.get("valid_from", card.valid_from if card else None), values.get("expires_on", card.expires_on if card else None), f"{prefix}expires_on")
    if card is None:
        current = (await db.execute(select(InsuranceCard).where(InsuranceCard.tenant_id == tenant_id, InsuranceCard.customer_id == customer_id,
                                    InsuranceCard.provider_id == provider.id, InsuranceCard.replaced_at.is_(None)).with_for_update(of=InsuranceCard))).scalars().all()
        starts = values.get("valid_from")
        if starts and starts > today and any(card_problem(c, today) is None for c in current):
            raise field_error(ValidationError, f"{prefix}valid_from", f"This card starts on {starts:%d %b %Y}. Add it on that day: until then the customer's current {provider.name} card is used.")
        for old in current:
            values["is_primary"] = values.get("is_primary") or old.is_primary
            old.replaced_at, old.is_active, old.is_primary = datetime.now(UTC), False, False
        await db.flush()
    member = values.get("member_number", card.member_number if card else None)
    clash = (await db.execute(select(InsuranceCard.id).where(
        InsuranceCard.tenant_id == tenant_id, InsuranceCard.provider_id == provider.id, func.lower(InsuranceCard.member_number) == member.lower(), InsuranceCard.replaced_at.is_(None),
        InsuranceCard.id != card_id if card_id else True))).first()
    if clash:
        raise field_error(ConflictError, f"{prefix}member_number", f"{provider.name} member number {member} is already on another card.")
    others = InsuranceCard.tenant_id == tenant_id, InsuranceCard.customer_id == customer_id, InsuranceCard.replaced_at.is_(None), InsuranceCard.id != card_id if card_id else True
    if card is None and not (await db.execute(select(InsuranceCard.id).where(*others).limit(1))).first():
        values["is_primary"] = True  # the only card is the main one
    if values.get("is_primary"):
        await db.execute(update(InsuranceCard).where(*others).values(is_primary=False))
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
    if user is not None:
        await _audit(db, tenant_id, user.id, user.full_name, action, "insurance_card", card.id, f"{provider.name} card {member} for {customer.name}",
                     {"before": before, "after": {k: str(v) for k, v in values.items()}})
    if commit:
        await db.commit()
    return card_read(card, customer.name, today)


# ── At the till ─────────────────────────────────────────────────────────────

async def preview(db: AsyncSession, tenant_id: uuid.UUID, data) -> dict:
    """What the insurer and the patient would each pay for a cart, from the rules the checkout uses. Stores nothing."""
    from app.modules.currency.service import get_base_currency
    from app.modules.sales.service.order import _business_day, _price_vat
    sold = data.sold_at or datetime.now(UTC)
    sold = sold if sold.tzinfo else sold.replace(tzinfo=UTC)
    taxed = (await _price_vat(db, tenant_id, data.items, data.discount, sold.date()))[3]
    base = await get_base_currency(db, tenant_id)
    split = await price_sale(db, tenant_id, data.card_id, data.customer_id, data.items, [x.gross for x in taxed.lines],
                             await _business_day(db, tenant_id, sold), base, base)
    return {"total": float(split.gross), "insurer_amount": float(split.insurer), "patient_amount": float(split.patient), "sale_capped": split.sale_capped,
            "lines": [{"product_name": x.line.name, "total": float(x.line.gross), "percent": float(x.percent), "insurer_amount": float(x.insurer),
                       "patient_amount": float(x.patient), "basis": x.basis, "capped": x.capped} for x in split.lines]}


# ── Claims ──────────────────────────────────────────────────────────────────

def _target(claim: InsuranceClaim) -> Decimal:
    return money(claim.approved_amount if claim.approved_amount is not None else claim.claimed_amount)


def claim_read(c: InsuranceClaim, customer_name: str | None = None, order_number: str | None = None, today: date | None = None) -> dict:
    today = today or datetime.now(UTC).date()
    owed = _target(c) - money(c.paid_amount) if c.status in OPEN_STATUSES else Decimal(0)
    return {
        "id": str(c.id), "reference": c.reference, "status": c.status, "provider_id": str(c.provider_id), "provider_name": c.provider.name,
        "card_id": str(c.card_id) if c.card_id else None, "customer_id": str(c.customer_id) if c.customer_id else None, "customer_name": customer_name,
        "order_id": str(c.order_id), "order_number": order_number, "member_number": c.member_number, "coverage_percent": float(c.coverage_percent),
        "sale_total": float(c.sale_total), "claimed_amount": float(c.claimed_amount), "copay_amount": float(c.copay_amount),
        "approved_amount": float(c.approved_amount) if c.approved_amount is not None else None, "rejected_amount": float(c.rejected_amount),
        "paid_amount": float(c.paid_amount), "outstanding": float(owed), "claim_date": c.claim_date.isoformat(), "due_date": c.due_date.isoformat(),
        "overdue": bool(c.status in OPEN_STATUSES and c.due_date < today and owed > 0), "insurer_reference": c.insurer_reference,
        "submitted_at": c.submitted_at.isoformat() if c.submitted_at else None, "decided_at": c.decided_at.isoformat() if c.decided_at else None,
        "rejection_reason": c.rejection_reason, "notes": c.notes, "plan_name": c.plan.name if c.plan else None,
        "returned_amount": float(c.returned_amount),
    }


def _claims_query(tenant_id, status=None, provider_id=None, q=None, overdue_before=None, branch_ids=None, date_from=None, date_to=None):
    query = (select(InsuranceClaim, Customer.name, Order.order_number)
             .outerjoin(Customer, Customer.id == InsuranceClaim.customer_id).join(Order, Order.id == InsuranceClaim.order_id)
             .where(InsuranceClaim.tenant_id == tenant_id))
    if status == "open":
        query = query.where(InsuranceClaim.status.in_(OPEN_STATUSES))
    elif status == "to_collect":  # accepted, not fully paid yet
        query = query.where(InsuranceClaim.status.in_(("Approved", "PartlyPaid")))
    elif status:
        query = query.where(InsuranceClaim.status == status)
    if provider_id:
        query = query.where(InsuranceClaim.provider_id == provider_id)
    if overdue_before:
        query = query.where(InsuranceClaim.status.in_(OPEN_STATUSES), InsuranceClaim.due_date < overdue_before)
    if date_from:
        query = query.where(InsuranceClaim.claim_date >= date_from)
    if date_to:
        query = query.where(InsuranceClaim.claim_date <= date_to)
    if branch_ids is not None:
        query = query.where(InsuranceClaim.branch_id.in_(branch_ids))
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(InsuranceClaim.reference.ilike(like), InsuranceClaim.member_number.ilike(like), Customer.name.ilike(like),
                                Order.order_number.ilike(like), InsuranceClaim.insurer_reference.ilike(like)))
    return query


async def list_claims(db: AsyncSession, tenant_id: uuid.UUID, *, status=None, provider_id=None, q=None, overdue=False, branch_ids=None, date_from=None,
                      date_to=None, offset=0, limit=50) -> tuple[list[dict], int]:
    today = await business_today(db, tenant_id)
    query = _claims_query(tenant_id, status, provider_id, q, today if overdue else None, branch_ids, date_from, date_to)
    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    rows = (await db.execute(query.order_by(InsuranceClaim.claim_date.desc(), InsuranceClaim.reference.desc()).offset(offset).limit(limit))).all()
    return [claim_read(c, name, number, today) for c, name, number in rows], total


async def _claim(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID, branch_ids: list[uuid.UUID] | None = None, lock: bool = False) -> InsuranceClaim:
    """The claim as it is now. `branch_ids` are the branches the person may see (None: all): a claim elsewhere is not found."""
    query = select(InsuranceClaim).where(InsuranceClaim.id == claim_id, InsuranceClaim.tenant_id == tenant_id)
    if branch_ids is not None:
        query = query.where(InsuranceClaim.branch_id.in_(branch_ids))
    query = query.execution_options(populate_existing=True)
    claim = (await db.execute(query.with_for_update(of=InsuranceClaim) if lock else query)).scalars().first()
    if claim is None:
        raise NotFoundError("Claim not found")
    return claim


async def get_claim(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID, branch_ids: list[uuid.UUID] | None = None) -> dict:
    row = (await db.execute(_claims_query(tenant_id, branch_ids=branch_ids).where(InsuranceClaim.id == claim_id).execution_options(populate_existing=True))).first()
    if row is None:
        raise NotFoundError("Claim not found")
    data = claim_read(*row, await business_today(db, tenant_id))
    data["items"] = [{"product_name": i.product_name, "quantity": float(i.quantity), "coverage_percent": float(i.coverage_percent),
                      "insurer_amount": float(i.insurer_amount), "patient_amount": float(i.patient_amount)} for i in row[0].items]
    lines = (await db.execute(
        select(InsuranceRemittance, InsuranceRemittanceLine.amount).join(InsuranceRemittanceLine, InsuranceRemittanceLine.remittance_id == InsuranceRemittance.id)
        .where(InsuranceRemittanceLine.claim_id == claim_id).order_by(InsuranceRemittance.paid_on, InsuranceRemittance.created_at))).all()
    data["payments"] = [{"id": str(r.id), "reference": r.reference, "paid_on": r.paid_on.isoformat(), "amount": float(a), "payment_method": r.payment_method,
                         "payment_reference": r.payment_reference, "claims": len(r.lines), "total": float(r.amount),
                         "reversed_at": r.reversed_at.isoformat() if r.reversed_at else None, "reversal_reason": r.reversal_reason} for r, a in lines]
    return data


async def save_notes(db: AsyncSession, tenant_id: uuid.UUID, user, claim_id: uuid.UUID, notes: str | None, branch_ids: list[uuid.UUID] | None = None) -> dict:
    claim = await _claim(db, tenant_id, claim_id, branch_ids)
    before, claim.notes = claim.notes, notes or None
    await _audit(db, tenant_id, user.id, user.full_name, "insurance.claim_note", "insurance_claim", claim.id, f"Notes of claim {claim.reference} changed",
                 {"before": before, "after": claim.notes})
    await db.commit()
    return await get_claim(db, tenant_id, claim.id)


async def submit_claims(db: AsyncSession, tenant_id: uuid.UUID, user, claim_ids: list[uuid.UUID], insurer_reference: str | None,
                        branch_ids: list[uuid.UUID] | None = None) -> int:
    await lock_money(db, tenant_id)
    query = select(InsuranceClaim).where(InsuranceClaim.tenant_id == tenant_id, InsuranceClaim.id.in_(claim_ids)).execution_options(populate_existing=True)
    claims = (await db.execute(query if branch_ids is None else query.where(InsuranceClaim.branch_id.in_(branch_ids)))).scalars().all()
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


async def decide_claim(db: AsyncSession, tenant_id: uuid.UUID, user, claim_id: uuid.UUID, approved: float, reason: str | None,
                       insurer_reference: str | None, patient_due_date: date | None = None, branch_ids: list[uuid.UUID] | None = None) -> dict:
    """The insurer's answer. What it does not cover becomes the patient's balance on the sale (Debit 1100, Credit 1110). An accepted
    claim can still be lowered or refused until the insurer pays."""
    await lock_money(db, tenant_id)
    claim = await _claim(db, tenant_id, claim_id, branch_ids, lock=True)
    if claim.status not in ("Pending", "Submitted", "Approved"):
        raise ValidationError(f"Claim {claim.reference} is {claim.status}: the insurer's decision is already recorded.")
    approved_amount, share = money(approved), _target(claim)
    if approved_amount > share or (claim.status == "Approved" and approved_amount == share):
        message = (f"The insurer already accepted {share:,.2f}. Enter a lower amount to change that." if claim.status == "Approved"
                   else f"The approved amount must be between 0 and the {share:,.2f} claimed.")
        raise ValidationError(message, field_errors={"approved_amount": [message]})
    reason = (reason or "").strip()
    if approved_amount < share:
        if not reason:
            message = "Say why the insurer rejected it, so the patient can be told."
            raise ValidationError(message, field_errors={"reason": [message]})
        await release_share(db, tenant_id, user.id, claim, f"Insurer rejected {share - approved_amount} of claim {claim.reference}: {reason}")
        kept = approved_amount + money(claim.returned_amount)  # goods returned earlier were already settled with the insurer
        if kept > 0:
            await record_share(db, tenant_id, user.id, claim, kept)
        order = await db.get(Order, claim.order_id)
        if order.due_date is None and money(order.amount_paid) < money(order.total):
            order.due_date = patient_due_date or await business_today(db, tenant_id) + timedelta(days=DEBT_DAYS)
        claim.rejection_reason = reason
    claim.approved_amount, claim.rejected_amount = approved_amount, money(claim.claimed_amount) - approved_amount
    claim.status = "Rejected" if approved_amount == 0 else "Approved"
    claim.decided_at = datetime.now(UTC)
    if insurer_reference:
        claim.insurer_reference = insurer_reference
    await _audit(db, tenant_id, user.id, user.full_name, "insurance.claim_decide", "insurance_claim", claim.id,
                 f"Claim {claim.reference}: {approved_amount} approved, {claim.rejected_amount} rejected",
                 {"approved": str(approved_amount), "rejected": str(claim.rejected_amount), "reason": reason or None})
    await db.commit()
    return await get_claim(db, tenant_id, claim.id)


# ── Insurers' payments ──────────────────────────────────────────────────────

async def record_remittance(db: AsyncSession, tenant_id: uuid.UUID, user, data, branch_ids: list[uuid.UUID] | None = None) -> dict:
    from app.modules.accounting.repository import TransactionRepository
    from app.modules.accounting.service.transaction import post_journal

    await lock_money(db, tenant_id)
    today = await business_today(db, tenant_id)
    paid_on = data.paid_on or today
    if paid_on > today:
        raise field_error(ValidationError, "paid_on", "The payment date can't be in the future.")
    await TransactionRepository(db).assert_period_open(tenant_id, paid_on)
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
        claim = await _claim(db, tenant_id, line.claim_id, branch_ids, lock=True)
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
        amount=total, payment_method=data.payment_method, payment_reference=data.payment_reference, paid_on=paid_on,
        notes=data.notes, received_by=user.id,
        lines=[InsuranceRemittanceLine(claim_id=line.claim_id, amount=money(line.amount)) for line in data.lines],
    )
    db.add(remittance)
    await db.flush()
    code, label = REMITTANCE_ACCOUNTS[data.payment_method]
    branches = {c.branch_id for c in claims.values()}
    journal = await post_journal(
        db, tenant_id, user.id, type="insurance_payment", description=f"Insurance payment {remittance.reference} from {provider.name}", posting_date=paid_on,
        branch_id=branches.pop() if len(branches) == 1 else None,
        lines=[(code, label, "debit", total, label), ("1110", "Insurance Receivable", "credit", total, "Insurance Receivable")])
    remittance.accounting_transaction_id = journal.id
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


async def reverse_remittance(db: AsyncSession, tenant_id: uuid.UUID, user, remittance_id: uuid.UUID, reason: str, branch_ids: list[uuid.UUID] | None = None) -> dict:
    """Undo a payment recorded by mistake: its journal is reversed and every claim it covered is owed again."""
    from app.modules.accounting.models.transaction import Transaction
    from app.modules.accounting.repository import TransactionRepository
    from app.modules.accounting.service.transaction import reverse_journal

    await lock_money(db, tenant_id)
    remittance = (await db.execute(select(InsuranceRemittance).where(InsuranceRemittance.id == remittance_id, InsuranceRemittance.tenant_id == tenant_id)
                                   .execution_options(populate_existing=True))).scalars().first()
    if remittance is None:
        raise NotFoundError("Payment not found")
    if remittance.reversed_at:
        raise ConflictError(f"Payment {remittance.reference} was already undone.")
    journal = await db.get(Transaction, remittance.accounting_transaction_id) if remittance.accounting_transaction_id else None
    if journal is None:
        raise ConflictError("This payment's journal can't be found, so it can't be undone here. Ask your accountant.")
    claims = [(await _claim(db, tenant_id, line.claim_id, branch_ids, lock=True), money(line.amount)) for line in remittance.lines]
    today = await business_today(db, tenant_id)
    await TransactionRepository(db).assert_period_open(tenant_id, today)
    await reverse_journal(db, tenant_id, user.id, journal, reason, posting_date=today)
    for claim, amount in claims:
        claim.paid_amount = money(claim.paid_amount) - amount
        claim.status = "PartlyPaid" if claim.paid_amount > 0 else "Approved"
    remittance.reversed_at, remittance.reversed_by, remittance.reversal_reason = datetime.now(UTC), user.id, reason
    await _audit(db, tenant_id, user.id, user.full_name, "insurance.remittance_reverse", "insurance_remittance", remittance.id,
                 f"Insurance payment {remittance.reference} of {remittance.amount} undone", {"claims": [c.reference for c, _ in claims], "reason": reason})
    await db.commit()
    return {"id": str(remittance.id), "reference": remittance.reference, "amount": float(remittance.amount), "claims": len(claims)}


# ── Totals ──────────────────────────────────────────────────────────────────

async def summary(db: AsyncSession, tenant_id: uuid.UUID, branch_ids: list[uuid.UUID] | None = None) -> dict:
    """The money with insurers, step by step, and the setup behind it. Limited to the branches the person may see."""
    today = await business_today(db, tenant_id)
    mine = [InsuranceClaim.tenant_id == tenant_id] + ([] if branch_ids is None else [InsuranceClaim.branch_id.in_(branch_ids)])
    owed = func.coalesce(InsuranceClaim.approved_amount, InsuranceClaim.claimed_amount) - InsuranceClaim.paid_amount
    open_ = InsuranceClaim.status.in_(OPEN_STATUSES)

    def total(*where):
        return func.coalesce(func.sum(owed).filter(*where), 0)
    sent, collect = InsuranceClaim.status == "Submitted", InsuranceClaim.status.in_(("Approved", "PartlyPaid"))
    pending, paid = InsuranceClaim.status == "Pending", InsuranceClaim.paid_amount > 0
    row = (await db.execute(select(
        func.count().filter(open_), total(open_), total(open_, InsuranceClaim.due_date < today), func.count().filter(pending), total(pending),
        func.count().filter(sent), total(sent), func.count().filter(collect), total(collect), func.count().filter(paid),
        func.coalesce(func.sum(InsuranceClaim.paid_amount), 0), func.coalesce(func.sum(InsuranceClaim.rejected_amount), 0),
    ).where(*mine))).one()
    received = (await db.execute(
        select(func.coalesce(func.sum(InsuranceRemittanceLine.amount), 0)).join(InsuranceRemittance, InsuranceRemittance.id == InsuranceRemittanceLine.remittance_id)
        .join(InsuranceClaim, InsuranceClaim.id == InsuranceRemittanceLine.claim_id)
        .where(*mine, InsuranceRemittance.reversed_at.is_(None), InsuranceRemittance.paid_on >= today.replace(day=1)))).scalar_one()
    by_insurer = (await db.execute(
        select(InsuranceProvider.id, InsuranceProvider.name, func.count(), func.sum(owed)).join(InsuranceClaim, InsuranceClaim.provider_id == InsuranceProvider.id)
        .where(*mine, open_).group_by(InsuranceProvider.id, InsuranceProvider.name).order_by(func.sum(owed).desc(), InsuranceProvider.name).limit(5))).all()
    setup = {}
    for key, model in (("insurers", InsuranceProvider), ("plans", InsurancePlan), ("rules", InsuranceRule), ("cards", InsuranceCard)):
        n, active = (await db.execute(select(func.count(), func.count().filter(model.is_active.is_(True))).select_from(model)
                                      .where(model.tenant_id == tenant_id, InsuranceCard.replaced_at.is_(None) if model is InsuranceCard else True))).one()
        setup[key] = {"total": n, "active": active}
    return {
        "open_claims": row[0], "outstanding": float(row[1]), "overdue": float(row[2]), "to_send": row[3], "to_send_amount": float(row[4]),
        "awaiting": row[5], "awaiting_amount": float(row[6]), "to_collect": row[7], "to_collect_amount": float(row[8]),
        "paid": row[9], "paid_amount": float(row[10]), "rejected_total": float(row[11]), "received_this_month": float(received),
        "owed_by": [{"provider_id": str(i), "provider_name": name, "claims": n, "amount": float(amount)} for i, name, n, amount in by_insurer],
        "setup": setup,
    }
