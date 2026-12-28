import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.modules.inventory.data.category_templates import CATEGORY_TEMPLATES
from app.modules.inventory.models.category import Category
from app.modules.inventory.repository import CategoryRepository
from app.modules.inventory.schemas import (
    CategoryCreate,
    CategoryImportResult,
    CategoryRead,
    CategoryTemplateRead,
    CategoryTemplatesRead,
    CategoryUpdate,
)
from app.modules.tenants.industry_catalogue import load_catalogue
from app.modules.tenants.onboarding import suggested_template
from app.modules.tenants.repository import TenantRepository


async def get_category(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> CategoryRead:
    obj = await CategoryRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Category not found")
    return CategoryRead.model_validate(obj)


async def list_categories(db: AsyncSession, tenant_id: uuid.UUID, offset: int = 0, limit: int = 20) -> list[CategoryRead]:
    items = await CategoryRepository(db).list_for_tenant(tenant_id, offset, limit)
    return [CategoryRead.model_validate(i) for i in items]


async def count_categories(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    return await CategoryRepository(db).count_for_tenant(tenant_id)


async def create_category(db: AsyncSession, tenant_id: uuid.UUID, data: CategoryCreate) -> CategoryRead:
    obj = Category(tenant_id=tenant_id, **data.model_dump())
    obj = await CategoryRepository(db).save(obj)
    await db.commit()
    return CategoryRead.model_validate(obj)


async def update_category(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID, data: CategoryUpdate) -> CategoryRead:
    obj = await CategoryRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Category not found")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(obj, field, value)
    obj = await CategoryRepository(db).save(obj)
    await db.commit()
    return CategoryRead.model_validate(obj)


async def delete_category(db: AsyncSession, tenant_id: uuid.UUID, id: uuid.UUID) -> None:
    obj = await CategoryRepository(db).get_by_id_for_tenant(tenant_id, id)
    if obj is None:
        raise NotFoundError("Category not found")
    await CategoryRepository(db).delete(obj)
    await db.commit()


async def get_category_templates(db: AsyncSession, tenant_id: uuid.UUID) -> CategoryTemplatesRead:
    tenant = await TenantRepository(db).get(tenant_id)
    existing = await CategoryRepository(db).list_all_for_tenant(tenant_id)

    return CategoryTemplatesRead(
        tenant_industry=tenant.industry if tenant else None,
        suggested_template_id=suggested_template(tenant.industry, tenant.business_kind, await load_catalogue(db)) if tenant else None,
        existing=[c.name for c in existing],
        templates=[CategoryTemplateRead.model_validate(t) for t in CATEGORY_TEMPLATES],
    )


def category_key(name: str) -> str:
    """The name as a duplicate check sees it: capitals, spacing, "&"/"and" and plurals don't make a different category
    ("Battery" = "Batteries", "Pens & Pencils" = "pen and pencil"). Used only to compare; names are stored as typed."""
    import re
    words = re.sub(r"[^a-z0-9]+", " ", name.lower().replace("&", " and ")).split()

    def singular(w: str) -> str:
        if len(w) > 4 and w.endswith("ies"):
            return w[:-3] + "y"
        if len(w) > 4 and w.endswith(("ches", "shes", "xes", "zes")):
            return w[:-2]
        if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
            return w[:-1]
        return w
    return " ".join(singular(w) for w in words)


async def import_categories(db: AsyncSession, tenant_id: uuid.UUID, names: list[str]) -> CategoryImportResult:
    """Create the chosen categories this business doesn't have yet. Existing categories (and their IDs and products) are never
    touched; a name that is the same category written differently is skipped. Safe to run again: nothing is created twice."""
    existing = await CategoryRepository(db).list_all_for_tenant(tenant_id)
    existing_keys = {category_key(c.name) for c in existing}

    created: list[CategoryRead] = []
    skipped: list[str] = []
    for raw_name in names:
        name = " ".join(raw_name.split())
        key = category_key(name)
        if not key or key in existing_keys:
            skipped.append(raw_name)
            continue
        obj = Category(tenant_id=tenant_id, name=name)
        obj = await CategoryRepository(db).save(obj)
        created.append(CategoryRead.model_validate(obj))
        existing_keys.add(key)

    await db.commit()
    return CategoryImportResult(created=created, skipped=skipped)
