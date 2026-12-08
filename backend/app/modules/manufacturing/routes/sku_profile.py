import uuid

from fastapi import APIRouter, Depends, Query, Request

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.manufacturing import service
from app.modules.manufacturing.schemas import (
    SkuProfileCreate,
    SkuProfileUpdate,
)


async def sku_access(request: Request, user: CurrentUser):
    action = {"GET": "read", "POST": "create", "PATCH": "update", "DELETE": "delete"}[request.method]
    await require_permission(f"bom:{action}")(user)


router = APIRouter(
    tags=["Manufacturing - SKU Profiles"], dependencies=[Depends(sku_access)]
)


def _require_tenant(tenant_id) -> None:
    if tenant_id is None:
        raise ValidationError("This account has no tenant.")


@router.get("/manufacturing/sku-profiles")
async def list_sku_profiles(
    db: DbSession, current_user: CurrentUser, page_params: PageQuery,
    is_active: bool | None = Query(None),
):
    _require_tenant(current_user.tenant_id)
    items = await service.list_sku_profiles(
        db, current_user.tenant_id, page_params.offset, page_params.limit, is_active
    )
    total = await service.count_sku_profiles(db, current_user.tenant_id, is_active)
    return paginated_response(
        items=[i.model_dump() for i in items], total=total,
        page=page_params.page, page_size=page_params.page_size,
        message="SKU profiles retrieved successfully",
    )


@router.post("/manufacturing/sku-profiles")
async def create_sku_profile(
    data: SkuProfileCreate, db: DbSession, current_user: CurrentUser
):
    _require_tenant(current_user.tenant_id)
    obj = await service.create_sku_profile(db, current_user.tenant_id, data)
    return success_response(
        data=obj.model_dump(), message="SKU profile created successfully", status_code=201
    )


@router.get("/manufacturing/sku-profiles/{id}")
async def get_sku_profile(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.get_sku_profile(db, current_user.tenant_id, id)
    return success_response(data=obj.model_dump(), message="SKU profile retrieved successfully")


@router.patch("/manufacturing/sku-profiles/{id}")
async def update_sku_profile(
    id: uuid.UUID, data: SkuProfileUpdate, db: DbSession, current_user: CurrentUser
):
    _require_tenant(current_user.tenant_id)
    obj = await service.update_sku_profile(db, current_user.tenant_id, id, data)
    return success_response(data=obj.model_dump(), message="SKU profile updated successfully")


@router.delete("/manufacturing/sku-profiles/{id}")
async def delete_sku_profile(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    await service.delete_sku_profile(db, current_user.tenant_id, id)
    return success_response(message="SKU profile deleted successfully")
