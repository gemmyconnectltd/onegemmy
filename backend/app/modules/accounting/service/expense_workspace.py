"""Tenant/branch-safe expense workspace, reusing the original expense lifecycle."""

import asyncio
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.accounting.models.account import Account
from app.modules.accounting.models.expense import Expense, ExpenseCategory
from app.modules.accounting.repository.expense_workspace import ExpenseWorkspaceRepository
from app.modules.accounting.repository.reporting import ReportingRepository
from app.modules.accounting.schemas.expense import ExpenseCreate, ExpenseRead, ExpenseUpdate
from app.modules.accounting.schemas.expense_workspace import ExpenseCategoryInput, ExpenseFilters
from app.modules.accounting.service import expense as lifecycle
from app.modules.accounting.service import expense_cases as cases
from app.modules.accounting.service.workspace import allow, encoded, resolve_branch
from app.modules.audit.service import record_audit
from app.modules.currency.service import get_base_currency
from app.modules.tenants.models.user import User


def category_read(obj: ExpenseCategory) -> dict[str, Any]:
    return {
        "id": obj.id,
        "name": obj.name,
        "description": obj.description,
        "is_active": obj.is_active,
        "account_id": obj.account_id,
        "account_name": f"{obj.account.code} · {obj.account.name}" if obj.account_id and obj.account else None,
    }


async def page(
    db: AsyncSession,
    user: User,
    active: uuid.UUID | None,
    filters: ExpenseFilters,
    number: int,
    size: int,
    overview: bool = False,
) -> dict:
    tenant = allow(user, "expenses")
    branch = await resolve_branch(db, user, None, active)
    repo = ExpenseWorkspaceRepository(db)
    query = repo.filtered(tenant, branch, filters)
    items, total = await repo.records(
        query, 0 if overview else (number - 1) * size, 5 if overview else size
    )
    data = {
        "items": [ExpenseRead.model_validate(i).model_dump() for i in items],
        "total": total,
        "page": number,
        "page_size": size,
        "currency": await get_base_currency(db, tenant),
    }
    if overview:
        data["summary"] = await repo.summary(query.where(Expense.status != "Rejected"))
    return encoded(data)


async def require_record(
    db: AsyncSession,
    user: User,
    active: uuid.UUID | None,
    identity: uuid.UUID,
    action: str = "read",
) -> Expense:
    tenant = allow(user, "expenses", action)
    branch = await resolve_branch(db, user, None, active)
    obj = await ExpenseWorkspaceRepository(db).one(tenant, branch, identity, action != "read")
    if obj is None:
        raise NotFoundError("Expense not found in this branch")
    return obj


async def detail(
    db: AsyncSession,
    user: User,
    active: uuid.UUID | None,
    identity: uuid.UUID,
    history_page: int = 1,
) -> dict:
    obj = await require_record(db, user, active, identity)
    history, total = await ExpenseWorkspaceRepository(db).history(
        user.tenant_id, identity, history_page
    )
    supplier = None
    if obj.supplier_id:
        supplier = await ExpenseWorkspaceRepository(db).supplier_name(
            user.tenant_id, obj.supplier_id
        )
    return encoded(
        {
            "record": ExpenseRead.model_validate(obj).model_dump(),
            "supplier": supplier,
            "history": history,
            "history_total": total,
        }
    )


async def validate_links(db: AsyncSession, tenant: uuid.UUID, data: dict) -> None:
    repo = ExpenseWorkspaceRepository(db)
    for field in ("supplier_id", "account_id", "order_id"):
        identity = data.get(field)
        if not identity:
            continue
        record = await repo.linked_record(tenant, field, identity)
        if record is None:
            raise ValidationError(f"Invalid {field.replace('_id', '')}")
        if field == "account_id" and (record.type not in ("Expense", "Expenses") or not record.is_active):
            raise ValidationError("Choose an active expense account")


async def ensure_category(db: AsyncSession, tenant: uuid.UUID, name: str) -> None:
    repo = ExpenseWorkspaceRepository(db)
    category = await repo.category_by_name(tenant, name)
    if category and not category.is_active:
        raise ValidationError("This expense category is archived")
    if not category:
        db.add(ExpenseCategory(tenant_id=tenant, name=name))
        await db.flush()


async def create(
    db: AsyncSession, user: User, active: uuid.UUID | None, data: ExpenseCreate
) -> ExpenseRead:
    tenant = allow(user, "expenses", "create")
    branch = await resolve_branch(db, user, data.branch_id, active)
    await ReportingRepository(db).lock_tenant(tenant)
    if data.client_reference:
        prior = await ExpenseWorkspaceRepository(db).retry(tenant, data.client_reference)
        if prior:
            for field in (
                "title",
                "amount",
                "expense_date",
                "category",
                "notes",
                "supplier_id",
                "payment_method",
                "reference_number",
                "account_id",
            ):
                if getattr(prior, field) != getattr(data, field):
                    raise ConflictError("Expense retry key was already used with different details")
            if data.currency_code and prior.currency_code != data.currency_code:
                raise ConflictError("Expense retry key was already used with another currency")
            if data.exchange_rate is not None and prior.exchange_rate != data.exchange_rate:
                raise ConflictError("Expense retry key was already used with another exchange rate")
            if prior.branch_id != branch:
                raise ConflictError("Expense retry key was already used in another branch")
            return ExpenseRead.model_validate(prior)
    await validate_links(db, tenant, data.model_dump())
    await ensure_category(db, tenant, data.category)
    if not data.allow_duplicate:
        similar = await cases.find_duplicate(db, tenant, data)
        if similar is not None:
            raise ConflictError(f"Possible duplicate: {similar.reference} ({similar.title}) has the same amount and date. Record it anyway if it is a different expense.")
    created = await lifecycle.create_expense(
        db, tenant, user.id, data.model_copy(update={"branch_id": branch}), user.full_name
    )
    # Small expenses can be approved on the spot (a limit the owner sets); anything that cannot be posted yet just stays pending.
    limit = await cases.auto_approve_limit(db, tenant)
    base = created.base_amount if created.base_amount is not None else created.amount
    if limit is not None and Decimal(str(base)) <= limit:
        try:
            return await lifecycle.approve_expense(db, tenant, created.id, user.id, user.full_name)
        except ValidationError:
            await db.rollback()
    # Waiting for a decision: tell the people who approve expenses.
    from app.modules.accounting.models.expense import Expense
    from app.modules.accounting.service.expense import _tell
    row = await db.get(Expense, created.id)
    if row is not None and row.status == "Pending":
        await _tell(db, row, "expense.submitted", f"Expense {row.reference} waiting for approval", actor=user.id)
        await db.commit()
    return created


async def edit(
    db: AsyncSession, user: User, active: uuid.UUID | None, identity: uuid.UUID, data: ExpenseUpdate
) -> ExpenseRead:
    await ReportingRepository(db).lock_tenant(allow(user, "expenses", "update"))
    obj = await require_record(db, user, active, identity, "update")
    updates = data.model_dump(exclude_unset=True)
    for field in ("title", "amount", "expense_date", "category", "payment_method"):
        if field in updates and updates[field] is None:
            raise ValidationError(f"{field} is required")
    await ReportingRepository(db).lock_tenant(user.tenant_id)
    await validate_links(db, user.tenant_id, updates)
    if data.category and data.category != obj.category:
        await ensure_category(db, user.tenant_id, data.category)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        actor_name=user.full_name,
        action="expense.update",
        entity_type="expense",
        entity_id=str(identity),
        summary=f"Updated expense {obj.reference}",
        changes={"fields": list(updates)},
    )
    return await lifecycle.update_expense(db, user.tenant_id, identity, data)


async def act(
    db: AsyncSession, user: User, active: uuid.UUID | None, identity: uuid.UUID, action: str
):
    await ReportingRepository(db).lock_tenant(
        allow(user, "expenses", "delete" if action == "delete" else "update")
    )
    obj = await require_record(
        db, user, active, identity, "delete" if action == "delete" else "update"
    )
    if action == "delete":
        await record_audit(
            db,
            tenant_id=user.tenant_id,
            actor_user_id=user.id,
            actor_name=user.full_name,
            action="expense.delete",
            entity_type="expense",
            entity_id=str(identity),
            summary=f"Deleted expense {obj.reference}",
        )
        return await lifecycle.delete_expense(db, user.tenant_id, identity)
    handler = lifecycle.approve_expense if action == "approve" else lifecycle.reject_expense
    return await handler(db, user.tenant_id, identity, user.id, user.full_name)


async def _announce(db: AsyncSession, user: User, identity: uuid.UUID, event: str, word: str) -> None:
    """Tell the people the business chose (and whoever recorded it) that an expense was paid or reversed."""
    from app.modules.accounting.models.expense import Expense
    from app.modules.accounting.service.expense import _tell
    row = await db.get(Expense, identity)
    if row is not None:
        await _tell(db, row, event, f"Expense {row.reference} {word}", to={row.created_by} if row.created_by else set(), actor=user.id)
        await db.commit()


async def reverse(
    db: AsyncSession, user: User, active: uuid.UUID | None, identity: uuid.UUID, reason: str
):
    await ReportingRepository(db).lock_tenant(allow(user, "expenses", "approve"))
    await require_record(db, user, active, identity, "update")
    result = await lifecycle.reverse_expense(db, user.tenant_id, identity, user.id, reason, user.full_name)
    await _announce(db, user, identity, "expense.reversed", "reversed")
    return result


async def categories(db: AsyncSession, user: User, number: int, search: str) -> dict:
    tenant = allow(user, "expenses")
    items, total = await ExpenseWorkspaceRepository(db).categories(tenant, number, search)
    return encoded(
        {
            "items": [category_read(i) for i in items],
            "total": total,
            "page": number,
            "page_size": 25,
        }
    )


# Categories most businesses use, offered in one click (names and short descriptions only; each posts to the default
# expense account until an account is chosen for it).
COMMON_CATEGORIES: list[tuple[str, str]] = [
    ("Rent", "Shop, office or warehouse rent"), ("Electricity", "Power bills"), ("Water", "Water bills"),
    ("Internet & Phone", "Airtime, data, internet and phone bills"), ("Salaries & Wages", "Staff pay"),
    ("Transport", "Moving goods and staff, taxis and motos"), ("Fuel", "Fuel for vehicles and generators"),
    ("Office Supplies", "Stationery, printing and small office items"), ("Repairs & Maintenance", "Fixing premises, equipment and vehicles"),
    ("Cleaning", "Cleaning services and supplies"), ("Security", "Guards and security services"),
    ("Marketing & Advertising", "Promotion, ads and printing of marketing material"), ("Bank Charges", "Bank and mobile money fees"),
    ("Taxes & Licences", "Trading licences, permits and local taxes"), ("Insurance", "Insurance premiums"),
    ("Professional Fees", "Accountants, lawyers and consultants"), ("Software & Subscriptions", "Apps and online services"),
    ("Meals & Refreshments", "Staff meals, tea and client refreshments"), ("Travel", "Business travel and accommodation"),
    ("Training", "Courses and staff training"), ("Packaging", "Bags, boxes and wrapping"), ("Other", "Anything that fits nowhere else"),
]


async def common_categories(db: AsyncSession, user: User) -> list[dict]:
    """The common list, each marked when this business already has a category of that name (any letter case)."""
    tenant = allow(user, "expenses")
    have = {n.lower() for n in (await db.execute(select(ExpenseCategory.name).where(ExpenseCategory.tenant_id == tenant))).scalars()}
    return [{"name": n, "description": d, "exists": n.lower() in have} for n, d in COMMON_CATEGORIES]


async def add_common_categories(db: AsyncSession, user: User, names: list[str]) -> dict:
    """Add the chosen common categories this business doesn't have yet; existing ones are left as they are."""
    tenant = allow(user, "expenses", "create")
    await ReportingRepository(db).lock_tenant(tenant)
    known = {n: d for n, d in COMMON_CATEGORIES}
    if any(n not in known for n in names):
        raise ValidationError("Choose categories from the common list")
    have = {n.lower() for n in (await db.execute(select(ExpenseCategory.name).where(ExpenseCategory.tenant_id == tenant))).scalars()}
    added = [n for n in dict.fromkeys(names) if n.lower() not in have]
    for n in added:
        db.add(ExpenseCategory(tenant_id=tenant, name=n, description=known[n], is_active=True))
    if added:
        await record_audit(db, tenant_id=tenant, actor_user_id=user.id, actor_name=user.full_name, action="expense_category.import",
                           entity_type="expense_category", entity_id=None, summary=f"Added {len(added)} common expense categories: {', '.join(added)}"[:240])
    await db.commit()
    return {"added": added, "skipped": [n for n in names if n not in added]}


async def save_category(
    db: AsyncSession, user: User, data: ExpenseCategoryInput, identity: uuid.UUID | None = None
) -> dict:
    tenant = allow(user, "expenses", "update" if identity else "create")
    await ReportingRepository(db).lock_tenant(tenant)
    repo = ExpenseWorkspaceRepository(db)
    name = data.name.strip()
    if not name:
        raise ValidationError("Category name is required")
    duplicate = await repo.category_by_name(tenant, name)
    if duplicate and duplicate.id != identity:
        raise ConflictError("An expense category with this name already exists")
    obj = await repo.category(tenant, identity) if identity else ExpenseCategory(tenant_id=tenant)
    if obj is None:
        raise NotFoundError("Expense category not found")
    if identity and obj.name != name:
        await repo.rename_category(tenant, obj.name, name)
    if data.account_id:
        account = await db.get(Account, data.account_id)
        if account is None or account.tenant_id != tenant or account.type != "Expense" or not account.is_active:
            raise ValidationError("Choose an active expense account for this category")
        from app.modules.accounting.service.pnl_sections import COGS, of
        if of(account) == COGS:
            raise ValidationError("Cost of goods sold accounts are posted by sales, not by expenses; choose another expense account")
    obj.name, obj.description, obj.is_active, obj.account_id = name, data.description, data.is_active, data.account_id
    db.add(obj)
    await db.flush()
    await record_audit(
        db,
        tenant_id=tenant,
        actor_user_id=user.id,
        actor_name=user.full_name,
        action="expense_category.update" if identity else "expense_category.create",
        entity_type="expense_category",
        entity_id=str(obj.id),
        summary=f"Saved expense category {name}",
    )
    await db.refresh(obj, ["account"])
    result = encoded(category_read(obj))
    await db.commit()
    return result


MAX_RECEIPT = 5 * 1024 * 1024


async def attach(
    db: AsyncSession,
    user: User,
    active: uuid.UUID | None,
    identity: uuid.UUID,
    content: bytes,
    filename: str,
) -> dict:
    obj = await require_record(db, user, active, identity, "update")
    if obj.status != "Pending":
        raise ValidationError("Only pending expenses can change receipts")
    if not content or len(content) > MAX_RECEIPT:
        raise ValidationError("Receipt must be between 1 byte and 5 MB")
    kind = (
        "application/pdf"
        if content.startswith(b"%PDF-")
        else "image/png"
        if content.startswith(b"\x89PNG\r\n\x1a\n")
        else "image/jpeg"
        if content.startswith(b"\xff\xd8\xff")
        else None
    )
    if not kind:
        raise ValidationError("Receipt must be a PDF, PNG or JPEG")
    key = uuid.uuid4().hex
    folder = Path(settings.EXPENSE_RECEIPT_DIR).resolve() / str(user.tenant_id)

    def write() -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / key).write_bytes(content)

    await asyncio.to_thread(write)
    previous = obj.receipt_key
    obj.receipt_key, obj.receipt_name, obj.receipt_type = key, Path(filename).name[:255], kind
    try:
        await record_audit(
            db,
            tenant_id=user.tenant_id,
            actor_user_id=user.id,
            actor_name=user.full_name,
            action="expense.receipt",
            entity_type="expense",
            entity_id=str(identity),
            summary=f"Attached receipt to {obj.reference}",
        )
        await db.commit()
    except Exception:
        await asyncio.to_thread((folder / key).unlink, missing_ok=True)
        raise
    if previous:
        await asyncio.to_thread((folder / previous).unlink, missing_ok=True)
    return {"receipt_name": obj.receipt_name, "receipt_type": kind}


async def receipt(db: AsyncSession, user: User, active: uuid.UUID | None, identity: uuid.UUID):
    obj = await require_record(db, user, active, identity)
    if not obj.receipt_key:
        raise NotFoundError("No receipt attached")
    path = Path(settings.EXPENSE_RECEIPT_DIR).resolve() / str(user.tenant_id) / obj.receipt_key
    if not await asyncio.to_thread(path.is_file):
        raise NotFoundError("Receipt file is unavailable")
    return path, obj.receipt_name, obj.receipt_type


async def _reloaded(db: AsyncSession, user: User, identity: uuid.UUID) -> ExpenseRead:
    from app.modules.accounting.repository import ExpenseRepository
    return ExpenseRead.model_validate(await ExpenseRepository(db).get_by_id_for_tenant(user.tenant_id, identity))


async def reclassify(db: AsyncSession, user: User, active: uuid.UUID | None, identity: uuid.UUID, account_id: uuid.UUID, reason: str):
    await ReportingRepository(db).lock_tenant(allow(user, "expenses", "approve"))
    await require_record(db, user, active, identity, "update")
    await validate_links(db, user.tenant_id, {"account_id": account_id})
    await cases.reclassify(db, user, identity, account_id, reason)
    return await _reloaded(db, user, identity)


async def pay(db: AsyncSession, user: User, active: uuid.UUID | None, identity: uuid.UUID, method: str, paid_on):
    await ReportingRepository(db).lock_tenant(allow(user, "expenses", "approve"))
    await require_record(db, user, active, identity, "update")
    await cases.pay(db, user, identity, method, paid_on)
    await _announce(db, user, identity, "expense.paid", "paid")
    return await _reloaded(db, user, identity)


async def refund(db: AsyncSession, user: User, active: uuid.UUID | None, identity: uuid.UUID, data):
    await ReportingRepository(db).lock_tenant(allow(user, "expenses", "approve"))
    await require_record(db, user, active, identity, "update")
    await cases.refund(db, user, identity, data.amount, data.method, data.reason, data.received_on)
    return await _reloaded(db, user, identity)


async def get_settings(db: AsyncSession, user: User) -> dict:
    tenant = allow(user, "expenses")
    limit = await cases.auto_approve_limit(db, tenant)
    return {"auto_approve_below": str(limit) if limit is not None else None}


async def save_settings(db: AsyncSession, user: User, value) -> dict:
    allow(user, "expenses", "approve")
    if not user.is_superuser and (user.role or "").lower() not in ("admin", "owner", "owner/ceo"):
        raise ValidationError("Only owners and administrators set the automatic approval limit")
    return await cases.set_auto_approve_limit(db, user, value)


async def recurring_list(db: AsyncSession, user: User) -> list[dict]:
    tenant = allow(user, "expenses")
    return [encoded({c.name: getattr(r, c.name) for c in r.__table__.columns}) for r in await cases.list_recurring(db, tenant)]


async def recurring_create(db: AsyncSession, user: User, data) -> dict:
    allow(user, "expenses", "create")
    await ensure_category(db, user.tenant_id, data.category)
    await validate_links(db, user.tenant_id, data.model_dump())
    row = await cases.create_recurring(db, user, data.model_dump())
    return encoded({c.name: getattr(row, c.name) for c in row.__table__.columns})


async def recurring_toggle(db: AsyncSession, user: User, identity: uuid.UUID) -> dict:
    allow(user, "expenses", "update")
    row = await cases.toggle_recurring(db, user, identity)
    return {"id": str(row.id), "is_active": row.is_active}


async def recurring_run(db: AsyncSession, user: User) -> dict:
    allow(user, "expenses", "create")
    return await cases.run_due(db, user)
