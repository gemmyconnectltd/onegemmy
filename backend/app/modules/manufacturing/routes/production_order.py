import uuid

from fastapi import APIRouter, Depends, Request

from app.core.deps import ActiveBranchId, CurrentUser, DbSession, require_permission
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.manufacturing import service
from app.modules.manufacturing.schemas import ProductionOrderCreate, ProductionOrderUpdate
from app.modules.manufacturing.schemas.production_order import (
    ProductionAction,
    ProductionCompletion,
)

# Who may move a work order along: the people planning and running it, while approving, reconciling and closing are supervisor decisions.
LIFECYCLE = {"submit": "update", "start": "update", "complete": "update", "cancel": "update",
             "approve": "approve", "reconcile": "approve", "close": "approve"}


async def production_access(request: Request, db: DbSession, current_user: CurrentUser, branch: ActiveBranchId):
    action = {"GET": "read", "POST": "create", "PATCH": "update", "DELETE": "delete"}[request.method]
    step = request.url.path.rstrip("/").rsplit("/", 1)[-1]
    if request.method == "POST" and step in LIFECYCLE:
        action = LIFECYCLE[step]
    if request.method == "PATCH" and "branch_id" in (await request.json()):
        from app.modules.accounting.service.workspace import resolve_branch
        target = (await request.json())["branch_id"]
        await resolve_branch(db, current_user, uuid.UUID(target) if target else None, branch)
    if request.method == "PATCH" and (await request.json()).get("status") == "Completed":
        await require_permission("work_orders:approve")(current_user)
    await require_permission(f"work_orders:{action}")(current_user)
    if request.path_params.get("id"):
        from app.core.exceptions import ForbiddenError
        from app.modules.manufacturing.repository import ProductionOrderRepository
        order = await ProductionOrderRepository(db).get_by_id_for_tenant(current_user.tenant_id, uuid.UUID(request.path_params["id"]))
        if order and branch and order.branch_id != branch:
            raise ForbiddenError("This production order belongs to another branch")


router = APIRouter(tags=["Manufacturing - Production Orders"], dependencies=[Depends(production_access)])


def _require_tenant(tenant_id) -> None:
    if tenant_id is None:
        raise ValidationError("This account has no tenant.")


@router.get("/manufacturing/orders")
async def list_production_orders(db: DbSession, current_user: CurrentUser, page_params: PageQuery, branch: ActiveBranchId):
    _require_tenant(current_user.tenant_id)
    items = await service.list_production_orders(db, current_user.tenant_id, page_params.offset, page_params.limit, branch)
    total = await service.count_production_orders(db, current_user.tenant_id, branch)
    return paginated_response(items=[i.model_dump() for i in items], total=total, page=page_params.page, page_size=page_params.page_size, message="Production orders retrieved successfully")


@router.post("/manufacturing/orders")
async def create_production_order(data: ProductionOrderCreate, db: DbSession, current_user: CurrentUser, branch: ActiveBranchId):
    _require_tenant(current_user.tenant_id)
    from app.modules.accounting.service.workspace import resolve_branch
    branch = await resolve_branch(db, current_user, data.branch_id, branch)
    obj = await service.create_production_order(db, current_user.tenant_id, data, branch, actor_id=current_user.id)
    return success_response(data=obj.model_dump(), message="Production order created successfully", status_code=201)


@router.get("/manufacturing/orders/{id}")
async def get_production_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.get_production_order(db, current_user.tenant_id, id)
    return success_response(data=obj.model_dump(), message="Production order retrieved successfully")


@router.patch("/manufacturing/orders/{id}")
async def update_production_order(id: uuid.UUID, data: ProductionOrderUpdate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.update_production_order(db, current_user.tenant_id, id, data)
    return success_response(data=obj.model_dump(), message="Production order updated successfully")


@router.post("/manufacturing/orders/{id}/submit")
async def submit_production_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.submit_production_order(db, current_user.tenant_id, id, current_user.id)
    return success_response(data=obj.model_dump(), message="Work order submitted for approval")


@router.post("/manufacturing/orders/{id}/approve")
async def approve_production_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.approve_production_order(db, current_user.tenant_id, id, current_user)
    return success_response(data=obj.model_dump(), message="Work order approved and materials reserved")


@router.post("/manufacturing/orders/{id}/start")
async def start_production_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.start_production_order(db, current_user.tenant_id, id, current_user.id)
    return success_response(data=obj.model_dump(), message="Production started")


@router.post("/manufacturing/orders/{id}/complete")
async def complete_production_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser, data: ProductionCompletion | None = None):
    _require_tenant(current_user.tenant_id)
    obj = await service.complete_production_order(db, current_user.tenant_id, id, data, current_user)
    return success_response(data=obj.model_dump(), message="Production completed; output is waiting for quality release", status_code=200)


@router.post("/manufacturing/orders/{id}/reconcile")
async def reconcile_production_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser, data: ProductionAction | None = None):
    _require_tenant(current_user.tenant_id)
    obj = await service.reconcile_production_order(db, current_user.tenant_id, id, current_user, data.reason if data else None)
    return success_response(data=obj.model_dump(), message="Work order reconciled")


@router.post("/manufacturing/orders/{id}/close")
async def close_production_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.close_production_order(db, current_user.tenant_id, id, current_user.id)
    return success_response(data=obj.model_dump(), message="Work order closed")


@router.post("/manufacturing/orders/{id}/cancel")
async def cancel_production_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser, data: ProductionAction | None = None):
    _require_tenant(current_user.tenant_id)
    obj = await service.cancel_production_order(db, current_user.tenant_id, id, current_user.id, data.reason if data else None)
    return success_response(data=obj.model_dump(), message="Work order cancelled")


@router.delete("/manufacturing/orders/{id}")
async def delete_production_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    await service.delete_production_order(db, current_user.tenant_id, id)
    return success_response(message="Production order deleted successfully")
