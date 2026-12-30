"""A claim's life after the sale: sent to the insurer, answered, paid. Every step is checked, posted and audited together."""
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.pharmacy.models import InsuranceClaim
from app.modules.pharmacy.repository import InsuranceRepository
from app.modules.pharmacy.schemas import ClaimDecision, ClaimPayment, InsuranceClaimUpdate
from app.modules.pharmacy.service.checkout import record_share, release_share

# What can be done with a claim in each state. Rejected and cancelled claims are final: the customer owes that part.
ACTIONS: dict[str, tuple[str, ...]] = {
    "draft": ("submit", "cancel"),
    "submitted": ("approve", "partially_approve", "reject", "cancel"),
    "approved": ("pay", "partially_approve", "reject"),
    "partially_approved": ("pay", "reject"),
    "paid": ("reverse_payment",),
    "rejected": (),
    "cancelled": (),
}
_DECISION_ACTION = {"approved": "approve", "partially_approved": "partially_approve", "rejected": "reject", "cancelled": "cancel"}
_METHODS = {"bank": ("1010", "Bank"), "mobile": ("1020", "Mobile Money"), "cash": ("1000", "Cash")}
DEBT_DAYS = 14  # to pay a part the insurer refused, unless another date is given


async def _locked(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID, action: str | None) -> InsuranceClaim:
    """The claim as it is now, with the business's money writes locked so two people can't answer it at once."""
    from app.modules.sales.repository import OrderRepository
    await OrderRepository(db).lock_financial_writes(tenant_id)
    claim = await InsuranceRepository(db).get_claim(tenant_id, claim_id)
    if claim is None:
        raise NotFoundError("Insurance claim not found")
    if action is not None and action not in ACTIONS[claim.status]:
        raise ConflictError(f"Claim {claim.claim_number} is {claim.status.replace('_', ' ')}, so this can't be done any more. Refresh to see its current state.")
    return claim


def _set_status(claim: InsuranceClaim, status: str) -> None:
    claim.status = status
    for item in claim.items:
        item.status = status


async def _save(db: AsyncSession, tenant_id: uuid.UUID, claim: InsuranceClaim, actor, action: str, summary: str, changes: dict) -> InsuranceClaim:
    await db.flush()
    await record_audit(db, tenant_id=tenant_id, actor_user_id=actor.id, actor_name=actor.full_name, action=f"insurance_claim.{action}",
                       entity_type="insurance_claim", entity_id=str(claim.id), summary=summary, changes=changes)
    await db.commit()
    return await InsuranceRepository(db).get_claim(tenant_id, claim.id)


async def submit_claim(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID, actor) -> InsuranceClaim:
    claim = await _locked(db, tenant_id, claim_id, "submit")
    _set_status(claim, "submitted")
    claim.submitted_at = datetime.now(UTC)
    return await _save(db, tenant_id, claim, actor, "submit", f"Claim {claim.claim_number} sent to the insurer", {"insurer_amount": str(claim.insurer_amount)})


async def decide_claim(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID, data: ClaimDecision, actor) -> InsuranceClaim:
    """The insurer's answer. Whatever it does not cover becomes the customer's debt on the sale."""
    from app.modules.sales.models.order import Order
    from app.modules.sales.service.order import _business_day
    claim = await _locked(db, tenant_id, claim_id, _DECISION_ACTION[data.decision])
    before, share_before = claim.status, claim.share
    reason = (data.reason or "").strip()
    if data.decision != "approved" and len(reason) < 3:
        raise ValidationError("Give the reason", field_errors={"reason": ["Say why the insurer does not cover all of this claim"]})
    if data.decision == "partially_approved" and (data.approved_amount is None or data.approved_amount >= share_before):
        raise ValidationError("Check the approved amount",
                              field_errors={"approved_amount": [f"Enter an amount above 0 and below {share_before:,.2f}. Use Approve or Reject for all or nothing."]})
    if data.decision == "approved":
        claim.approved_amount = share_before
    else:
        share = data.approved_amount if data.decision == "partially_approved" else Decimal(0)
        claim.approved_amount = share
        await release_share(db, tenant_id, actor.id, claim, f"Claim {claim.claim_number} {data.decision.replace('_', ' ')}: {reason}")
        kept = share + Decimal(claim.returned_amount or 0)  # goods returned earlier were already settled with the insurer
        if kept > 0:
            await record_share(db, tenant_id, actor.id, claim, kept)
        order = await db.get(Order, claim.order_id)
        if order.due_date is None and Decimal(str(order.amount_paid)) < Decimal(str(order.total)):
            today = await _business_day(db, tenant_id, datetime.now(UTC))
            order.due_date = data.patient_due_date or today + timedelta(days=DEBT_DAYS)
        claim.rejection_reason = reason
    _set_status(claim, data.decision)
    if data.decision in ("approved", "partially_approved"):
        claim.approved_at = datetime.now(UTC)
    return await _save(db, tenant_id, claim, actor, _DECISION_ACTION[data.decision], f"Claim {claim.claim_number}: {data.decision.replace('_', ' ')}",
                       {"status": {"from": before, "to": claim.status}, "insurer_share": {"from": str(share_before), "to": str(claim.share)}, "reason": reason or None})


async def pay_claim(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID, data: ClaimPayment, actor) -> InsuranceClaim:
    """The insurer's money arrived: Dr Bank / Mobile Money / Cash, Cr Insurance Receivable."""
    from app.modules.accounting.repository import TransactionRepository
    from app.modules.accounting.service.transaction import post_journal
    from app.modules.sales.service.order import _business_day
    claim = await _locked(db, tenant_id, claim_id, "pay")
    if data.amount != claim.share:
        raise ValidationError("Check the amount", field_errors={"amount": [
            f"The insurer owes {claim.share:,.2f} on this claim. If it paid less, record a partial approval first, then the payment."]})
    if data.method != "cash" and not (data.reference or "").strip():
        raise ValidationError("Enter the payment reference", field_errors={"reference": ["Enter the bank or mobile money reference"]})
    today = await _business_day(db, tenant_id, datetime.now(UTC))
    sold = await _business_day(db, tenant_id, claim.order.ordered_at)
    if data.paid_on > today or data.paid_on < sold:
        raise ValidationError("Check the payment date", field_errors={"paid_on": [f"Choose a date from the sale ({sold:%d %b %Y}) up to today"]})
    await TransactionRepository(db).assert_period_open(tenant_id, data.paid_on)
    code, label = _METHODS[data.method]
    journal = await post_journal(
        db, tenant_id, actor.id, type="insurance_payment", description=f"Insurance claim {claim.claim_number} paid", posting_date=data.paid_on,
        branch_id=claim.order.branch_id, order_id=claim.order_id,
        lines=[(code, label, "debit", data.amount, f"Insurer paid {claim.claim_number}"),
               ("1110", "Insurance Receivable", "credit", data.amount, f"Claim {claim.claim_number} settled")])
    claim.paid_amount, claim.paid_on, claim.payment_method = data.amount, data.paid_on, data.method
    claim.payment_reference, claim.payment_transaction_id = (data.reference or "").strip() or None, journal.id
    _set_status(claim, "paid")
    return await _save(db, tenant_id, claim, actor, "pay", f"Claim {claim.claim_number} paid by the insurer",
                       {"amount": str(data.amount), "paid_on": data.paid_on.isoformat(), "method": data.method, "reference": claim.payment_reference})


async def reverse_claim_payment(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID, reason: str, actor) -> InsuranceClaim:
    from app.modules.accounting.models.transaction import Transaction
    from app.modules.accounting.repository import TransactionRepository
    from app.modules.accounting.service.transaction import reverse_journal
    from app.modules.sales.service.order import _business_day
    claim = await _locked(db, tenant_id, claim_id, "reverse_payment")
    journal = await db.get(Transaction, claim.payment_transaction_id) if claim.payment_transaction_id else None
    if journal is None or journal.tenant_id != tenant_id:
        raise ConflictError("The payment's journal can't be found, so it can't be reversed here. Ask your accountant.")
    today: date = await _business_day(db, tenant_id, datetime.now(UTC))
    await TransactionRepository(db).assert_period_open(tenant_id, today)
    await reverse_journal(db, tenant_id, actor.id, journal, reason, posting_date=today)
    paid = {"amount": str(claim.paid_amount), "paid_on": claim.paid_on.isoformat() if claim.paid_on else None, "reference": claim.payment_reference}
    claim.paid_amount = claim.paid_on = claim.payment_method = claim.payment_reference = claim.payment_transaction_id = None
    _set_status(claim, "approved" if Decimal(claim.approved_amount) >= Decimal(claim.insurer_amount) else "partially_approved")
    return await _save(db, tenant_id, claim, actor, "reverse_payment", f"Insurer's payment of claim {claim.claim_number} reversed", {"reversed": paid, "reason": reason})


async def update_claim_notes(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID, data: InsuranceClaimUpdate, actor) -> InsuranceClaim:
    claim = await _locked(db, tenant_id, claim_id, None)
    before, claim.notes = claim.notes, (data.notes or "").strip() or None
    return await _save(db, tenant_id, claim, actor, "note", f"Notes of claim {claim.claim_number} changed", {"notes": {"from": before, "to": claim.notes}})
