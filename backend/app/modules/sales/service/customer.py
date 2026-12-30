import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.core.period import DatePeriod
from app.modules.sales.models.customer import Customer
from app.modules.sales.repository import CustomerRepository
from app.modules.sales.schemas import (
    CustomerBulkCreate,
    CustomerBulkResult,
    CustomerCreate,
    CustomerRead,
    CustomerUpdate,
)


async def list_customers(
    db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50, search: str | None = None,
    customer_type: str | None = None, period: DatePeriod | None = None, status: str | None = None, with_figures: bool = False,
) -> list[CustomerRead]:
    from app.modules.sales.service.customer_lifecycle import list_figures, status_of
    items = await CustomerRepository(db).list_for_tenant(tenant_id, offset, limit, search, customer_type, period, status)
    figures = await list_figures(db, tenant_id, [i.id for i in items]) if with_figures else {}
    empty = {"orders_count": 0, "total_spent": 0, "last_order_at": None, "outstanding": 0}
    return [CustomerRead.model_validate(i).model_copy(update={"status": status_of(i), **(figures.get(i.id, empty) if with_figures else {})}) for i in items]


async def count_customers(db: AsyncSession, tenant_id: uuid.UUID, search: str | None = None, customer_type: str | None = None, period: DatePeriod | None = None,
                          status: str | None = None) -> int:
    return await CustomerRepository(db).count_for_tenant(tenant_id, search, customer_type, period, status)


async def get_customer(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> CustomerRead:
    from app.modules.sales.service.customer_lifecycle import status_of
    obj = await CustomerRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Customer not found")
    return CustomerRead.model_validate(obj).model_copy(update={"status": status_of(obj)})


async def create_customer(db: AsyncSession, tenant_id: uuid.UUID, data: CustomerCreate, actor=None) -> CustomerRead:
    # The same phone or email is the same person: point at the existing customer instead of creating a second one.
    for column, value, what in ((Customer.phone, (data.phone or "").strip(), "phone number"), (Customer.email, (data.email or "").strip().lower(), "email")):
        if value:
            match = (await db.execute(select(Customer.name).where(Customer.tenant_id == tenant_id, func.lower(column) == value.lower()).limit(1))).scalar_one_or_none()
            if match is not None:
                raise ConflictError(f"A customer with this {what} already exists: {match}. Select that customer instead.")
    insurance = getattr(data, "insurance", None)
    if insurance is not None:
        from app.modules.pharmacy.service.access import require_insurance
        await require_insurance(db, tenant_id, actor)
    obj = Customer(tenant_id=tenant_id, **data.model_dump(exclude={"source", "insurance"}))
    obj = await CustomerRepository(db).save(obj)
    if insurance is not None:  # the customer and their card are saved together, or not at all
        from app.modules.pharmacy.schemas import InsurancePatientCoverageCreate
        from app.modules.pharmacy.service import create_coverage
        await create_coverage(db, tenant_id, InsurancePatientCoverageCreate(customer_id=obj.id, **insurance.model_dump()), actor=actor,
                              commit=False, field_prefix="insurance.")
    if actor is not None:
        from app.modules.sales.service.customer_lifecycle import _audit
        await _audit(db, tenant_id, actor, "customer.created", obj, f"Customer {obj.name} created")
    await db.commit()
    obj = await CustomerRepository(db).get_by_id_for_tenant(tenant_id, obj.id)
    return CustomerRead.model_validate(obj)


async def bulk_create_customers(db: AsyncSession, tenant_id: uuid.UUID, data: CustomerBulkCreate) -> CustomerBulkResult:
    """CSV-style bulk import. Skips rows that already exist (same email, or same
    name when no email is given) and rows that duplicate another row in the file,
    so re-running an import is harmless. Fail-soft per row: one bad record never
    aborts the rest."""
    repo = CustomerRepository(db)
    identities = await repo.list_identities_for_tenant(tenant_id)
    existing_emails = {email.strip().lower() for email, _ in identities if email}
    existing_names = {name.strip().lower() for _, name in identities}

    created = 0
    skipped = 0
    failed = 0
    errors: list[str] = []
    seen: set[str] = set()

    for item in data.items:
        name = item.name.strip()
        email = (item.email or "").strip().lower()

        if not name:
            skipped += 1
            errors.append("Row skipped: 'name' is required")
            continue
        if email:
            key = email
            if key in existing_emails:
                skipped += 1
                errors.append(f"{email}: already exists")
                continue
            if key in seen:
                skipped += 1
                errors.append(f"{email}: duplicate in file")
                continue
        else:
            key = name.lower()
            if key in existing_names:
                skipped += 1
                errors.append(f"{name}: already exists")
                continue
            if key in seen:
                skipped += 1
                errors.append(f"{name}: duplicate in file")
                continue

        try:
            payload = item.model_dump()
            if not payload.get("email"):
                payload["email"] = None
            if not payload.get("phone"):
                payload["phone"] = None
            if not payload.get("address"):
                payload["address"] = None
            obj = Customer(tenant_id=tenant_id, **payload)
            await repo.save(obj)
            created += 1
            seen.add(key)
            if email:
                existing_emails.add(email)
            else:
                existing_names.add(name.lower())
        except (ConflictError, SQLAlchemyError) as e:
            await db.rollback()
            failed += 1
            errors.append(f"{item.email or item.name}: {e!s}")

    if created > 0:
        await db.commit()
    return CustomerBulkResult(created=created, skipped=skipped, failed=failed, errors=errors)


async def update_customer(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: CustomerUpdate, actor=None) -> CustomerRead:
    obj = await CustomerRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Customer not found")
    values = data.model_dump(exclude_unset=True)
    changes = {f: {"from": str(getattr(obj, f)) if getattr(obj, f) is not None else None, "to": str(v) if v is not None else None}
               for f, v in values.items() if getattr(obj, f) != v}
    for field, value in values.items():
        setattr(obj, field, value)
    await CustomerRepository(db).save(obj)
    if actor is not None and changes:
        from app.modules.sales.service.customer_lifecycle import _audit
        await _audit(db, tenant_id, actor, "customer.updated", obj, f"Customer {obj.name} edited", changes)
    await db.commit()
    obj = await CustomerRepository(db).get_by_id_for_tenant(tenant_id, id)
    return CustomerRead.model_validate(obj)


async def delete_customer(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> None:
    obj = await CustomerRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Customer not found")
    await CustomerRepository(db).delete(obj)
    await db.commit()
