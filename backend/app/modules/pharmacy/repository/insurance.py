import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload, selectinload

from app.core.repository import BaseRepository
from app.modules.inventory.models.category import Category
from app.modules.inventory.models.product import Product
from app.modules.pharmacy.models import (
    InsuranceClaim,
    InsuranceCoverageRule,
    InsurancePatientCoverage,
    InsurancePlan,
    InsuranceProvider,
)
from app.modules.sales.models.customer import Customer
from app.modules.sales.models.order import Order


class InsuranceRepository(BaseRepository[InsuranceProvider]):
    model = InsuranceProvider

    def __init__(self, db: AsyncSession):
        super().__init__(db)

    async def get_provider(self, tenant_id: uuid.UUID, provider_id: uuid.UUID) -> InsuranceProvider | None:
        return (await self.db.execute(
            select(InsuranceProvider).where(
                InsuranceProvider.id == provider_id,
                InsuranceProvider.tenant_id == tenant_id,
            )
        )).scalar_one_or_none()

    async def get_customer(self, tenant_id: uuid.UUID, customer_id: uuid.UUID) -> Customer | None:
        return (await self.db.execute(
            select(Customer).where(Customer.id == customer_id, Customer.tenant_id == tenant_id)
        )).scalar_one_or_none()

    async def clear_other_primary_coverages(self, tenant_id: uuid.UUID, customer_id: uuid.UUID, keep: uuid.UUID | None = None) -> None:
        """A customer has one main membership: the one the till offers first."""
        stmt = update(InsurancePatientCoverage).where(
            InsurancePatientCoverage.tenant_id == tenant_id, InsurancePatientCoverage.customer_id == customer_id, InsurancePatientCoverage.is_primary.is_(True))
        if keep is not None:
            stmt = stmt.where(InsurancePatientCoverage.id != keep)
        await self.db.execute(stmt.values(is_primary=False))

    async def rules_of_scope(self, tenant_id: uuid.UUID, plan_id: uuid.UUID, product_id: uuid.UUID | None, category_id: uuid.UUID | None,
                             exclude: uuid.UUID | None = None) -> list[InsuranceCoverageRule]:
        stmt = select(InsuranceCoverageRule).where(
            InsuranceCoverageRule.tenant_id == tenant_id, InsuranceCoverageRule.plan_id == plan_id, InsuranceCoverageRule.is_active.is_(True),
            InsuranceCoverageRule.product_id.is_(None) if product_id is None else InsuranceCoverageRule.product_id == product_id,
            InsuranceCoverageRule.category_id.is_(None) if category_id is None else InsuranceCoverageRule.category_id == category_id)
        if exclude is not None:
            stmt = stmt.where(InsuranceCoverageRule.id != exclude)
        return list((await self.db.execute(stmt)).scalars().unique().all())

    async def get_product(self, tenant_id: uuid.UUID, product_id: uuid.UUID) -> Product | None:
        return (await self.db.execute(
            select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id)
        )).scalar_one_or_none()

    async def get_category(self, tenant_id: uuid.UUID, category_id: uuid.UUID) -> Category | None:
        return (await self.db.execute(
            select(Category).where(Category.id == category_id, Category.tenant_id == tenant_id)
        )).scalar_one_or_none()

    async def list_providers(self, tenant_id: uuid.UUID, offset: int, limit: int, search: str | None, active: bool | None) -> list[InsuranceProvider]:
        stmt = select(InsuranceProvider).where(InsuranceProvider.tenant_id == tenant_id)
        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(or_(InsuranceProvider.name.ilike(term), InsuranceProvider.code.ilike(term)))
        if active is not None:
            stmt = stmt.where(InsuranceProvider.is_active.is_(active))
        return list((await self.db.execute(stmt.order_by(InsuranceProvider.name).offset(offset).limit(limit))).scalars().all())

    async def count_providers(self, tenant_id: uuid.UUID, search: str | None, active: bool | None) -> int:
        stmt = select(func.count()).select_from(InsuranceProvider).where(InsuranceProvider.tenant_id == tenant_id)
        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(or_(InsuranceProvider.name.ilike(term), InsuranceProvider.code.ilike(term)))
        if active is not None:
            stmt = stmt.where(InsuranceProvider.is_active.is_(active))
        return int((await self.db.execute(stmt)).scalar_one())

    async def get_plan(self, tenant_id: uuid.UUID, plan_id: uuid.UUID) -> InsurancePlan | None:
        return (await self.db.execute(
            select(InsurancePlan).options(selectinload(InsurancePlan.provider)).join(InsurancePlan.provider).where(
                InsurancePlan.id == plan_id,
                InsurancePlan.tenant_id == tenant_id,
                InsuranceProvider.tenant_id == tenant_id,
            )
        )).scalar_one_or_none()

    async def provider_plan_counts(self, tenant_id: uuid.UUID, provider_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not provider_ids:
            return {}
        rows = (await self.db.execute(
            select(InsurancePlan.provider_id, func.count())
            .join(InsuranceProvider, InsuranceProvider.id == InsurancePlan.provider_id)
            .where(
                InsurancePlan.tenant_id == tenant_id,
                InsuranceProvider.tenant_id == tenant_id,
                InsurancePlan.provider_id.in_(provider_ids),
            )
            .group_by(InsurancePlan.provider_id)
        )).all()
        return {provider_id: int(count) for provider_id, count in rows}

    async def plan_record_counts(self, tenant_id: uuid.UUID, plan_ids: list[uuid.UUID]) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int]]:
        if not plan_ids:
            return {}, {}
        member_rows = (await self.db.execute(
            select(InsurancePatientCoverage.plan_id, func.count())
            .where(
                InsurancePatientCoverage.tenant_id == tenant_id,
                InsurancePatientCoverage.plan_id.in_(plan_ids),
                InsurancePatientCoverage.is_active.is_(True),
            )
            .group_by(InsurancePatientCoverage.plan_id)
        )).all()
        rule_rows = (await self.db.execute(
            select(InsuranceCoverageRule.plan_id, func.count())
            .where(
                InsuranceCoverageRule.tenant_id == tenant_id,
                InsuranceCoverageRule.plan_id.in_(plan_ids),
            )
            .group_by(InsuranceCoverageRule.plan_id)
        )).all()
        return (
            {plan_id: int(count) for plan_id, count in member_rows},
            {plan_id: int(count) for plan_id, count in rule_rows},
        )

    async def list_plans(self, tenant_id: uuid.UUID, offset: int, limit: int, search: str | None, active: bool | None) -> list[InsurancePlan]:
        stmt = select(InsurancePlan).options(selectinload(InsurancePlan.provider)).join(InsuranceProvider).where(
            InsurancePlan.tenant_id == tenant_id,
            InsuranceProvider.tenant_id == tenant_id,
        )
        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(or_(InsurancePlan.name.ilike(term), InsurancePlan.code.ilike(term), InsuranceProvider.name.ilike(term)))
        if active is not None:
            stmt = stmt.where(InsurancePlan.is_active.is_(active))
        return list((await self.db.execute(stmt.order_by(InsurancePlan.name).offset(offset).limit(limit))).scalars().unique().all())

    async def count_plans(self, tenant_id: uuid.UUID, search: str | None, active: bool | None) -> int:
        stmt = select(func.count()).select_from(InsurancePlan).join(InsuranceProvider).where(
            InsurancePlan.tenant_id == tenant_id,
            InsuranceProvider.tenant_id == tenant_id,
        )
        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(or_(InsurancePlan.name.ilike(term), InsurancePlan.code.ilike(term), InsuranceProvider.name.ilike(term)))
        if active is not None:
            stmt = stmt.where(InsurancePlan.is_active.is_(active))
        return int((await self.db.execute(stmt)).scalar_one())

    async def get_coverage(self, tenant_id: uuid.UUID, coverage_id: uuid.UUID) -> InsurancePatientCoverage | None:
        return (await self.db.execute(
            select(InsurancePatientCoverage).options(
                selectinload(InsurancePatientCoverage.customer),
                selectinload(InsurancePatientCoverage.plan).selectinload(InsurancePlan.provider),
            ).join(InsurancePatientCoverage.customer).join(InsurancePatientCoverage.plan).where(
                InsurancePatientCoverage.id == coverage_id,
                InsurancePatientCoverage.tenant_id == tenant_id,
                Customer.tenant_id == tenant_id,
                InsurancePlan.tenant_id == tenant_id,
            )
        )).scalar_one_or_none()

    async def list_coverages(self, tenant_id: uuid.UUID, offset: int, limit: int, search: str | None, active: bool | None, customer_id: uuid.UUID | None = None) -> list[InsurancePatientCoverage]:
        stmt = select(InsurancePatientCoverage).options(
            selectinload(InsurancePatientCoverage.customer),
            selectinload(InsurancePatientCoverage.plan).selectinload(InsurancePlan.provider),
        ).join(InsurancePatientCoverage.customer).join(InsurancePatientCoverage.plan).where(
            InsurancePatientCoverage.tenant_id == tenant_id,
            Customer.tenant_id == tenant_id,
            InsurancePlan.tenant_id == tenant_id,
        )
        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(or_(InsurancePatientCoverage.member_number.ilike(term), InsurancePatientCoverage.policy_number.ilike(term),
                                  Customer.name.ilike(term)))
        if active is not None:
            stmt = stmt.where(InsurancePatientCoverage.is_active.is_(active))
        if customer_id is not None:
            stmt = stmt.where(InsurancePatientCoverage.customer_id == customer_id)
        return list((await self.db.execute(stmt.order_by(InsurancePatientCoverage.is_primary.desc(), InsurancePatientCoverage.created_at.desc(), InsurancePatientCoverage.id).offset(offset).limit(limit))).scalars().unique().all())

    async def count_coverages(self, tenant_id: uuid.UUID, search: str | None, active: bool | None, customer_id: uuid.UUID | None = None) -> int:
        stmt = select(func.count()).select_from(InsurancePatientCoverage).join(InsurancePatientCoverage.customer).join(InsurancePatientCoverage.plan).where(
            InsurancePatientCoverage.tenant_id == tenant_id,
            Customer.tenant_id == tenant_id,
            InsurancePlan.tenant_id == tenant_id,
        )
        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(or_(InsurancePatientCoverage.member_number.ilike(term), InsurancePatientCoverage.policy_number.ilike(term), Customer.name.ilike(term)))
        if active is not None:
            stmt = stmt.where(InsurancePatientCoverage.is_active.is_(active))
        if customer_id is not None:
            stmt = stmt.where(InsurancePatientCoverage.customer_id == customer_id)
        return int((await self.db.execute(stmt)).scalar_one())

    async def get_rule(self, tenant_id: uuid.UUID, rule_id: uuid.UUID) -> InsuranceCoverageRule | None:
        return (await self.db.execute(
            select(InsuranceCoverageRule).options(
                selectinload(InsuranceCoverageRule.plan).selectinload(InsurancePlan.provider),
                selectinload(InsuranceCoverageRule.product),
                selectinload(InsuranceCoverageRule.category),
            ).join(InsuranceCoverageRule.plan).outerjoin(
                Product, InsuranceCoverageRule.product_id == Product.id
            ).outerjoin(Category, InsuranceCoverageRule.category_id == Category.id).where(
                InsuranceCoverageRule.id == rule_id,
                InsuranceCoverageRule.tenant_id == tenant_id,
                InsurancePlan.tenant_id == tenant_id,
                or_(InsuranceCoverageRule.product_id.is_(None), Product.tenant_id == tenant_id),
                or_(InsuranceCoverageRule.category_id.is_(None), Category.tenant_id == tenant_id),
            )
        )).scalar_one_or_none()

    async def list_rules(self, tenant_id: uuid.UUID, offset: int, limit: int, search: str | None, active: bool | None) -> list[InsuranceCoverageRule]:
        stmt = select(InsuranceCoverageRule).options(
            selectinload(InsuranceCoverageRule.plan).selectinload(InsurancePlan.provider),
            selectinload(InsuranceCoverageRule.product),
            selectinload(InsuranceCoverageRule.category),
        ).join(InsuranceCoverageRule.plan).outerjoin(
            Product, InsuranceCoverageRule.product_id == Product.id
        ).outerjoin(Category, InsuranceCoverageRule.category_id == Category.id).where(
            InsuranceCoverageRule.tenant_id == tenant_id,
            InsurancePlan.tenant_id == tenant_id,
            or_(InsuranceCoverageRule.product_id.is_(None), Product.tenant_id == tenant_id),
            or_(InsuranceCoverageRule.category_id.is_(None), Category.tenant_id == tenant_id),
        )
        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(or_(InsurancePlan.name.ilike(term), Product.name.ilike(term), Category.name.ilike(term), InsuranceCoverageRule.notes.ilike(term)))
        if active is not None:
            stmt = stmt.where(InsuranceCoverageRule.is_active.is_(active))
        return list((await self.db.execute(stmt.order_by(InsuranceCoverageRule.created_at.desc()).offset(offset).limit(limit))).scalars().unique().all())

    async def count_rules(self, tenant_id: uuid.UUID, search: str | None, active: bool | None) -> int:
        stmt = select(func.count()).select_from(InsuranceCoverageRule).join(
            InsuranceCoverageRule.plan
        ).outerjoin(Product, InsuranceCoverageRule.product_id == Product.id).outerjoin(
            Category, InsuranceCoverageRule.category_id == Category.id
        ).where(
            InsuranceCoverageRule.tenant_id == tenant_id,
            InsurancePlan.tenant_id == tenant_id,
            or_(InsuranceCoverageRule.product_id.is_(None), Product.tenant_id == tenant_id),
            or_(InsuranceCoverageRule.category_id.is_(None), Category.tenant_id == tenant_id),
        )
        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(or_(InsurancePlan.name.ilike(term), Product.name.ilike(term), Category.name.ilike(term), InsuranceCoverageRule.notes.ilike(term)))
        if active is not None:
            stmt = stmt.where(InsuranceCoverageRule.is_active.is_(active))
        return int((await self.db.execute(stmt)).scalar_one())

    @staticmethod
    def _claims(stmt, tenant_id: uuid.UUID):
        return stmt.join(Order, Order.id == InsuranceClaim.order_id).join(
            InsurancePatientCoverage, InsurancePatientCoverage.id == InsuranceClaim.patient_coverage_id
        ).join(Customer, Customer.id == InsurancePatientCoverage.customer_id).join(
            InsurancePlan, InsurancePlan.id == InsurancePatientCoverage.plan_id
        ).where(InsuranceClaim.tenant_id == tenant_id, Order.tenant_id == tenant_id, InsurancePatientCoverage.tenant_id == tenant_id, Customer.tenant_id == tenant_id)

    @staticmethod
    def _claim_filters(stmt, search: str | None, status: str | None, provider_id: uuid.UUID | None, date_from: date | None, date_to: date | None, zone: str):
        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(or_(InsuranceClaim.claim_number.ilike(term), Customer.name.ilike(term), Order.order_number.ilike(term),
                                  InsurancePatientCoverage.member_number.ilike(term)))
        if status == "to_collect":  # accepted by the insurer, money not received yet
            stmt = stmt.where(InsuranceClaim.status.in_(("approved", "partially_approved")))
        elif status:
            stmt = stmt.where(InsuranceClaim.status == status)
        if provider_id is not None:
            stmt = stmt.where(InsurancePlan.provider_id == provider_id)
        tz = ZoneInfo(zone)  # the sale's day on the business's own calendar
        if date_from is not None:
            stmt = stmt.where(Order.ordered_at >= datetime.combine(date_from, time.min, tz).astimezone(UTC))
        if date_to is not None:
            stmt = stmt.where(Order.ordered_at < datetime.combine(date_to + timedelta(days=1), time.min, tz).astimezone(UTC))
        return stmt

    @staticmethod
    def _claim_loads(stmt):
        return stmt.options(
            selectinload(InsuranceClaim.order).lazyload("*"),
            selectinload(InsuranceClaim.patient_coverage).selectinload(InsurancePatientCoverage.customer),
            selectinload(InsuranceClaim.patient_coverage).selectinload(InsurancePatientCoverage.plan).selectinload(InsurancePlan.provider),
        )

    async def list_claims(self, tenant_id: uuid.UUID, offset: int, limit: int, search: str | None, status: str | None, provider_id: uuid.UUID | None = None,
                          date_from: date | None = None, date_to: date | None = None, zone: str = "UTC") -> list[InsuranceClaim]:
        stmt = self._claim_filters(self._claims(self._claim_loads(select(InsuranceClaim)), tenant_id), search, status, provider_id, date_from, date_to, zone)
        stmt = stmt.options(lazyload(InsuranceClaim.items))
        return list((await self.db.execute(stmt.order_by(InsuranceClaim.created_at.desc(), InsuranceClaim.id).offset(offset).limit(limit))).scalars().unique().all())

    async def count_claims(self, tenant_id: uuid.UUID, search: str | None, status: str | None, provider_id: uuid.UUID | None = None,
                           date_from: date | None = None, date_to: date | None = None, zone: str = "UTC") -> int:
        stmt = self._claims(select(func.count(InsuranceClaim.id)).select_from(InsuranceClaim), tenant_id)
        return int((await self.db.execute(self._claim_filters(stmt, search, status, provider_id, date_from, date_to, zone))).scalar_one())

    async def get_claim(self, tenant_id: uuid.UUID, claim_id: uuid.UUID) -> InsuranceClaim | None:
        stmt = self._claims(self._claim_loads(select(InsuranceClaim)), tenant_id).where(InsuranceClaim.id == claim_id)
        # populate_existing: read again after another write in the same session, so a decision is never made on stale amounts.
        return (await self.db.execute(stmt.options(selectinload(InsuranceClaim.items)).execution_options(populate_existing=True))).scalars().unique().one_or_none()

    async def claim_money(self, tenant_id: uuid.UUID) -> dict[str, tuple[int, Decimal]]:
        """Per claim state: how many claims and what the insurers cover of them."""
        share = case((InsuranceClaim.status.in_(("rejected", "cancelled")), 0), else_=func.coalesce(InsuranceClaim.approved_amount, InsuranceClaim.insurer_amount))
        rows = (await self.db.execute(select(InsuranceClaim.status, func.count(), func.coalesce(func.sum(share), 0))
                                      .where(InsuranceClaim.tenant_id == tenant_id).group_by(InsuranceClaim.status))).all()
        return {status: (int(n), Decimal(amount)) for status, n, amount in rows}

    async def owed_by_provider(self, tenant_id: uuid.UUID, limit: int = 5) -> list[tuple[uuid.UUID, str, int, Decimal]]:
        """The insurers that owe the business most, over claims not paid yet."""
        owed = func.sum(func.coalesce(InsuranceClaim.approved_amount, InsuranceClaim.insurer_amount))
        rows = (await self.db.execute(
            select(InsuranceProvider.id, InsuranceProvider.name, func.count(), owed).select_from(InsuranceClaim)
            .join(InsurancePatientCoverage, InsurancePatientCoverage.id == InsuranceClaim.patient_coverage_id)
            .join(InsurancePlan, InsurancePlan.id == InsurancePatientCoverage.plan_id).join(InsuranceProvider, InsuranceProvider.id == InsurancePlan.provider_id)
            .where(InsuranceClaim.tenant_id == tenant_id, InsuranceClaim.status.in_(("draft", "submitted", "approved", "partially_approved")))
            .group_by(InsuranceProvider.id, InsuranceProvider.name).order_by(owed.desc(), InsuranceProvider.name).limit(limit))).all()
        return [(i, name, int(n), Decimal(amount or 0)) for i, name, n, amount in rows]

    async def count(self, model: type, tenant_id: uuid.UUID, active: bool | None = None) -> int:
        stmt = select(func.count()).select_from(model).where(model.tenant_id == tenant_id)
        if active is not None:
            stmt = stmt.where(model.is_active.is_(active))
        return int((await self.db.execute(stmt)).scalar_one())
