import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.core.deps import ActiveBranchId, CurrentUser, DbSession, require_permission
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.manufacturing import service
from app.modules.manufacturing.schemas import ProductionOrderCreate, ProductionOrderUpdate
from app.modules.manufacturing.schemas.production_order import (
    FinishOrder,
    MaterialIssue,
    MaterialReturn,
    OutputRun,
    ProductionAction,
    ProductionCompletion,
)

# Who may move a work order along: the people planning and running it, while approving, reconciling and closing are supervisor decisions.
LIFECYCLE = {"submit": "update", "start": "update", "complete": "update", "cancel": "update",
             "approve": "approve", "reconcile": "approve", "close": "approve",
             # newer workflows (each also needs its switch in Manufacturing › Settings, checked by the service)
             "preview": "create", "outputs": "update", "finish": "update", "issues": "update", "returns": "update", "pause": "update", "resume": "update"}


async def production_access(request: Request, db: DbSession, current_user: CurrentUser, branch: ActiveBranchId):
    action = {"GET": "read", "POST": "create", "PATCH": "update", "DELETE": "delete"}[request.method]
    step = request.url.path.rstrip("/").rsplit("/", 1)[-1]
    if request.method == "POST" and step in LIFECYCLE:
        action = LIFECYCLE[step]
    body: dict = {}
    if request.method == "PATCH":
        # Read before the body is validated: anything that isn't a JSON object is left to the schema to refuse.
        try:
            raw = await request.json()
        except ValueError:
            raw = None
        body = raw if isinstance(raw, dict) else {}
    if "branch_id" in body:
        from app.core.exceptions import ValidationError
        from app.modules.accounting.service.workspace import resolve_branch
        target = body["branch_id"]
        try:
            target_id = uuid.UUID(str(target)) if target else None
        except ValueError as exc:
            raise ValidationError("Select a valid branch.", field_errors={"branch_id": ["Select a valid branch."]}) from exc
        await resolve_branch(db, current_user, target_id, branch)
    if body.get("status") == "Completed":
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


# ── Newer workflows: output runs, finishing, issuing and returning materials ──

@router.get("/manufacturing/orders/{id}/runs")
async def production_runs(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    """The order's output runs, material moves (issued, consumed, wasted, damaged, returned), cost entries and work in progress."""
    from app.modules.manufacturing.service.execution import runs_of
    _require_tenant(current_user.tenant_id)
    return success_response(data=await runs_of(db, current_user.tenant_id, id), message="Production runs")


@router.post("/manufacturing/orders/{id}/outputs")
async def record_output(id: uuid.UUID, data: OutputRun, db: DbSession, current_user: CurrentUser):
    """Record one output run (partial production); `finish` makes it the last one."""
    from app.modules.manufacturing.service.execution import record_run
    from app.modules.manufacturing.service.settings import require
    _require_tenant(current_user.tenant_id)
    if not data.finish:
        await require(db, current_user.tenant_id, "partial_production")
    await record_run(db, current_user.tenant_id, id, data, current_user)
    obj = await service.get_production_order(db, current_user.tenant_id, id)
    return success_response(data=obj.model_dump(), message="Production completed" if data.finish else "Output recorded")


@router.post("/manufacturing/orders/{id}/finish")
async def finish_order(id: uuid.UUID, data: FinishOrder, db: DbSession, current_user: CurrentUser):
    from app.modules.manufacturing.service.execution import finish_order as finish
    _require_tenant(current_user.tenant_id)
    await finish(db, current_user.tenant_id, id, data.cancel_reason, current_user)
    obj = await service.get_production_order(db, current_user.tenant_id, id)
    return success_response(data=obj.model_dump(), message="Production completed")


@router.post("/manufacturing/orders/{id}/issues")
async def issue_materials(id: uuid.UUID, data: MaterialIssue, db: DbSession, current_user: CurrentUser):
    from app.modules.manufacturing.service.execution import issue_materials as issue
    _require_tenant(current_user.tenant_id)
    await issue(db, current_user.tenant_id, id, data, current_user)
    obj = await service.get_production_order(db, current_user.tenant_id, id)
    return success_response(data=obj.model_dump(), message="Materials issued")


@router.post("/manufacturing/orders/{id}/returns")
async def return_materials(id: uuid.UUID, data: MaterialReturn, db: DbSession, current_user: CurrentUser):
    from app.modules.manufacturing.service.execution import return_materials as give_back
    _require_tenant(current_user.tenant_id)
    await give_back(db, current_user.tenant_id, id, data, current_user)
    obj = await service.get_production_order(db, current_user.tenant_id, id)
    return success_response(data=obj.model_dump(), message="Materials returned")


@router.post("/manufacturing/orders/{id}/pause")
async def pause_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser, data: ProductionAction):
    _require_tenant(current_user.tenant_id)
    obj = await service.pause_production_order(db, current_user.tenant_id, id, current_user.id, data.reason)
    return success_response(data=obj.model_dump(), message="Production paused")


@router.post("/manufacturing/orders/{id}/resume")
async def resume_order(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.resume_production_order(db, current_user.tenant_id, id, current_user.id)
    return success_response(data=obj.model_dump(), message="Production resumed")


class OrderPreview(BaseModel):
    product_id: uuid.UUID
    quantity: int = Field(gt=0)
    bom_id: uuid.UUID | None = None
    production_warehouse_id: uuid.UUID | None = None


@router.post("/manufacturing/orders/preview")
async def preview_order(data: OrderPreview, db: DbSession, current_user: CurrentUser, branch: ActiveBranchId):
    """Materials and estimated cost of a work order before creating it (the creation wizard)."""
    from app.modules.manufacturing.service.execution import preview
    _require_tenant(current_user.tenant_id)
    return success_response(data=await preview(db, current_user.tenant_id, product_id=data.product_id, quantity=data.quantity, bom_id=data.bom_id,
                                                branch_id=branch, warehouse_id=data.production_warehouse_id), message="Preview")


@router.get("/manufacturing/orders/{id}/activity")
async def order_activity(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    from app.modules.manufacturing.service.execution import activity
    _require_tenant(current_user.tenant_id)
    return success_response(data=await activity(db, current_user.tenant_id, id), message="Activity")


@router.get("/manufacturing/orders/{id}/batches")
async def order_batches(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    from app.modules.manufacturing.service.execution import order_batches as batches
    _require_tenant(current_user.tenant_id)
    return success_response(data=await batches(db, current_user.tenant_id, id), message="Batches")
