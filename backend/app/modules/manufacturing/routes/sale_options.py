"""Sale options of a manufactured product (Refill, New container). Mounted in the manufacturing router, so a business without
Manufacturing is refused before these run; the service checks it again."""
import uuid

from fastapi import APIRouter, Body, Request

from app.core.deps import ActiveBranchId, CurrentUser, DbSession
from app.core.exceptions import ForbiddenError, ValidationError
from app.core.response import success_response
from app.modules.manufacturing.service import sale_options as service

router = APIRouter(tags=["Manufacturing - Sale options"])

# Reading: whoever manages recipes or products. Changing: whoever may change recipes or products. The till's list: anyone who sells.
READ = ("bom:read", "items:read", "products:read")
WRITE = {"POST": ("bom:create", "bom:update", "items:update", "products:update"), "PATCH": ("bom:update", "items:update", "products:update"),
         "DELETE": ("bom:delete", "items:delete", "products:delete")}
TILL = ("pos:read", "pos:create", "orders:create", "orders:read")


def _allow(user, needed: tuple[str, ...]) -> None:
    if user.tenant_id is None:
        raise ValidationError("This account has no business.")
    if user.is_superuser or (user.role or "").lower() in ("admin", "owner"):
        return
    held = set(user.permissions_names or [])
    if not held & set(needed):
        raise ForbiddenError(f"Permission required: {needed[0]}")


@router.get("/manufacturing/sale-options/till")
async def till_options(db: DbSession, current_user: CurrentUser, active_branch: ActiveBranchId):
    _allow(current_user, TILL + READ)
    from app.modules.inventory.service.branch_stock import selling_warehouse
    warehouse = await selling_warehouse(db, current_user.tenant_id, active_branch or getattr(current_user, "branch_id", None))
    return success_response(data=await service.for_till(db, current_user.tenant_id, warehouse), message="Sale options retrieved")


@router.get("/manufacturing/sale-options/short-sales")
async def short_sales(db: DbSession, current_user: CurrentUser):
    """The short-stock report: refills and exchanges sold while a material showed short, and materials now below zero. Staff see their own
    branch; the Owner, Admins and the Operations Manager see every branch."""
    _allow(current_user, READ)
    from app.core.branches import sees_every_branch
    branches = None if sees_every_branch(current_user) else [b for b in [getattr(current_user, "branch_id", None)] if b]
    return success_response(data=await service.short_sales(db, current_user.tenant_id, branches), message="Short-stock sales retrieved")


@router.get("/manufacturing/products/{product_id}/sale-options")
async def list_options(product_id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _allow(current_user, READ)
    return success_response(data=await service.list_for_product(db, current_user.tenant_id, product_id), message="Sale options retrieved")


@router.post("/manufacturing/products/{product_id}/sale-options")
async def create_option(product_id: uuid.UUID, request: Request, db: DbSession, current_user: CurrentUser, data: dict = Body(...)):
    _allow(current_user, WRITE[request.method])
    return success_response(data=await service.create_option(db, current_user, product_id, data), message="Sale option added", status_code=201)


@router.patch("/manufacturing/sale-options/{option_id}")
async def update_option(option_id: uuid.UUID, request: Request, db: DbSession, current_user: CurrentUser, data: dict = Body(...)):
    _allow(current_user, WRITE[request.method])
    return success_response(data=await service.update_option(db, current_user, option_id, data), message="Sale option saved")


@router.delete("/manufacturing/sale-options/{option_id}")
async def delete_option(option_id: uuid.UUID, request: Request, db: DbSession, current_user: CurrentUser):
    _allow(current_user, WRITE[request.method])
    result = await service.delete_option(db, current_user, option_id)
    return success_response(data=result, message="Sale option archived" if result.get("outcome") == "archived" else "Sale option deleted")
