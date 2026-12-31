"""Plans and coverage rules: how much an insurer covers beyond its own default share."""
import uuid
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.insurance.models import (
    InsuranceCard,
    InsurancePlan,
    InsuranceProvider,
    InsuranceRule,
)
from app.modules.inventory.models.category import Category
from app.modules.inventory.models.product import Product


def field_error(cls, field: str, message: str):
    return cls(message, field_errors={field: [message]})


def check_range(start: date | None, end: date | None, field: str = "valid_until") -> None:
    if start and end and end < start:
        raise field_error(ValidationError, field, "The end date must be on or after the start date")


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _amount(value) -> float | None:
    return None if value is None else float(value)


async def _audited(db, tenant_id, user, action: str, entity: str, obj, summary: str, before: dict, after: dict) -> None:
    from app.modules.insurance.service import _audit
    await _audit(db, tenant_id, user.id, user.full_name, action, entity, obj.id, summary,
                 {"before": {k: str(v) for k, v in before.items()}, "after": {k: str(v) for k, v in after.items()}})


async def open_provider(db: AsyncSession, tenant_id: uuid.UUID, provider_id: uuid.UUID, field: str = "provider_id") -> InsuranceProvider:
    p = await db.get(InsuranceProvider, provider_id)
    if p is None or p.tenant_id != tenant_id:
        raise field_error(NotFoundError, field, "Insurer not found")
    if not p.is_active:
        raise field_error(ValidationError, field, f"{p.name} is switched off. Switch it on in Insurers first.")
    return p


async def get_plan(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID, field: str = "plan_id") -> InsurancePlan:
    plan = await db.get(InsurancePlan, plan_id)
    if plan is None or plan.tenant_id != tenant_id:
        raise field_error(NotFoundError, field, "Insurance plan not found")
    return plan


async def open_plan(db: AsyncSession, tenant_id: uuid.UUID, provider: InsuranceProvider, plan_id: uuid.UUID, today: date, field: str = "plan_id") -> InsurancePlan:
    """A plan of this insurer that new cards and rules may use: switched on and not expired."""
    plan = await get_plan(db, tenant_id, plan_id, field)
    if plan.provider_id != provider.id:
        raise field_error(ValidationError, field, f"{plan.name} is not a plan of {provider.name}.")
    if not plan.is_active:
        raise field_error(ValidationError, field, f"{plan.name} is switched off. Switch it on in Plans first, or choose another plan.")
    if plan.valid_until and plan.valid_until < today:
        raise field_error(ValidationError, field, f"{plan.name} expired on {plan.valid_until:%d %b %Y}. Extend the plan first, or choose another one.")
    return plan


async def has_open_plans(db: AsyncSession, tenant_id: uuid.UUID, provider_id: uuid.UUID, today: date) -> bool:
    return (await db.execute(select(InsurancePlan.id).where(
        InsurancePlan.tenant_id == tenant_id, InsurancePlan.provider_id == provider_id, InsurancePlan.is_active.is_(True),
        or_(InsurancePlan.valid_until.is_(None), InsurancePlan.valid_until >= today)).limit(1))).first() is not None


# ── Plans ───────────────────────────────────────────────────────────────────

def plan_read(p: InsurancePlan, cards: int = 0, rules: int = 0) -> dict:
    return {
        "id": str(p.id), "provider_id": str(p.provider_id), "provider_name": p.provider.name, "name": p.name, "code": p.code,
        "coverage_percent": float(p.coverage_percent), "maximum_amount": _amount(p.maximum_amount), "valid_from": _iso(p.valid_from),
        "valid_until": _iso(p.valid_until), "notes": p.notes, "is_active": p.is_active, "cards": cards, "rules": rules,
    }


async def _counts(db: AsyncSession, tenant_id: uuid.UUID, model) -> dict[uuid.UUID, int]:
    return dict((await db.execute(select(model.plan_id, func.count()).where(
        model.tenant_id == tenant_id, model.plan_id.is_not(None), model.is_active.is_(True)).group_by(model.plan_id))).all())


async def list_plans(db: AsyncSession, tenant_id: uuid.UUID, *, q: str | None = None, active: bool | None = None,
                     provider_id: uuid.UUID | None = None, offset: int = 0, limit: int = 50) -> tuple[list[dict], int]:
    query = select(InsurancePlan).join(InsuranceProvider, InsuranceProvider.id == InsurancePlan.provider_id).where(InsurancePlan.tenant_id == tenant_id)
    if active is not None:
        query = query.where(InsurancePlan.is_active.is_(active))
    if provider_id:
        query = query.where(InsurancePlan.provider_id == provider_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(InsurancePlan.name.ilike(like), InsurancePlan.code.ilike(like), InsuranceProvider.name.ilike(like)))
    total = (await db.execute(select(func.count()).select_from(query.with_only_columns(InsurancePlan.id).subquery()))).scalar_one()
    rows = (await db.execute(query.order_by(InsuranceProvider.name, InsurancePlan.name).offset(offset).limit(limit))).scalars().all()
    cards, rules = await _counts(db, tenant_id, InsuranceCard), await _counts(db, tenant_id, InsuranceRule)
    return [plan_read(p, cards.get(p.id, 0), rules.get(p.id, 0)) for p in rows], total


async def save_plan(db: AsyncSession, tenant_id: uuid.UUID, user, data, plan_id: uuid.UUID | None = None) -> dict:
    values = data.model_dump(exclude_unset=plan_id is not None)
    plan = await get_plan(db, tenant_id, plan_id) if plan_id else None
    provider = plan.provider if plan else await open_provider(db, tenant_id, data.provider_id)
    check_range(values.get("valid_from", plan.valid_from if plan else None), values.get("valid_until", plan.valid_until if plan else None))
    if "name" in values and (await db.execute(select(InsurancePlan.id).where(
            InsurancePlan.tenant_id == tenant_id, InsurancePlan.provider_id == provider.id, func.lower(InsurancePlan.name) == values["name"].lower(),
            InsurancePlan.id != plan_id if plan_id else True))).first():
        raise field_error(ConflictError, "name", f"{provider.name} already has a plan called {values['name']}.")
    before = {k: getattr(plan, k) for k in values} if plan else {}
    if plan:
        for k, v in values.items():
            setattr(plan, k, v)
    else:
        plan = InsurancePlan(tenant_id=tenant_id, **values)
        db.add(plan)
    await db.flush()
    await db.refresh(plan)
    await _audited(db, tenant_id, user, f"insurance.plan_{'update' if plan_id else 'create'}", "insurance_plan", plan,
                   f"{provider.name} plan {plan.name} {'updated' if plan_id else 'added'}", before, values)
    await db.commit()
    cards, rules = await _counts(db, tenant_id, InsuranceCard), await _counts(db, tenant_id, InsuranceRule)
    return plan_read(plan, cards.get(plan.id, 0), rules.get(plan.id, 0))


# ── Coverage rules ──────────────────────────────────────────────────────────

def _rules_query(tenant_id: uuid.UUID):
    return (select(InsuranceRule, InsuranceProvider.name, InsurancePlan.name, Product.name, Category.name)
            .join(InsuranceProvider, InsuranceProvider.id == InsuranceRule.provider_id).outerjoin(InsurancePlan, InsurancePlan.id == InsuranceRule.plan_id)
            .outerjoin(Product, Product.id == InsuranceRule.product_id).outerjoin(Category, Category.id == InsuranceRule.category_id)
            .where(InsuranceRule.tenant_id == tenant_id))


def rule_read(r: InsuranceRule, provider: str, plan: str | None, product: str | None, category: str | None) -> dict:
    return {
        "id": str(r.id), "provider_id": str(r.provider_id), "provider_name": provider, "plan_id": str(r.plan_id) if r.plan_id else None, "plan_name": plan,
        "product_id": str(r.product_id) if r.product_id else None, "product_name": product, "category_id": str(r.category_id) if r.category_id else None,
        "category_name": category, "coverage_percent": float(r.coverage_percent), "maximum_amount": _amount(r.maximum_amount),
        "valid_from": _iso(r.valid_from), "valid_until": _iso(r.valid_until), "notes": r.notes, "is_active": r.is_active,
    }


async def list_rules(db: AsyncSession, tenant_id: uuid.UUID, *, q: str | None = None, active: bool | None = None,
                     provider_id: uuid.UUID | None = None, offset: int = 0, limit: int = 50) -> tuple[list[dict], int]:
    query = _rules_query(tenant_id)
    if active is not None:
        query = query.where(InsuranceRule.is_active.is_(active))
    if provider_id:
        query = query.where(InsuranceRule.provider_id == provider_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(InsuranceProvider.name.ilike(like), InsurancePlan.name.ilike(like), Product.name.ilike(like), Category.name.ilike(like)))
    total = (await db.execute(select(func.count()).select_from(query.with_only_columns(InsuranceRule.id).subquery()))).scalar_one()
    rows = (await db.execute(query.order_by(InsuranceProvider.name, InsuranceRule.created_at.desc(), InsuranceRule.id).offset(offset).limit(limit))).all()
    return [rule_read(*row) for row in rows], total


async def _refuse_overlap(db: AsyncSession, tenant_id: uuid.UUID, v: dict, exclude: uuid.UUID | None) -> None:
    """Two active rules for the same cards and items on the same day would leave the percentage to chance."""
    if not v["is_active"]:
        return
    same = [getattr(InsuranceRule, k).is_(None) if v[k] is None else getattr(InsuranceRule, k) == v[k] for k in ("plan_id", "product_id", "category_id")]
    others = (await db.execute(select(InsuranceRule).where(
        InsuranceRule.tenant_id == tenant_id, InsuranceRule.provider_id == v["provider_id"], InsuranceRule.is_active.is_(True), *same,
        InsuranceRule.id != exclude if exclude else True))).scalars().all()
    for other in others:
        if (v["valid_until"] or date.max) >= (other.valid_from or date.min) and (other.valid_until or date.max) >= (v["valid_from"] or date.min):
            raise field_error(ConflictError, "product_id" if v["product_id"] else "category_id" if v["category_id"] else "provider_id",
                              "There is already an active rule for the same cards and items on these dates. Edit that rule, or choose dates that don't overlap.")


async def save_rule(db: AsyncSession, tenant_id: uuid.UUID, user, data, rule_id: uuid.UUID | None = None) -> dict:
    from app.modules.insurance.service import business_today
    values = data.model_dump(exclude_unset=rule_id is not None)
    rule = await db.get(InsuranceRule, rule_id) if rule_id else None
    if rule_id and (rule is None or rule.tenant_id != tenant_id):
        raise NotFoundError("Coverage rule not found")
    fields = ("provider_id", "plan_id", "product_id", "category_id", "valid_from", "valid_until", "is_active")
    v = {k: values.get(k, getattr(rule, k) if rule else None) for k in fields}
    if v["product_id"] and v["category_id"]:
        raise field_error(ValidationError, "product_id", "Choose a product or a category, not both")
    if rule is None or {"provider_id", "plan_id"} & values.keys() or (values.get("is_active") and not rule.is_active):
        provider = await open_provider(db, tenant_id, v["provider_id"])
        if v["plan_id"]:
            await open_plan(db, tenant_id, provider, v["plan_id"], await business_today(db, tenant_id))
    for field, model, what in (("product_id", Product, "Product"), ("category_id", Category, "Category")):
        if values.get(field):
            found = await db.get(model, values[field])
            if found is None or found.tenant_id != tenant_id:
                raise field_error(NotFoundError, field, f"{what} not found")
    check_range(v["valid_from"], v["valid_until"])
    await _refuse_overlap(db, tenant_id, v, rule_id)
    before = {k: getattr(rule, k) for k in values} if rule else {}
    if rule:
        for k, value in values.items():
            setattr(rule, k, value)
    else:
        rule = InsuranceRule(tenant_id=tenant_id, **values)
        db.add(rule)
    await db.flush()
    read = rule_read(*(await db.execute(_rules_query(tenant_id).where(InsuranceRule.id == rule.id))).one())
    await _audited(db, tenant_id, user, f"insurance.rule_{'update' if rule_id else 'create'}", "insurance_rule", rule,
                   f"{read['provider_name']} rule for {read['product_name'] or read['category_name'] or 'every product'} {'updated' if rule_id else 'added'}", before, values)
    await db.commit()
    return read
