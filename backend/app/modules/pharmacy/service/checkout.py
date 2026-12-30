"""Insurance at the sale: the split before it is charged, and the claim recorded in the sale's own transaction.

The sale itself is posted as for any customer. The insurer's share is then recorded as an "insurance" payment on it: it leaves the
customer's receivable (1100) for Insurance Receivable (1110) and waits there until the insurer pays the claim. It is never cash."""
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.inventory.models.product import Product
from app.modules.inventory.models.variant import ProductVariant
from app.modules.inventory.service.prices import places_for
from app.modules.pharmacy.models import (
    InsuranceClaim,
    InsuranceClaimItem,
    InsuranceCoverageRule,
    InsurancePatientCoverage,
)
from app.modules.pharmacy.repository import InsuranceRepository
from app.modules.pharmacy.service.calculator import SaleLine, Split, in_force, split_sale

FIELD = "insurance_coverage_id"
CORRECTABLE = ("draft", "submitted")


def _refuse(message: str) -> ValidationError:
    return ValidationError(message, field_errors={FIELD: [message]})


async def usable_coverage(db: AsyncSession, tenant_id: uuid.UUID, coverage_id: uuid.UUID, customer_id: uuid.UUID | None, on: date) -> InsurancePatientCoverage:
    """The membership a sale may be charged to: the customer's own, active and valid on the sale's day, like its plan and provider."""
    coverage = await InsuranceRepository(db).get_coverage(tenant_id, coverage_id)
    if coverage is None:
        raise _refuse("Choose one of the customer's insurance memberships.")
    if customer_id is None or coverage.customer_id != customer_id:
        raise _refuse("This insurance belongs to another customer. Choose the customer it belongs to, or sell without insurance.")
    if not in_force(coverage, on):
        raise _refuse("This insurance membership is inactive or not valid on the sale's date. Sell without insurance, or update the membership.")
    if not in_force(coverage.plan, on):
        raise _refuse(f"The plan {coverage.plan.name} is inactive or not valid on the sale's date. Sell without insurance, or choose another membership.")
    if not coverage.plan.provider.is_active:
        raise _refuse(f"{coverage.plan.provider.name} is inactive. Sell without insurance, or choose another membership.")
    return coverage


async def split_for(db: AsyncSession, tenant_id: uuid.UUID, coverage: InsurancePatientCoverage, items, grosses: list[Decimal], on: date, currency: str) -> Split:
    """The split of these sale lines (`items` carry product_id, variant_id, product_name, quantity) at what each costs the customer."""
    variant_ids = {i.variant_id for i in items if i.variant_id and not i.product_id}
    parents = dict((await db.execute(select(ProductVariant.id, ProductVariant.product_id).where(ProductVariant.id.in_(variant_ids)))).all()) if variant_ids else {}
    product_ids = {i.product_id or parents.get(i.variant_id) for i in items} - {None}
    categories = dict((await db.execute(select(Product.id, Product.category_id).where(
        Product.tenant_id == tenant_id, Product.id.in_(product_ids)))).all()) if product_ids else {}
    rules = (await db.execute(select(InsuranceCoverageRule).where(
        InsuranceCoverageRule.tenant_id == tenant_id, InsuranceCoverageRule.plan_id == coverage.plan_id, InsuranceCoverageRule.is_active.is_(True),
    ).order_by(InsuranceCoverageRule.created_at.desc(), InsuranceCoverageRule.id))).scalars().unique().all()
    lines = []
    for item, gross in zip(items, grosses, strict=True):
        product_id = item.product_id or parents.get(item.variant_id)
        lines.append(SaleLine(product_id=product_id, category_id=categories.get(product_id), name=item.product_name,
                              quantity=Decimal(str(getattr(item, "quantity", None) or 1)), gross=Decimal(str(gross))))
    return split_sale(coverage.plan, rules, lines, on, places_for(currency))


async def price_sale(db: AsyncSession, tenant_id: uuid.UUID, coverage_id: uuid.UUID, customer_id: uuid.UUID | None, items, grosses: list[Decimal],
                     on: date, currency: str, base_currency: str, expected: Decimal | None = None) -> Split:
    """The split a sale is charged with. `expected` is the insurer's share the till showed: another figure stops the sale."""
    if currency != base_currency:
        raise _refuse(f"Insurance sales are made in {base_currency}. Change the sale's currency, or sell without insurance.")
    coverage = await usable_coverage(db, tenant_id, coverage_id, customer_id, on)
    split = await split_for(db, tenant_id, coverage, items, grosses, on, currency)
    if expected is not None and abs(split.insurer - expected) > Decimal("0.01"):
        raise ConflictError(f"The insurer now covers {split.insurer:,.2f} of this sale, not {expected:,.2f}. Check the new amounts and complete the sale again.",
                            code="INSURANCE_CHANGED", field_errors={FIELD: ["The insurer's share changed. Check the new amounts."]})
    return split


def order_grosses(items) -> list[Decimal]:
    """What the customer pays per saved sale line, from its VAT snapshot."""
    return [Decimal(str(i.taxable_base or 0)) + Decimal(str(i.tax_amount or 0)) for i in items]


async def _next_number(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    last = await db.scalar(select(func.max(cast(func.substring(InsuranceClaim.claim_number, "^CLM-([0-9]+)$"), Integer))).where(InsuranceClaim.tenant_id == tenant_id))
    return f"CLM-{(last or 0) + 1:05d}"


def _claim_items(order_items, split: Split) -> list[InsuranceClaimItem]:
    return [InsuranceClaimItem(
        order_item_id=item.id, product_id=x.line.product_id, product_name_snapshot=x.line.name[:255], quantity=x.line.quantity,
        unit_price=Decimal(str(item.unit_price)), eligible_amount=x.line.gross if x.percent > 0 else Decimal(0), insurer_percent=x.percent,
        insurer_amount=x.insurer, patient_amount=x.patient, status="draft",
    ) for item, x in zip(order_items, split.lines, strict=True)]


async def record_share(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, claim: InsuranceClaim, amount: Decimal, paid_at: datetime | None = None) -> None:
    """Put the insurer's share on the sale as its "insurance" payment."""
    from app.modules.sales.models.order_payment import OrderPayment
    from app.modules.sales.schemas import OrderPaymentCreate
    from app.modules.sales.service.order_payment import record_payment
    key = f"claim:{uuid.uuid4()}"
    await record_payment(db, tenant_id, user_id, None, claim.order_id, OrderPaymentCreate(
        amount=float(amount), payment_method="insurance", reference_number=claim.claim_number, paid_at=paid_at, client_payment_id=key), commit=False, from_claim=True)
    claim.order_payment_id = await db.scalar(select(OrderPayment.id).where(OrderPayment.tenant_id == tenant_id, OrderPayment.client_payment_id == key))


async def release_share(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, claim: InsuranceClaim, reason: str) -> None:
    """Take the insurer's share off the sale again: the amount is owed by the customer until it is recorded otherwise."""
    from app.modules.sales.schemas import OrderPaymentReverse
    from app.modules.sales.service.order_payment import reverse_payment
    if claim.order_payment_id is None:
        return
    await reverse_payment(db, tenant_id, user_id, None, claim.order_payment_id, OrderPaymentReverse(reason=reason), commit=False, from_claim=True)
    claim.order_payment_id = None


async def open_claim(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID | None, order, order_items, split: Split) -> InsuranceClaim | None:
    """The claim of a sale just completed, with the insurer's share taken off what the customer owes. Joins the sale's transaction.
    Nothing covered means no claim: the customer pays 100%."""
    if split.insurer <= 0:
        return None
    await db.flush()
    claim = InsuranceClaim(
        tenant_id=tenant_id, order_id=order.id, patient_coverage_id=order.insurance_coverage_id, claim_number=await _next_number(db, tenant_id), status="draft",
        gross_amount=split.gross, eligible_amount=split.eligible, insurer_amount=split.insurer, patient_amount=split.patient, returned_amount=Decimal(0),
        items=_claim_items(order_items, split))
    db.add(claim)
    await db.flush()
    await record_share(db, tenant_id, user_id, claim, split.insurer, order.ordered_at or datetime.now(UTC))
    await record_audit(db, tenant_id=tenant_id, actor_user_id=user_id, actor_name=None, action="insurance_claim.create", entity_type="insurance_claim",
                       entity_id=str(claim.id), summary=f"Insurance claim {claim.claim_number} opened for sale {order.order_number}",
                       changes={"insurer_amount": str(split.insurer), "patient_amount": str(split.patient)})
    return claim


# ── The sale changes afterwards ──────────────────────────────────────────────

async def claim_of(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> InsuranceClaim | None:
    return (await db.execute(select(InsuranceClaim).where(InsuranceClaim.tenant_id == tenant_id, InsuranceClaim.order_id == order_id)
                             .execution_options(populate_existing=True))).scalars().unique().one_or_none()


async def claim_to_correct(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> InsuranceClaim | None:
    """The claim a correction will rewrite. None when there is nothing to rewrite; refused once the insurer has answered."""
    claim = await claim_of(db, tenant_id, order_id)
    if claim is not None and claim.returned_amount:
        raise ConflictError(f"Goods of claim {claim.claim_number} were already returned. Record another return instead of correcting the sale.")
    if claim is None or claim.status in ("rejected", "cancelled"):
        return None
    if claim.status not in CORRECTABLE:
        raise ConflictError(f"The insurer has already answered claim {claim.claim_number} ({claim.status.replace('_', ' ')}). Record a return instead of correcting the sale.")
    return claim


async def rewrite_claim(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, claim: InsuranceClaim, order, order_items, split: Split) -> None:
    """The corrected sale's claim (its share already released): new lines and amounts, back to draft."""
    claim.gross_amount, claim.eligible_amount, claim.insurer_amount, claim.patient_amount = split.gross, split.eligible, split.insurer, split.patient
    claim.items = _claim_items(order_items, split)
    claim.submitted_at = None
    if split.insurer <= 0:
        claim.status, claim.rejection_reason = "cancelled", "Nothing is covered after the sale was corrected"
        await db.flush()
        return
    claim.status = "draft"
    await db.flush()
    await record_share(db, tenant_id, user_id, claim, split.insurer, order.ordered_at)


async def check_voidable(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> InsuranceClaim | None:
    claim = await claim_of(db, tenant_id, order_id)
    if claim is None:
        return None
    if claim.status == "paid":
        raise ConflictError(f"The insurer has paid claim {claim.claim_number}. Reverse that payment in Pharmacy › Insurance claims before voiding the sale.")
    if claim.returned_amount:
        raise ConflictError(f"Goods of claim {claim.claim_number} were already returned, so the sale can't be voided. Record a return for the rest.")
    return claim


def cancel_with_sale(claim: InsuranceClaim, reason: str) -> None:
    """The sale is voided (it reverses every payment itself, the insurer's share included)."""
    if claim.status not in ("rejected", "cancelled"):
        claim.status, claim.rejection_reason = "cancelled", f"Sale voided: {reason}"
        for item in claim.items:
            item.status = "cancelled"
    claim.order_payment_id = None


async def take_return(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID | None, return_items, currency: str) -> Decimal:
    """Take returned goods off the sale's claim. Returns the insurer's part of the refund (0 without insurance): it reduces what the
    insurer owes and is never paid out to the customer."""
    claim = await claim_of(db, tenant_id, order_id) if order_id else None
    if claim is None or claim.status in ("rejected", "cancelled"):
        return Decimal(0)
    if claim.status == "paid":
        raise ConflictError(f"The insurer has paid claim {claim.claim_number}. Reverse that payment in Pharmacy › Insurance claims before taking the return.")
    unit = Decimal(1).scaleb(-places_for(currency))
    lines = {i.order_item_id: i for i in claim.items if i.order_item_id}
    share_before, claimed_before = claim.share, Decimal(claim.insurer_amount)
    taken = Decimal(0)
    for returned in return_items:
        line = lines.get(returned.order_item_id)
        if line is None:
            raise ValidationError("This sale has an insurance claim. Choose each returned item from the sale's own lines.")
        refund = Decimal(str(returned.line_refund))
        gross = Decimal(line.insurer_amount) + Decimal(line.patient_amount)
        if gross <= 0 or refund <= 0:
            continue
        refund = min(refund, gross)
        part = Decimal(line.insurer_amount) if refund == gross else min((Decimal(line.insurer_amount) * refund / gross).quantize(unit), Decimal(line.insurer_amount))
        line.insurer_amount = Decimal(line.insurer_amount) - part
        line.patient_amount = Decimal(line.patient_amount) - (refund - part)
        line.eligible_amount = max(Decimal(line.eligible_amount) - refund, Decimal(0))
        line.quantity = max(Decimal(line.quantity) - Decimal(str(returned.quantity)), Decimal(0))
        taken += part
        claim.gross_amount = Decimal(claim.gross_amount) - refund
        claim.patient_amount = Decimal(claim.patient_amount) - (refund - part)
    claim.insurer_amount = claimed_before - taken
    claim.eligible_amount = sum((Decimal(i.eligible_amount) for i in claim.items), Decimal(0))
    if claimed_before <= 0:
        return Decimal(0)
    # A partly approved claim: the insurer covers less than the lines say, so only its real part comes back to it.
    insurers = share_before if claim.insurer_amount <= 0 else min((taken * share_before / claimed_before).quantize(unit), share_before)
    if claim.approved_amount is not None:
        claim.approved_amount = share_before - insurers
    claim.returned_amount = Decimal(claim.returned_amount or 0) + insurers
    if claim.share <= 0:
        claim.status, claim.rejection_reason = "cancelled", "All insured goods were returned"
    await db.flush()
    return insurers
