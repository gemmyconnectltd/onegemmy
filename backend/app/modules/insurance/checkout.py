"""Insurance at the sale and after it: the split before it is charged, its claim, and what voids, corrections and returns do to it.

The sale itself is posted as for any customer. The insurer's share is then recorded as an "insurance" payment on it: it leaves the
customer's receivable (1100) for Insurance Receivable (1110) and waits there until the insurer pays the claim. It is never cash."""
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from app.modules.insurance.calculator import Cover, SaleLine, Split, in_force, split_sale
from app.modules.insurance.models import (
    InsuranceCard,
    InsuranceClaim,
    InsuranceClaimItem,
    InsuranceRule,
)
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.variant import ProductVariant
from app.modules.inventory.service.prices import places_for

FIELD = "insurance_card_id"
INSURANCE_METHOD = "insurance"
ZERO = Decimal(0)


async def require_insurance(db: AsyncSession, tenant_id: uuid.UUID, actor=None) -> None:
    """The business has Insurance switched on, and so does the person."""
    from app.modules.tenants.service.feature import feature_enabled
    if not await feature_enabled(db, tenant_id, "insurance"):
        raise ForbiddenError("Insurance is not turned on for this business.")
    if actor is not None and not actor.is_superuser and "insurance" in (getattr(actor, "disabled_modules", None) or []):
        raise ForbiddenError("Insurance has been switched off for your account. Ask an administrator of your business.")


def _refuse(message: str) -> ValidationError:
    return ValidationError(message, field_errors={FIELD: [message]})


def cover_of(card: InsuranceCard) -> Cover:
    """What the card covers by default: its own share, else its plan's, else the insurer's; at most the plan's or insurer's limit a sale."""
    source = card.plan or card.provider
    percent = card.coverage_percent if card.coverage_percent is not None else source.coverage_percent
    return Cover(Decimal(str(percent)), None if source.maximum_amount is None else Decimal(str(source.maximum_amount)))


def card_problem(card: InsuranceCard, on: date, *, already_sold: bool = False) -> str | None:
    """Why this card can't be used for a sale on that day; None when it can. A sale already made with a card (`already_sold`) keeps it
    when it is replaced afterwards."""
    if card.replaced_at and not already_sold:
        return "This insurance card was replaced by a newer one"
    if not card.is_active and not card.replaced_at:
        return "This insurance card is switched off"
    if card.expires_on and card.expires_on < on:
        return f"This insurance card expired on {card.expires_on:%d %b %Y}"
    if card.valid_from and card.valid_from > on:
        return f"This insurance card starts on {card.valid_from:%d %b %Y}"
    if card.plan is not None and not in_force(card.plan, on):
        return f"The plan {card.plan.name} is switched off or not valid on this date"
    if not card.provider.is_active:
        return f"{card.provider.name} is switched off in Insurers"
    return None


async def split_for(db: AsyncSession, tenant_id: uuid.UUID, card: InsuranceCard, items, grosses: list[Decimal], on: date, currency: str) -> Split:
    """The split of these sale lines (`items` carry product_id, variant_id, product_name, quantity) at what each costs the customer."""
    variant_ids = {i.variant_id for i in items if i.variant_id and not i.product_id}
    parents = dict((await db.execute(select(ProductVariant.id, ProductVariant.product_id).where(ProductVariant.id.in_(variant_ids)))).all()) if variant_ids else {}
    product_ids = {i.product_id or parents.get(i.variant_id) for i in items} - {None}
    categories = dict((await db.execute(select(Product.id, Product.category_id).where(
        Product.tenant_id == tenant_id, Product.id.in_(product_ids)))).all()) if product_ids else {}
    rules = (await db.execute(select(InsuranceRule).where(
        InsuranceRule.tenant_id == tenant_id, InsuranceRule.provider_id == card.provider_id, InsuranceRule.is_active.is_(True),
        or_(InsuranceRule.plan_id.is_(None), InsuranceRule.plan_id == card.plan_id) if card.plan_id else InsuranceRule.plan_id.is_(None),
    ).order_by(InsuranceRule.created_at.desc(), InsuranceRule.id))).scalars().all()
    lines = []
    for item, gross in zip(items, grosses, strict=True):
        product_id = item.product_id or parents.get(item.variant_id)
        lines.append(SaleLine(product_id=product_id, category_id=categories.get(product_id), name=item.product_name,
                              quantity=Decimal(str(getattr(item, "quantity", None) or 1)), gross=Decimal(str(gross))))
    return split_sale(cover_of(card), rules, lines, on, places_for(currency))


async def price_sale(db: AsyncSession, tenant_id: uuid.UUID, card_id: uuid.UUID, customer_id: uuid.UUID | None, items, grosses: list[Decimal],
                     on: date, currency: str, base_currency: str, expected: Decimal | None = None, already_sold: bool = False) -> Split:
    """The split a sale is charged with. `expected` is the insurer's share the till showed: another figure stops the sale."""
    if currency != base_currency:
        raise _refuse(f"Insurance sales are made in {base_currency}. Change the sale's currency, or sell without insurance.")
    card = await db.get(InsuranceCard, card_id)
    if card is None or card.tenant_id != tenant_id:
        raise _refuse("Choose one of the customer's insurance cards.")
    if customer_id is None or card.customer_id != customer_id:
        raise _refuse("Choose the patient on the sale: the insurance card belongs to them.")
    if problem := card_problem(card, on, already_sold=already_sold):
        raise _refuse(f"{problem}. Check the customer's cards, or sell without insurance.")
    split = await split_for(db, tenant_id, card, items, grosses, on, currency)
    if expected is not None and abs(split.insurer - expected) > Decimal("0.01"):
        raise ConflictError(f"The insurer now covers {split.insurer:,.2f} of this sale, not {expected:,.2f}. Check the new amounts and complete the sale again.",
                            code="INSURANCE_CHANGED", field_errors={FIELD: ["The insurer's share changed. Check the new amounts."]})
    return split


def order_grosses(items) -> list[Decimal]:
    """What the customer pays per saved sale line, from its VAT snapshot."""
    return [Decimal(str(i.taxable_base or 0)) + Decimal(str(i.tax_amount or 0)) for i in items]


async def record_share(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, claim: InsuranceClaim, amount: Decimal, paid_at: datetime | None = None) -> None:
    """Put the insurer's share on the sale as its "insurance" payment."""
    from app.modules.sales.models.order_payment import OrderPayment
    from app.modules.sales.schemas import OrderPaymentCreate
    from app.modules.sales.service.order_payment import record_payment
    key = f"claim:{uuid.uuid4()}"
    await record_payment(db, tenant_id, user_id, None, claim.order_id, OrderPaymentCreate(
        amount=float(amount), payment_method=INSURANCE_METHOD, reference_number=claim.reference, paid_at=paid_at, branch_id=claim.branch_id,
        client_payment_id=key), commit=False, from_claim=True)
    claim.order_payment_id = await db.scalar(select(OrderPayment.id).where(OrderPayment.tenant_id == tenant_id, OrderPayment.client_payment_id == key))


async def release_share(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, claim: InsuranceClaim, reason: str) -> None:
    """Take the insurer's share off the sale again: the amount is owed by the customer until it is recorded otherwise."""
    from app.modules.sales.schemas import OrderPaymentReverse
    from app.modules.sales.service.order_payment import reverse_payment
    if claim.order_payment_id is None:
        return
    payment_id, claim.order_payment_id = claim.order_payment_id, None
    await reverse_payment(db, tenant_id, user_id, None, payment_id, OrderPaymentReverse(reason=reason), commit=False, from_claim=True)


def _fill(claim: InsuranceClaim, order_items, split: Split) -> None:
    percents = {x.percent for x in split.lines}
    even = len(percents) == 1 and not split.sale_capped and not any(x.capped for x in split.lines)
    overall = percents.pop() if even else split.insurer * 100 / split.gross if split.gross else ZERO
    claim.sale_total, claim.claimed_amount, claim.copay_amount = split.gross, split.insurer, split.patient
    claim.coverage_percent = overall.quantize(Decimal("0.01"))
    claim.items = [InsuranceClaimItem(order_item_id=item.id, product_name=x.line.name[:255], quantity=x.line.quantity, coverage_percent=x.percent,
                                      insurer_amount=x.insurer, patient_amount=x.patient) for item, x in zip(order_items, split.lines, strict=True)]


async def open_claim(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, order, order_items, split: Split) -> InsuranceClaim | None:
    """The claim of a sale just completed, with the insurer's share taken off what the customer owes. Joins the sale's transaction.
    Nothing covered means no claim: the customer pays 100%."""
    from app.modules.insurance.service import _audit, _next_reference
    from app.modules.sales.service.order import _business_day
    if split.insurer <= 0:
        return None
    await db.flush()
    card = await db.get(InsuranceCard, order.insurance_card_id)
    sold_at = order.ordered_at or datetime.now(UTC)
    day = await _business_day(db, tenant_id, sold_at)
    claim = InsuranceClaim(
        tenant_id=tenant_id, reference=await _next_reference(db, tenant_id, InsuranceClaim, "CLM"), status="Pending", provider_id=card.provider_id,
        plan_id=card.plan_id, card_id=card.id, customer_id=order.customer_id, order_id=order.id, branch_id=order.branch_id, member_number=card.member_number,
        rejected_amount=ZERO, paid_amount=ZERO, returned_amount=ZERO, claim_date=day, due_date=day + timedelta(days=card.provider.payment_terms_days), created_by=user_id)
    _fill(claim, order_items, split)
    db.add(claim)
    await db.flush()
    await record_share(db, tenant_id, user_id, claim, split.insurer, sold_at)
    await _audit(db, tenant_id, user_id, None, "insurance.claim_create", "insurance_claim", claim.id,
                 f"Claim {claim.reference} of {split.insurer} to {card.provider.name} for sale {order.order_number}",
                 {"order_id": str(order.id), "claimed": str(split.insurer), "copay": str(split.patient)})
    return claim


# ── The sale changes afterwards ──────────────────────────────────────────────

async def claim_of(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> InsuranceClaim | None:
    return (await db.execute(select(InsuranceClaim).where(InsuranceClaim.tenant_id == tenant_id, InsuranceClaim.order_id == order_id)
                             .execution_options(populate_existing=True))).scalars().unique().one_or_none()


async def claim_to_correct(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> InsuranceClaim | None:
    """The claim a correction will rewrite. None when there is nothing to rewrite; refused once the insurer has answered."""
    claim = await claim_of(db, tenant_id, order_id)
    if claim is not None and claim.returned_amount:
        raise ConflictError(f"Goods of claim {claim.reference} were already returned. Record another return instead of correcting the sale.")
    if claim is None or claim.status in ("Rejected", "Cancelled"):
        return None
    if claim.status not in ("Pending", "Submitted"):
        raise ConflictError(f"The insurer has already answered claim {claim.reference}. Record a return instead of correcting the sale.")
    card = await db.get(InsuranceCard, claim.card_id) if claim.card_id else None
    if card is None or card.provider_id != claim.provider_id:
        raise ConflictError(f"The card of claim {claim.reference} has changed insurer since the sale. Void the sale and record it again.")
    return claim


async def correct_split(db: AsyncSession, tenant_id: uuid.UUID, claim: InsuranceClaim, items, grosses: list[Decimal], on: date, currency: str) -> Split:
    return await split_for(db, tenant_id, await db.get(InsuranceCard, claim.card_id), items, grosses, on, currency)


async def rewrite_claim(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, claim: InsuranceClaim, order, order_items, split: Split) -> None:
    """The corrected sale's claim (its share already released): new lines and amounts, to be sent again."""
    _fill(claim, order_items, split)
    claim.submitted_at = None
    if split.insurer <= 0:
        claim.status, claim.rejection_reason = "Cancelled", "Nothing is covered after the sale was corrected"
        await db.flush()
        return
    claim.status = "Pending"
    await db.flush()
    await record_share(db, tenant_id, user_id, claim, split.insurer, order.ordered_at)


async def on_sale_voided(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> None:
    """A voided sale cancels its claim (the void reverses every payment itself, the insurer's share included), unless the insurer
    has already paid some of it."""
    claim = await claim_of(db, tenant_id, order_id)
    if claim is None:
        return
    if claim.paid_amount:
        raise ValidationError(f"{claim.provider.name} has already paid part of claim {claim.reference}. Undo that payment in Insurance › Claims before voiding the sale.")
    if claim.returned_amount:
        raise ValidationError(f"Goods of claim {claim.reference} were already returned, so the sale can't be voided. Record a return for the rest.")
    claim.order_payment_id = None
    if claim.status != "Rejected":
        claim.status = "Cancelled"


async def take_return(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID | None, return_items, currency: str) -> Decimal:
    """Take returned goods off the sale's claim. Returns the insurer's part of the refund (0 without insurance): it reduces what the
    insurer owes and is never paid out to the customer."""
    claim = await claim_of(db, tenant_id, order_id) if order_id else None
    if claim is None or claim.status in ("Rejected", "Cancelled"):
        return ZERO
    unit = Decimal(1).scaleb(-places_for(currency))
    claimed, paid = Decimal(claim.claimed_amount), Decimal(claim.paid_amount)
    share = claimed if claim.approved_amount is None else Decimal(claim.approved_amount)
    taken = refunded = ZERO
    lines = {i.order_item_id: i for i in claim.items if i.order_item_id}
    for returned in return_items:
        refund = Decimal(str(returned.line_refund))
        if not claim.items:  # an older claim without lines: every item is covered at the claim's overall share
            left = Decimal(claim.sale_total) - refunded
            refund = min(refund, left)
            taken += claimed - taken if refund == left else min((claimed * refund / Decimal(claim.sale_total)).quantize(unit), claimed - taken)
            refunded += refund
            continue
        line = lines.get(returned.order_item_id)
        if line is None:
            raise ValidationError("This sale has an insurance claim. Choose each returned item from the sale's own lines.")
        gross = Decimal(line.insurer_amount) + Decimal(line.patient_amount)
        if gross <= 0 or refund <= 0:
            continue
        refund = min(refund, gross)
        part = Decimal(line.insurer_amount) if refund == gross else min((Decimal(line.insurer_amount) * refund / gross).quantize(unit), Decimal(line.insurer_amount))
        line.insurer_amount = Decimal(line.insurer_amount) - part
        line.patient_amount = Decimal(line.patient_amount) - (refund - part)
        line.quantity = max(Decimal(line.quantity) - Decimal(str(returned.quantity)), ZERO)
        taken += part
        refunded += refund
    if claimed <= 0:
        return ZERO
    # A partly accepted claim: the insurer covers less than the lines say, so only its real part comes back to it.
    insurers = share if taken >= claimed else min((taken * share / claimed).quantize(unit), share)
    if share - insurers < paid:
        raise ConflictError(f"{claim.provider.name} has already paid claim {claim.reference}. Undo that payment in Insurance › Claims before taking the return.")
    claim.sale_total = Decimal(claim.sale_total) - refunded
    claim.claimed_amount = claimed - taken
    claim.copay_amount = Decimal(claim.sale_total) - Decimal(claim.claimed_amount)
    claim.returned_amount = Decimal(claim.returned_amount) + insurers
    left = share - insurers
    if claim.approved_amount is not None:
        claim.approved_amount, claim.rejected_amount = left, Decimal(claim.claimed_amount) - left
    if left <= 0:
        claim.status, claim.rejection_reason = "Cancelled", claim.rejection_reason or "All insured goods were returned"
    elif paid and left == paid:
        claim.status = "Paid"
    await db.flush()
    return insurers
