import uuid

from fastapi import APIRouter

from app.core.deps import CurrentUser, DbSession
from app.core.exceptions import ForbiddenError, ValidationError
from app.core.pagination import PageQuery
from app.core.period import PeriodQuery
from app.core.response import paginated_response, success_response
from app.modules.inventory import service
from app.modules.inventory.schemas import StockTransferCreate, StockTransferUpdate

router = APIRouter(tags=["Inventory - Stock Transfers"])


def _require_tenant(tenant_id) -> None:
    if tenant_id is None:
        raise ValidationError("This account has no tenant. Log in as a tenant user.")


def _my_branches(user) -> list[uuid.UUID] | None:
    """The branches a restricted person may see transfers for; None means every branch."""
    from app.modules.inventory.service.branch_stock import restricted_branches
    return restricted_branches(user)


async def _warehouse_branches(db, tenant_id: uuid.UUID, *ids: uuid.UUID | None) -> list[uuid.UUID | None]:
    from app.modules.inventory.models.warehouse import Warehouse
    out = []
    for wid in ids:
        w = await db.get(Warehouse, wid) if wid else None
        out.append(w.branch_id if w is not None and w.tenant_id == tenant_id else None)
    return out


async def _ends(db, tenant_id: uuid.UUID, obj) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """(sending branch, receiving branch) of a transfer: its warehouses' branches, or the branch fields of older branch-only transfers."""
    if obj.from_warehouse_id or obj.to_warehouse_id:
        source, destination = await _warehouse_branches(db, tenant_id, obj.from_warehouse_id, obj.to_warehouse_id)
        return source or obj.from_branch_id, destination or obj.to_branch_id
    return obj.from_branch_id, obj.to_branch_id


@router.get("/inventory/transfers/destinations")
async def transfer_destinations(db: DbSession, current_user: CurrentUser, locations: bool = False):
    """Every active branch of the business, by name only: a branch-restricted person may send stock TO any branch. With locations=true,
    every active stock location instead (name, branch and kind only, no quantities), so they can pick where in that branch it goes."""
    _require_tenant(current_user.tenant_id)
    from sqlalchemy import select

    from app.modules.tenants.models import Branch
    if locations:
        from app.modules.inventory.models.warehouse import Warehouse
        found = (await db.execute(select(Warehouse.id, Warehouse.name, Warehouse.branch_id, Branch.name, Warehouse.kind)
                                  .outerjoin(Branch, Branch.id == Warehouse.branch_id)
                                  .where(Warehouse.tenant_id == current_user.tenant_id, Warehouse.is_active.is_(True))
                                  .order_by(Branch.name.nulls_last(), Warehouse.name))).all()
        return success_response(data=[{"id": str(i), "name": n, "branch_id": str(b) if b else None, "branch_name": bn, "kind": k} for i, n, b, bn, k in found],
                                message="Destinations retrieved successfully")
    rows = (await db.execute(select(Branch.id, Branch.name).where(Branch.tenant_id == current_user.tenant_id, Branch.status == "active").order_by(Branch.name))).all()
    return success_response(data=[{"id": str(i), "name": n} for i, n in rows], message="Destinations retrieved successfully")


@router.get("/inventory/transfers")
async def list_transfers(db: DbSession, current_user: CurrentUser, page_params: PageQuery, period: PeriodQuery,
                         status: str | None = None):
    _require_tenant(current_user.tenant_id)
    mine = _my_branches(current_user)
    items = await service.list_transfers(db, current_user.tenant_id, status,
                                         page_params.offset, page_params.limit, period, mine)
    total = await service.count_transfers(db, current_user.tenant_id, status, period, mine)
    return paginated_response(items=[i.model_dump() for i in items], total=total,
                              page=page_params.page, page_size=page_params.page_size,
                              message="Transfers retrieved successfully")


@router.post("/inventory/transfers")
async def create_transfer(data: StockTransferCreate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    from app.core.branches import has_branch_restriction
    mine = _my_branches(current_user)
    if mine is not None and has_branch_restriction(current_user):
        source = (await _warehouse_branches(db, current_user.tenant_id, data.from_warehouse_id))[0] if data.from_warehouse_id else data.from_branch_id
        if source not in mine:
            raise ForbiddenError("You can only send stock out of your own branch. Any branch can be the destination.")
    obj = await service.create_transfer(db, current_user.tenant_id, current_user.id, data)
    # A person without approval authority gets a request opened for the transfer; it can't be started until it is approved.
    from app.modules.approvals import service as approvals
    from app.modules.inventory.models.transfer import StockTransfer
    transfer = await db.get(StockTransfer, obj.id)
    request = await approvals.open_transfer_request(db, current_user, transfer) if transfer is not None else None
    body = obj.model_dump()
    body["approval_request_id"] = str(request.id) if request else None
    return success_response(data=body, message="Transfer created successfully" + (" and sent for approval" if request else ""), status_code=201)


@router.get("/inventory/transfers/{id}")
async def get_transfer(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.get_transfer(db, current_user.tenant_id, id)
    mine = _my_branches(current_user)
    if mine is not None and not (set(await _ends(db, current_user.tenant_id, obj)) & set(mine)):
        raise ForbiddenError("This transfer does not involve your branches")
    return success_response(data=obj.model_dump(), message="Transfer retrieved successfully")


@router.patch("/inventory/transfers/{id}")
async def update_transfer(id: uuid.UUID, data: StockTransferUpdate, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    current = await service.get_transfer(db, current_user.tenant_id, id)
    mine = _my_branches(current_user)
    if mine is not None:
        _source, destination = await _ends(db, current_user.tenant_id, current)
        receiving = data.status == "completed" and current.status == "in_transit"
        if not receiving:
            raise ForbiddenError("You can mark transfers into your branch received. An owner approves and starts transfers.")
        if destination not in mine:
            raise ForbiddenError("Only the receiving branch can mark this transfer received")
    # Starting a transfer needs approval; receiving one that is already on its way does not (its dispatch was approved).
    if data.status in ("in_transit", "completed") and current.status == "pending":
        from app.modules.approvals.service import require_transfer_approval
        await require_transfer_approval(db, current_user, id)
    obj = await service.update_transfer(db, current_user.tenant_id, id, current_user.id, data)
    return success_response(data=obj.model_dump(), message="Transfer updated successfully")


@router.delete("/inventory/transfers/{id}")
async def delete_transfer(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    """Only a transfer that never moved (pending) can be deleted, by a company-wide user (inventory_access keeps branch staff out). History is
    never edited: a dispatched or completed transfer is corrected with a transfer back."""
    _require_tenant(current_user.tenant_id)
    await service.delete_transfer(db, current_user.tenant_id, id)
    return success_response(message="Transfer deleted successfully")
