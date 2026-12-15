import uuid

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.manufacturing import service
from app.modules.manufacturing.schemas import BomCreate, BomUpdate


async def bom_access(request: Request, user: CurrentUser):
    action = {"GET": "read", "POST": "create", "PATCH": "update", "DELETE": "delete"}[request.method]
    if request.url.path.endswith("/approve") or request.url.path.endswith("/activate") or request.url.path.endswith("/archive"):
        action = "approve"
    elif request.method == "POST" and request.url.path.endswith("/copy"):
        action = "create"
    await require_permission(f"bom:{action}")(user)


router = APIRouter(tags=["Manufacturing - Bill of Materials"], dependencies=[Depends(bom_access)])


def _require_tenant(tenant_id) -> None:
    if tenant_id is None:
        raise ValidationError("This account has no tenant.")


@router.get("/manufacturing/boms")
async def list_boms(
    db: DbSession, current_user: CurrentUser, page_params: PageQuery,
    product_id: uuid.UUID | None = Query(None), status: str | None = Query(None),
):
    _require_tenant(current_user.tenant_id)
    items = await service.list_boms(
        db, current_user.tenant_id, page_params.offset, page_params.limit, product_id, status
    )
    total = await service.count_boms(db, current_user.tenant_id, product_id, status)
    return paginated_response(
        items=[i.model_dump() for i in items], total=total,
        page=page_params.page, page_size=page_params.page_size,
        message="Bills of materials retrieved successfully",
    )


@router.post("/manufacturing/boms")
async def create_bom(data: BomCreate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.create_bom(db, current_user.tenant_id, data, current_user.id)
    return success_response(
        data=obj.model_dump(), message="Bill of materials created successfully", status_code=201
    )


@router.get("/manufacturing/boms/{id}")
async def get_bom(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.get_bom(db, current_user.tenant_id, id)
    return success_response(data=obj.model_dump(), message="Bill of materials retrieved successfully")


@router.patch("/manufacturing/boms/{id}")
async def update_bom(id: uuid.UUID, data: BomUpdate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.update_bom(db, current_user.tenant_id, id, data)
    return success_response(data=obj.model_dump(), message="Bill of materials updated successfully")


@router.post("/manufacturing/boms/{id}/approve")
async def approve_bom(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    from app.core.sod import is_owner_role as is_owner
    obj = await service.approve_bom(db, current_user.tenant_id, id, current_user.id, is_owner(current_user))
    return success_response(data=obj.model_dump(), message="Bill of materials approved successfully")


@router.delete("/manufacturing/boms/{id}")
async def delete_bom(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    await service.delete_bom(db, current_user.tenant_id, id)
    return success_response(message="Bill of materials deleted successfully")


async def _bom_model(db, tenant_id, id: uuid.UUID):
    from app.core.exceptions import NotFoundError
    from app.modules.manufacturing.models.bom import BillOfMaterial
    bom = await db.get(BillOfMaterial, id)
    if bom is None or bom.tenant_id != tenant_id:
        raise NotFoundError("Bill of materials not found")
    return bom


@router.get("/manufacturing/boms/{id}/cost")
async def bom_cost(id: uuid.UUID, db: DbSession, current_user: CurrentUser, quantity: float = Query(1, gt=0)):
    """Material cost of making `quantity` units with this recipe, rolled up through sub-assemblies (cost figures are hidden from people
    without cost visibility, as everywhere)."""
    from decimal import Decimal

    from app.modules.manufacturing.service.bom_engine import cost_estimate
    _require_tenant(current_user.tenant_id)
    bom = await _bom_model(db, current_user.tenant_id, id)
    return success_response(data=await cost_estimate(db, current_user.tenant_id, bom, Decimal(str(quantity))), message="Cost estimate")


@router.get("/manufacturing/boms/{id}/explode")
async def bom_explode(id: uuid.UUID, db: DbSession, current_user: CurrentUser, quantity: float = Query(1, gt=0)):
    """Every purchased material needed for `quantity` units, sub-assemblies followed down."""
    from decimal import Decimal

    from app.modules.manufacturing.service.bom_engine import explode
    _require_tenant(current_user.tenant_id)
    bom = await _bom_model(db, current_user.tenant_id, id)
    needs = await explode(db, current_user.tenant_id, bom, Decimal(str(quantity)))
    return success_response(data=[{"product_id": n.product_id, "name": n.name, "quantity": n.quantity, "wastage": n.wastage, "level": n.level,
                                   "via": n.via} for n in needs], message="Materials needed")



class BomCopy(BaseModel):
    product_id: uuid.UUID | None = None  # another product: a duplicate; empty: the next version of the same recipe
    name: str | None = None


@router.post("/manufacturing/boms/{id}/copy")
async def copy_bom(id: uuid.UUID, data: BomCopy, db: DbSession, current_user: CurrentUser):
    from app.modules.manufacturing.service.bom import copy_bom as copy
    _require_tenant(current_user.tenant_id)
    obj = await copy(db, current_user.tenant_id, id, product_id=data.product_id, name=data.name, actor_id=current_user.id)
    return success_response(data=obj.model_dump(), message="New draft created", status_code=201)


@router.post("/manufacturing/boms/{id}/archive")
async def archive_bom(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    from app.modules.manufacturing.service.bom import archive_bom as archive
    _require_tenant(current_user.tenant_id)
    return success_response(data=(await archive(db, current_user.tenant_id, id, False, current_user.id)).model_dump(), message="Recipe deactivated")


@router.post("/manufacturing/boms/{id}/activate")
async def activate_bom(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    from app.modules.manufacturing.service.bom import archive_bom as archive
    _require_tenant(current_user.tenant_id)
    return success_response(data=(await archive(db, current_user.tenant_id, id, True, current_user.id)).model_dump(), message="Recipe reactivated")
