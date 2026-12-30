import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.pharmacy.models import (
    InsuranceClaim,
    InsuranceCoverageRule,
    InsurancePatientCoverage,
    InsurancePlan,
    InsuranceProvider,
)
from app.modules.pharmacy.repository import InsuranceRepository
from app.modules.pharmacy.schemas import (
    InsuranceClaimItemRead,
    InsuranceClaimRead,
    InsuranceCoverageRuleCreate,
    InsuranceCoverageRuleRead,
    InsuranceCoverageRuleUpdate,
    InsuranceOverviewRead,
    InsurancePatientCoverageCreate,
    InsurancePatientCoverageRead,
    InsurancePatientCoverageUpdate,
    InsurancePlanCreate,
    InsurancePlanRead,
    InsurancePlanUpdate,
    InsurancePreviewIn,
    InsurancePreviewLineRead,
    InsurancePreviewRead,
    InsuranceProviderCreate,
    InsuranceProviderRead,
    InsuranceProviderUpdate,
    ProviderBalance,
)


def _range_error() -> ValidationError:
    return ValidationError(
        "The coverage dates are not valid",
        field_errors={"valid_until": ["The end date must be on or after the start date"]},
    )


def _check_range(start: date | None, end: date | None) -> None:
    if start and end and end < start:
        raise _range_error()


def _provider_read(obj: InsuranceProvider, plan_count: int = 0) -> InsuranceProviderRead:
    result = InsuranceProviderRead.model_validate(obj)
    result.plan_count = plan_count
    return result


def _plan_read(obj: InsurancePlan, member_count: int = 0, rule_count: int = 0) -> InsurancePlanRead:
    return InsurancePlanRead(
        id=obj.id,
        tenant_id=obj.tenant_id,
        provider_id=obj.provider_id,
        provider_name=obj.provider.name,
        name=obj.name,
        code=obj.code,
        default_insurer_percent=obj.default_insurer_percent,
        maximum_insurer_amount=obj.maximum_insurer_amount,
        valid_from=obj.valid_from,
        valid_until=obj.valid_until,
        notes=obj.notes,
        is_active=obj.is_active,
        created_at=obj.created_at,
        member_count=member_count,
        rule_count=rule_count,
        updated_at=obj.updated_at,
    )


def _unusable(obj: InsurancePatientCoverage, today: date) -> str | None:
    """Why a membership can't pay for a sale today, in the words the till shows."""
    plan, provider = obj.plan, obj.plan.provider
    for label, active, start, end in ((None, obj.is_active, obj.valid_from, obj.valid_until), (f"Plan {plan.name}", plan.is_active, plan.valid_from, plan.valid_until),
                                      (provider.name, provider.is_active, None, None)):
        prefix = f"{label}: " if label else ""
        if not active:
            return f"{prefix}Inactive"
        if start and today < start:
            return f"{prefix}Starts on {start:%d %b %Y}"
        if end and today > end:
            return f"{prefix}Expired on {end:%d %b %Y}"
    return None


def _coverage_read(obj: InsurancePatientCoverage, today: date) -> InsurancePatientCoverageRead:
    return InsurancePatientCoverageRead(
        id=obj.id,
        tenant_id=obj.tenant_id,
        customer_id=obj.customer_id,
        customer_name=obj.customer.name,
        plan_id=obj.plan_id,
        plan_name=obj.plan.name,
        provider_name=obj.plan.provider.name,
        member_number=obj.member_number,
        insurance_type=obj.insurance_type,
        unusable_reason=_unusable(obj, today),
        default_insurer_percent=obj.plan.default_insurer_percent,
        policy_number=obj.policy_number,
        relationship_to_member=obj.relationship_to_member,
        valid_from=obj.valid_from,
        valid_until=obj.valid_until,
        notes=obj.notes,
        is_primary=obj.is_primary,
        is_active=obj.is_active,
        created_at=obj.created_at,
        updated_at=obj.updated_at,
    )


def _rule_read(obj: InsuranceCoverageRule) -> InsuranceCoverageRuleRead:
    scope = "Product" if obj.product_id else "Category" if obj.category_id else "All products"
    return InsuranceCoverageRuleRead(
        id=obj.id,
        tenant_id=obj.tenant_id,
        plan_id=obj.plan_id,
        plan_name=obj.plan.name,
        provider_name=obj.plan.provider.name,
        product_id=obj.product_id,
        product_name=obj.product.name if obj.product else None,
        category_id=obj.category_id,
        category_name=obj.category.name if obj.category else None,
        scope=scope,
        insurer_percent=obj.insurer_percent,
        maximum_insurer_amount=obj.maximum_insurer_amount,
        valid_from=obj.valid_from,
        valid_until=obj.valid_until,
        notes=obj.notes,
        is_active=obj.is_active,
        created_at=obj.created_at,
        updated_at=obj.updated_at,
    )


def _claim_read(obj: InsuranceClaim, with_items: bool = True) -> InsuranceClaimRead:
    from app.modules.pharmacy.service.claims import ACTIONS
    return InsuranceClaimRead(
        id=obj.id,
        tenant_id=obj.tenant_id,
        order_id=obj.order_id,
        order_number=obj.order.order_number,
        patient_coverage_id=obj.patient_coverage_id,
        customer_id=obj.patient_coverage.customer_id,
        patient_name=obj.patient_coverage.customer.name,
        member_number=obj.patient_coverage.member_number,
        plan_name=obj.patient_coverage.plan.name,
        provider_name=obj.patient_coverage.plan.provider.name,
        sold_at=obj.order.ordered_at,
        claim_number=obj.claim_number,
        status=obj.status,
        gross_amount=obj.gross_amount,
        eligible_amount=obj.eligible_amount,
        insurer_amount=obj.insurer_amount,
        patient_amount=obj.patient_amount,
        share=obj.share,
        approved_amount=obj.approved_amount,
        returned_amount=obj.returned_amount,
        paid_amount=obj.paid_amount,
        paid_on=obj.paid_on,
        payment_method=obj.payment_method,
        payment_reference=obj.payment_reference,
        actions=list(ACTIONS[obj.status]),
        rejection_reason=obj.rejection_reason,
        submitted_at=obj.submitted_at,
        approved_at=obj.approved_at,
        notes=obj.notes,
        items=[InsuranceClaimItemRead.model_validate(item) for item in obj.items] if with_items else [],
        created_at=obj.created_at,
        updated_at=obj.updated_at,
    )


async def _audit(db: AsyncSession, tenant_id: uuid.UUID, actor, action: str, entity: str, obj, summary: str, changes: dict | None = None) -> None:
    if actor is not None:
        await record_audit(db, tenant_id=tenant_id, actor_user_id=actor.id, actor_name=actor.full_name, action=f"{entity}.{action}", entity_type=entity,
                           entity_id=str(obj.id), summary=summary, changes=changes)


def _apply(obj, changes: dict) -> dict:
    """Set the changed fields and say what changed, for the audit log."""
    diff = {}
    for name, value in changes.items():
        before = getattr(obj, name)
        if before != value:
            diff[name] = {"from": None if before is None else str(before), "to": None if value is None else str(value)}
            setattr(obj, name, value)
    return diff


def _field_error(cls, field: str, message: str):
    return cls(message, field_errors={field: [message]})


async def _open_provider(db: AsyncSession, tenant_id: uuid.UUID, provider_id: uuid.UUID) -> InsuranceProvider:
    provider = await InsuranceRepository(db).get_provider(tenant_id, provider_id)
    if provider is None:
        raise _field_error(NotFoundError, "provider_id", "Insurance provider not found")
    if not provider.is_active:
        raise _field_error(ValidationError, "provider_id", f"{provider.name} is inactive. Reactivate the provider first, or choose another one.")
    return provider


async def _open_plan(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID, field: str = "plan_id") -> InsurancePlan:
    """A plan new memberships and rules may be attached to: active, not expired, from an active provider."""
    plan = await InsuranceRepository(db).get_plan(tenant_id, plan_id)
    if plan is None:
        raise _field_error(NotFoundError, field, "Insurance plan not found")
    if not plan.is_active or not plan.provider.is_active:
        raise _field_error(ValidationError, field, f"{plan.name if not plan.is_active else plan.provider.name} is inactive. Reactivate it first, or choose another plan.")
    if plan.valid_until and plan.valid_until < await _today(db, tenant_id):
        raise _field_error(ValidationError, field, f"{plan.name} expired on {plan.valid_until:%d %b %Y}. Extend the plan first, or choose another one.")
    return plan


async def _refuse_overlap(db: AsyncSession, tenant_id: uuid.UUID, rule) -> None:
    """Two active rules for the same plan and scope on the same day would leave the percentage to chance."""
    if not rule.is_active:
        return
    for other in await InsuranceRepository(db).rules_of_scope(tenant_id, rule.plan_id, rule.product_id, rule.category_id, rule.id):
        if (rule.valid_until or date.max) >= (other.valid_from or date.min) and (other.valid_until or date.max) >= (rule.valid_from or date.min):
            field = "product_id" if rule.product_id else "category_id" if rule.category_id else "plan_id"
            raise _field_error(ConflictError, field, "This plan already has an active rule for the same items on these dates. Edit that rule, or choose dates that don't overlap.")


async def list_providers(db: AsyncSession, tenant_id: uuid.UUID, offset: int, limit: int, search: str | None, active: bool | None) -> list[InsuranceProviderRead]:
    repo = InsuranceRepository(db)
    rows = await repo.list_providers(tenant_id, offset, limit, search, active)
    counts = await repo.provider_plan_counts(tenant_id, [row.id for row in rows])
    return [_provider_read(row, counts.get(row.id, 0)) for row in rows]


async def count_providers(db: AsyncSession, tenant_id: uuid.UUID, search: str | None, active: bool | None) -> int:
    return await InsuranceRepository(db).count_providers(tenant_id, search, active)


async def create_provider(db: AsyncSession, tenant_id: uuid.UUID, data: InsuranceProviderCreate, actor=None) -> InsuranceProviderRead:
    repo = InsuranceRepository(db)
    obj = InsuranceProvider(tenant_id=tenant_id, **data.model_dump())
    obj.code = obj.code.strip().upper()
    obj.name = obj.name.strip()
    await repo.save(obj)
    await _audit(db, tenant_id, actor, "create", "insurance_provider", obj, f"Insurance provider {obj.name} added")
    await db.commit()
    return _provider_read(obj)


async def update_provider(db: AsyncSession, tenant_id: uuid.UUID, provider_id: uuid.UUID, data: InsuranceProviderUpdate, actor=None) -> InsuranceProviderRead:
    repo = InsuranceRepository(db)
    obj = await repo.get_provider(tenant_id, provider_id)
    if obj is None:
        raise NotFoundError("Insurance provider not found")
    changes = _apply(obj, {field: value.strip().upper() if field == "code" else value.strip() if field == "name" else value
                           for field, value in data.model_dump(exclude_unset=True).items()})
    await repo.save(obj)
    await _audit(db, tenant_id, actor, "update", "insurance_provider", obj, f"Insurance provider {obj.name} changed", changes)
    await db.commit()
    await db.refresh(obj)
    return _provider_read(obj, (await repo.provider_plan_counts(tenant_id, [obj.id])).get(obj.id, 0))


async def list_plans(db: AsyncSession, tenant_id: uuid.UUID, offset: int, limit: int, search: str | None, active: bool | None) -> list[InsurancePlanRead]:
    repo = InsuranceRepository(db)
    rows = await repo.list_plans(tenant_id, offset, limit, search, active)
    member_counts, rule_counts = await repo.plan_record_counts(tenant_id, [row.id for row in rows])
    return [_plan_read(row, member_counts.get(row.id, 0), rule_counts.get(row.id, 0)) for row in rows]


async def count_plans(db: AsyncSession, tenant_id: uuid.UUID, search: str | None, active: bool | None) -> int:
    return await InsuranceRepository(db).count_plans(tenant_id, search, active)


async def create_plan(db: AsyncSession, tenant_id: uuid.UUID, data: InsurancePlanCreate, actor=None) -> InsurancePlanRead:
    repo = InsuranceRepository(db)
    await _open_provider(db, tenant_id, data.provider_id)
    _check_range(data.valid_from, data.valid_until)
    obj = InsurancePlan(tenant_id=tenant_id, **data.model_dump())
    obj.code = obj.code.strip().upper()
    obj.name = obj.name.strip()
    await repo.save(obj)
    await _audit(db, tenant_id, actor, "create", "insurance_plan", obj, f"Insurance plan {obj.name} added")
    await db.commit()
    stored = await repo.get_plan(tenant_id, obj.id)
    if stored is None:
        raise NotFoundError("Insurance plan could not be loaded after creation")
    return _plan_read(stored)


async def update_plan(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID, data: InsurancePlanUpdate, actor=None) -> InsurancePlanRead:
    repo = InsuranceRepository(db)
    obj = await repo.get_plan(tenant_id, plan_id)
    if obj is None:
        raise NotFoundError("Insurance plan not found")
    changes = data.model_dump(exclude_unset=True)
    if "provider_id" in changes and changes["provider_id"] != obj.provider_id:
        await _open_provider(db, tenant_id, changes["provider_id"])
    start = changes.get("valid_from", obj.valid_from)
    end = changes.get("valid_until", obj.valid_until)
    _check_range(start, end)
    diff = _apply(obj, {field: value.strip().upper() if field == "code" else value.strip() if field == "name" else value for field, value in changes.items()})
    await repo.save(obj)
    await _audit(db, tenant_id, actor, "update", "insurance_plan", obj, f"Insurance plan {obj.name} changed", diff)
    await db.commit()
    await db.refresh(obj)
    members, rules = await repo.plan_record_counts(tenant_id, [obj.id])
    return _plan_read(obj, members.get(obj.id, 0), rules.get(obj.id, 0))


async def list_coverages(db: AsyncSession, tenant_id: uuid.UUID, offset: int, limit: int, search: str | None, active: bool | None,
                         customer_id: uuid.UUID | None = None) -> list[InsurancePatientCoverageRead]:
    today = await _today(db, tenant_id)
    return [_coverage_read(row, today) for row in await InsuranceRepository(db).list_coverages(tenant_id, offset, limit, search, active, customer_id)]


async def count_coverages(db: AsyncSession, tenant_id: uuid.UUID, search: str | None, active: bool | None, customer_id: uuid.UUID | None = None) -> int:
    return await InsuranceRepository(db).count_coverages(tenant_id, search, active, customer_id)


async def _refuse_known_card(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID, member_number: str, field: str, exclude: uuid.UUID | None = None) -> None:
    stmt = select(InsurancePatientCoverage.id).where(InsurancePatientCoverage.tenant_id == tenant_id, InsurancePatientCoverage.plan_id == plan_id,
                                                     InsurancePatientCoverage.member_number == member_number)
    if exclude is not None:
        stmt = stmt.where(InsurancePatientCoverage.id != exclude)
    if (await db.execute(stmt.limit(1))).first():
        raise _field_error(ConflictError, field, "This card number is already recorded for this plan. Check the number, or edit the existing membership.")


async def create_coverage(db: AsyncSession, tenant_id: uuid.UUID, data: InsurancePatientCoverageCreate, actor=None, commit: bool = True,
                          field_prefix: str = "") -> InsurancePatientCoverageRead:
    """Record a customer's insurance card. commit=False joins the caller's transaction (a customer created together with their card)."""
    repo = InsuranceRepository(db)
    customer = await repo.get_customer(tenant_id, data.customer_id)
    if customer is None:
        raise _field_error(NotFoundError, "customer_id", "Customer not found")
    await _open_plan(db, tenant_id, data.plan_id, f"{field_prefix}plan_id")
    _check_range(data.valid_from, data.valid_until)
    number = data.member_number.strip()
    if not number:
        raise _field_error(ValidationError, f"{field_prefix}member_number", "Enter the insurance card number")
    await _refuse_known_card(db, tenant_id, data.plan_id, number, f"{field_prefix}member_number")
    if data.is_primary:
        await repo.clear_other_primary_coverages(tenant_id, data.customer_id)
    obj = InsurancePatientCoverage(tenant_id=tenant_id, **{**data.model_dump(), "member_number": number})
    await repo.save(obj)
    await _audit(db, tenant_id, actor, "create", "insurance_membership", obj, f"Insurance membership added for {customer.name}")
    await (db.commit() if commit else db.flush())
    stored = await repo.get_coverage(tenant_id, obj.id)
    if stored is None:
        raise NotFoundError("Patient insurance could not be loaded after creation")
    return _coverage_read(stored, await _today(db, tenant_id))


async def update_coverage(db: AsyncSession, tenant_id: uuid.UUID, coverage_id: uuid.UUID, data: InsurancePatientCoverageUpdate, actor=None) -> InsurancePatientCoverageRead:
    repo = InsuranceRepository(db)
    obj = await repo.get_coverage(tenant_id, coverage_id)
    if obj is None:
        raise NotFoundError("Patient insurance coverage not found")
    changes = {field: value.strip() if isinstance(value, str) else value for field, value in data.model_dump(exclude_unset=True).items()}
    if changes.get("member_number") == "":
        raise _field_error(ValidationError, "member_number", "Enter the insurance card number")
    plan_id = changes.get("plan_id", obj.plan_id)
    if plan_id != obj.plan_id or (changes.get("is_active") is True and not obj.is_active):
        await _open_plan(db, tenant_id, plan_id)
    if plan_id != obj.plan_id or changes.get("member_number", obj.member_number) != obj.member_number:
        # A claim keeps pointing at the card it was made with, so a used card is replaced by a new membership, not rewritten.
        if (await db.execute(select(InsuranceClaim.id).where(InsuranceClaim.tenant_id == tenant_id, InsuranceClaim.patient_coverage_id == obj.id).limit(1))).first():
            raise _field_error(ConflictError, "member_number" if plan_id == obj.plan_id else "plan_id",
                               "This membership already has claims, so its plan and card number can't change. Deactivate it and add the new card instead.")
        await _refuse_known_card(db, tenant_id, plan_id, changes.get("member_number", obj.member_number), "member_number", obj.id)
    _check_range(changes.get("valid_from", obj.valid_from), changes.get("valid_until", obj.valid_until))
    if changes.get("is_primary") is True:
        await repo.clear_other_primary_coverages(tenant_id, obj.customer_id, obj.id)
    diff = _apply(obj, changes)
    await repo.save(obj)
    await _audit(db, tenant_id, actor, "update", "insurance_membership", obj, f"Insurance membership of {obj.customer.name} changed", diff)
    await db.commit()
    await db.refresh(obj)
    return _coverage_read(await repo.get_coverage(tenant_id, coverage_id), await _today(db, tenant_id))


async def list_rules(db: AsyncSession, tenant_id: uuid.UUID, offset: int, limit: int, search: str | None, active: bool | None) -> list[InsuranceCoverageRuleRead]:
    return [_rule_read(row) for row in await InsuranceRepository(db).list_rules(tenant_id, offset, limit, search, active)]


async def count_rules(db: AsyncSession, tenant_id: uuid.UUID, search: str | None, active: bool | None) -> int:
    return await InsuranceRepository(db).count_rules(tenant_id, search, active)


async def create_rule(db: AsyncSession, tenant_id: uuid.UUID, data: InsuranceCoverageRuleCreate, actor=None) -> InsuranceCoverageRuleRead:
    repo = InsuranceRepository(db)
    await _open_plan(db, tenant_id, data.plan_id)
    if data.product_id and await repo.get_product(tenant_id, data.product_id) is None:
        raise NotFoundError("Product not found")
    if data.category_id and await repo.get_category(tenant_id, data.category_id) is None:
        raise NotFoundError("Category not found")
    _check_range(data.valid_from, data.valid_until)
    obj = InsuranceCoverageRule(tenant_id=tenant_id, **data.model_dump())
    await _refuse_overlap(db, tenant_id, obj)
    await repo.save(obj)
    await _audit(db, tenant_id, actor, "create", "insurance_rule", obj, "Insurance coverage rule added")
    await db.commit()
    stored = await repo.get_rule(tenant_id, obj.id)
    if stored is None:
        raise NotFoundError("Insurance coverage rule could not be loaded after creation")
    return _rule_read(stored)


async def update_rule(db: AsyncSession, tenant_id: uuid.UUID, rule_id: uuid.UUID, data: InsuranceCoverageRuleUpdate, actor=None) -> InsuranceCoverageRuleRead:
    repo = InsuranceRepository(db)
    obj = await repo.get_rule(tenant_id, rule_id)
    if obj is None:
        raise NotFoundError("Insurance coverage rule not found")
    changes = data.model_dump(exclude_unset=True)
    if changes.get("plan_id", obj.plan_id) != obj.plan_id or (changes.get("is_active") is True and not obj.is_active):
        await _open_plan(db, tenant_id, changes.get("plan_id", obj.plan_id))
    if "product_id" in changes and changes["product_id"] and await repo.get_product(tenant_id, changes["product_id"]) is None:
        raise NotFoundError("Product not found")
    if "category_id" in changes and changes["category_id"] and await repo.get_category(tenant_id, changes["category_id"]) is None:
        raise NotFoundError("Category not found")
    product_id = changes.get("product_id", obj.product_id)
    category_id = changes.get("category_id", obj.category_id)
    if product_id and category_id:
        raise ValidationError("Choose a product or a category, not both", field_errors={"product_id": ["A rule cannot target both a product and a category"]})
    _check_range(changes.get("valid_from", obj.valid_from), changes.get("valid_until", obj.valid_until))
    merged = InsuranceCoverageRule(**{f: changes.get(f, getattr(obj, f)) for f in ("id", "plan_id", "product_id", "category_id", "is_active", "valid_from", "valid_until")})
    await _refuse_overlap(db, tenant_id, merged)
    diff = _apply(obj, changes)
    await repo.save(obj)
    await _audit(db, tenant_id, actor, "update", "insurance_rule", obj, "Insurance coverage rule changed", diff)
    await db.commit()
    await db.refresh(obj)
    stored = await repo.get_rule(tenant_id, obj.id)
    if stored is None:
        raise NotFoundError("Insurance coverage rule could not be loaded after update")
    return _rule_read(stored)


async def _zone(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    from app.modules.tenants.models import Tenant
    return (await db.execute(select(Tenant.timezone).where(Tenant.id == tenant_id))).scalar_one_or_none() or "UTC"


async def _today(db: AsyncSession, tenant_id: uuid.UUID) -> date:
    return datetime.now(ZoneInfo(await _zone(db, tenant_id))).date()


async def list_claims(db: AsyncSession, tenant_id: uuid.UUID, offset: int, limit: int, search: str | None, status: str | None, provider_id: uuid.UUID | None = None,
                      date_from: date | None = None, date_to: date | None = None) -> list[InsuranceClaimRead]:
    rows = await InsuranceRepository(db).list_claims(tenant_id, offset, limit, search, status, provider_id, date_from, date_to, await _zone(db, tenant_id))
    return [_claim_read(row, with_items=False) for row in rows]


async def count_claims(db: AsyncSession, tenant_id: uuid.UUID, search: str | None, status: str | None, provider_id: uuid.UUID | None = None,
                       date_from: date | None = None, date_to: date | None = None) -> int:
    return await InsuranceRepository(db).count_claims(tenant_id, search, status, provider_id, date_from, date_to, await _zone(db, tenant_id))


async def get_claim(db: AsyncSession, tenant_id: uuid.UUID, claim_id: uuid.UUID) -> InsuranceClaimRead:
    claim = await InsuranceRepository(db).get_claim(tenant_id, claim_id)
    if claim is None:
        raise NotFoundError("Insurance claim not found")
    return _claim_read(claim)


def claim_read(claim: InsuranceClaim) -> InsuranceClaimRead:
    return _claim_read(claim)


async def preview(db: AsyncSession, tenant_id: uuid.UUID, data: InsurancePreviewIn) -> InsurancePreviewRead:
    """What the insurer and the patient would each pay for a cart, from the rules the checkout uses. Stores nothing."""
    from app.modules.currency.service import get_base_currency
    from app.modules.pharmacy.service.checkout import price_sale
    from app.modules.sales.service.order import _price_vat
    sold = data.sold_at or datetime.now(UTC)
    sold = sold if sold.tzinfo else sold.replace(tzinfo=UTC)
    day = sold.astimezone(ZoneInfo(await _zone(db, tenant_id))).date()
    taxed = (await _price_vat(db, tenant_id, data.items, data.discount, sold.date()))[3]
    base = await get_base_currency(db, tenant_id)
    split = await price_sale(db, tenant_id, data.coverage_id, data.customer_id, data.items, [x.gross for x in taxed.lines], day, base, base)
    return InsurancePreviewRead(
        total=split.gross, insurer_amount=split.insurer, patient_amount=split.patient, plan_capped=split.plan_capped,
        lines=[InsurancePreviewLineRead(product_name=x.line.name, total=x.line.gross, percent=x.percent, insurer_amount=x.insurer, patient_amount=x.patient,
                                        basis=x.basis, capped=x.capped) for x in split.lines])


async def get_overview(db: AsyncSession, tenant_id: uuid.UUID) -> InsuranceOverviewRead:
    repo = InsuranceRepository(db)
    provider_count = await repo.count(InsuranceProvider, tenant_id)
    active_provider_count = await repo.count(InsuranceProvider, tenant_id, True)
    plan_count = await repo.count(InsurancePlan, tenant_id)
    active_plan_count = await repo.count(InsurancePlan, tenant_id, True)
    coverage_count = await repo.count(InsurancePatientCoverage, tenant_id)
    active_coverage_count = await repo.count(InsurancePatientCoverage, tenant_id, True)
    rule_count = await repo.count(InsuranceCoverageRule, tenant_id)
    active_rule_count = await repo.count(InsuranceCoverageRule, tenant_id, True)
    claim_count = await repo.count(InsuranceClaim, tenant_id)
    money = await repo.claim_money(tenant_id)

    def total(*states: str) -> tuple[int, Decimal]:
        found = [money.get(state, (0, Decimal(0))) for state in states]
        return sum(n for n, _ in found), sum((amount for _, amount in found), Decimal(0))

    to_submit, awaiting = total("draft"), total("submitted")
    to_collect, paid = total("approved", "partially_approved"), total("paid")
    return InsuranceOverviewRead(
        provider_count=provider_count,
        active_provider_count=active_provider_count,
        plan_count=plan_count,
        active_plan_count=active_plan_count,
        patient_coverage_count=coverage_count,
        active_patient_coverage_count=active_coverage_count,
        rule_count=rule_count,
        active_rule_count=active_rule_count,
        claim_count=claim_count,
        pending_claim_count=to_submit[0] + awaiting[0] + to_collect[0],
        to_submit_count=to_submit[0], to_submit_amount=to_submit[1],
        awaiting_count=awaiting[0], awaiting_amount=awaiting[1],
        to_collect_count=to_collect[0], to_collect_amount=to_collect[1],
        paid_count=paid[0], paid_amount=paid[1],
        owed_by_provider=[ProviderBalance(provider_id=i, provider_name=name, claim_count=n, amount=amount)
                          for i, name, n, amount in await repo.owed_by_provider(tenant_id)],
    )
