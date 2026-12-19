"""Packaging & Units: the packages each product is bought, sold and counted in."""
import uuid

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.core.deps import CurrentUser, DbSession
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.inventory.service import packaging as svc

router = APIRouter(tags=["Inventory - Packaging"])


def _tenant(user) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant.")
    return user.tenant_id


class PackageIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    unit_id: uuid.UUID | None = None
    units_per_package: float = Field(gt=0, le=1_000_000, allow_inf_nan=False)
    barcode: str | None = Field(None, max_length=100)
    retail_price: float | None = Field(None, ge=0, allow_inf_nan=False)
    wholesale_price: float | None = Field(None, ge=0, allow_inf_nan=False)
    wholesale_min_qty: float | None = Field(None, gt=0, allow_inf_nan=False)
    is_purchase_default: bool = False
    can_sell: bool = True
    can_purchase: bool = True


class PackagePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    unit_id: uuid.UUID | None = None
    units_per_package: float | None = Field(None, gt=0, le=1_000_000, allow_inf_nan=False)
    barcode: str | None = Field(None, max_length=100)
    retail_price: float | None = Field(None, ge=0, allow_inf_nan=False)
    wholesale_price: float | None = Field(None, ge=0, allow_inf_nan=False)
    wholesale_min_qty: float | None = Field(None, gt=0, allow_inf_nan=False)
    is_purchase_default: bool | None = None
    can_sell: bool | None = None
    can_purchase: bool | None = None


@router.get("/inventory/packaging")
async def packaging_overview(db: DbSession, user: CurrentUser, page: PageQuery, search: str | None = Query(None, max_length=100), only_packaged: bool = False):
    rows, total = await svc.overview(db, _tenant(user), search=search, offset=page.offset, limit=page.limit, only_packaged=only_packaged)
    return paginated_response(items=rows, total=total, page=page.page, page_size=page.page_size, message="Packaging retrieved")


@router.get("/inventory/products/{product_id}/packaging")
async def product_packaging(product_id: uuid.UUID, db: DbSession, user: CurrentUser, include_archived: bool = False):
    return success_response(data=await svc.list_for_product(db, _tenant(user), product_id, include_archived), message="Packaging retrieved")


@router.post("/inventory/products/{product_id}/packaging", status_code=201)
async def add_package(product_id: uuid.UUID, data: PackageIn, db: DbSession, user: CurrentUser):
    return success_response(data=await svc.create(db, _tenant(user), user, product_id, data.model_dump()), message="Package added", status_code=201)


@router.patch("/inventory/products/{product_id}/packaging/{packaging_id}")
async def change_package(product_id: uuid.UUID, packaging_id: uuid.UUID, data: PackagePatch, db: DbSession, user: CurrentUser):
    changes = data.model_dump(exclude_unset=True)
    for key in ("name", "units_per_package", "is_purchase_default", "can_sell", "can_purchase"):
        if key in changes and changes[key] is None:
            changes.pop(key)  # "not given"; prices, unit and barcode may be cleared with null
    return success_response(data=await svc.update(db, _tenant(user), user, product_id, packaging_id, changes), message="Package updated")


@router.post("/inventory/products/{product_id}/packaging/{packaging_id}/archive")
async def archive_package(product_id: uuid.UUID, packaging_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return success_response(data=await svc.set_active(db, _tenant(user), user, product_id, packaging_id, False), message="Package archived")


@router.post("/inventory/products/{product_id}/packaging/{packaging_id}/restore")
async def restore_package(product_id: uuid.UUID, packaging_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return success_response(data=await svc.set_active(db, _tenant(user), user, product_id, packaging_id, True), message="Package restored")


@router.delete("/inventory/products/{product_id}/packaging/{packaging_id}")
async def delete_package(product_id: uuid.UUID, packaging_id: uuid.UUID, db: DbSession, user: CurrentUser):
    """Never used: deleted. Used on past records: archived instead (they keep its size and price)."""
    data = await svc.delete(db, _tenant(user), user, product_id, packaging_id)
    return success_response(data=data, message="Package deleted" if data["outcome"] == "deleted" else "Package archived: it is used on past records")
