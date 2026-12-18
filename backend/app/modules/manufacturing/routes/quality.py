"""Quality: production and returned batches, their checks, release/hold/reject/rework, and batch genealogy for recalls."""
import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder

from app.core.branches import visible_branches
from app.core.deps import ActiveBranchId, CurrentUser, DbSession, require_permission
from app.core.exceptions import NotFoundError, ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.inventory.models.batch import InventoryBatch
from app.modules.manufacturing.schemas.quality import (
    BatchEventRead,
    BatchRead,
    QualityCheckCreate,
    QualityCheckRead,
    QualityCheckUpdate,
    ReasonRequest,
    ReleaseRequest,
)
from app.modules.manufacturing.service import batches as service

# Reading and recording checks: quality:read / create / update. Hold: quality:update. Reject and rework: quality:approve.
# Release: quality:release, checked in the service (so no other caller can release without it).
ACTIONS = {"hold": "update", "reject": "approve", "rework": "approve", "release": "read"}


async def quality_access(request: Request, user: CurrentUser):
    step = request.url.path.rstrip("/").rsplit("/", 1)[-1]
    action = {"GET": "read", "POST": "create", "PATCH": "update"}.get(request.method, "update")
    if request.method == "POST" and step in ACTIONS:
        action = ACTIONS[step]
    await require_permission(f"quality:{action}")(user)


router = APIRouter(tags=["Manufacturing - Quality"], dependencies=[Depends(quality_access)])


def _tenant(user) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant.")
    return user.tenant_id


async def _scoped(db, user, active, batch_id: uuid.UUID) -> InventoryBatch:
    """A batch of this business, in a branch this person may see (a batch with no branch is company-wide)."""
    batch = await db.get(InventoryBatch, batch_id)
    branches = visible_branches(user, active)
    if batch is None or batch.tenant_id != user.tenant_id or (branches is not None and batch.branch_id is not None and batch.branch_id not in branches):
        raise NotFoundError("Batch not found")
    return batch


def _batch(b: InventoryBatch, self_released: set | frozenset = frozenset()) -> dict:
    data = BatchRead.model_validate(b).model_dump()
    data["product_name"] = b.product.name if b.product else None
    data["self_approved"] = b.id in self_released
    return jsonable_encoder(data)


async def _self_released(db, tenant_id: uuid.UUID, batches: list[InventoryBatch]) -> set:
    """Batches released by the person who produced them (only possible for the owner, when Business Settings › Approvals allows it)."""
    from sqlalchemy import select

    from app.modules.manufacturing.models.quality import BatchEvent
    producers = {b.id: b.produced_by for b in batches if b.produced_by}
    if not producers:
        return set()
    rows = (await db.execute(select(BatchEvent.batch_id, BatchEvent.user_id).where(
        BatchEvent.tenant_id == tenant_id, BatchEvent.kind == "release", BatchEvent.batch_id.in_(list(producers))))).all()
    return {batch_id for batch_id, user_id in rows if user_id and producers.get(batch_id) == user_id}


@router.get("/manufacturing/quality/batches")
async def list_batches(db: DbSession, user: CurrentUser, page: PageQuery, active: ActiveBranchId, status: str | None = Query(None),
                       product_id: uuid.UUID | None = None, source: str | None = Query(None)):
    tenant = _tenant(user)
    branches = visible_branches(user, active)
    rows, total = await service.list_batches(db, tenant, status=status, product_id=product_id, branch_id=branches[0] if branches and len(branches) == 1 else None,
                                             source=source, offset=page.offset, limit=page.limit)
    if branches is not None and len(branches) > 1:
        rows = [b for b in rows if b.branch_id is None or b.branch_id in branches]
    await db.commit()  # an overdue check may just have put a batch on hold
    mine = await _self_released(db, tenant, rows)
    return paginated_response(items=[_batch(b, mine) for b in rows], total=total, page=page.page, page_size=page.page_size, message="Batches retrieved")


@router.get("/manufacturing/quality/batches/{batch_id}")
async def get_batch(batch_id: uuid.UUID, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    await _scoped(db, user, active, batch_id)
    detail = await service.batch_detail(db, _tenant(user), batch_id)
    return success_response(data={"batch": _batch(detail["batch"], await _self_released(db, _tenant(user), [detail["batch"]])), "release_blocker": detail["release_blocker"],
                                  "checks": [jsonable_encoder(QualityCheckRead.model_validate(c)) for c in detail["checks"]],
                                  "events": [jsonable_encoder(BatchEventRead.model_validate(e)) for e in detail["events"]]}, message="Batch retrieved")


@router.post("/manufacturing/quality/batches/{batch_id}/checks")
async def record_check(batch_id: uuid.UUID, data: QualityCheckCreate, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    await _scoped(db, user, active, batch_id)
    check = await service.record_check(db, _tenant(user), batch_id, data.model_dump(), user.id)
    await db.commit()
    return success_response(data=jsonable_encoder(QualityCheckRead.model_validate(check)), message="Check recorded", status_code=201)


@router.patch("/manufacturing/quality/checks/{check_id}")
async def update_check(check_id: uuid.UUID, data: QualityCheckUpdate, db: DbSession, user: CurrentUser):
    check = await service.update_check(db, _tenant(user), check_id, data.model_dump(exclude_unset=True), user.id)
    await db.commit()
    return success_response(data=jsonable_encoder(QualityCheckRead.model_validate(check)), message="Check updated")


@router.post("/manufacturing/quality/batches/{batch_id}/release")
async def release(batch_id: uuid.UUID, db: DbSession, user: CurrentUser, active: ActiveBranchId, data: ReleaseRequest | None = None):
    await _scoped(db, user, active, batch_id)
    batch = await service.release(db, _tenant(user), batch_id, user, data.quantity if data else None, data.reason if data else None)
    await db.commit()
    return success_response(data=_batch(batch), message="Batch released to available stock")


@router.post("/manufacturing/quality/batches/{batch_id}/hold")
async def hold(batch_id: uuid.UUID, data: ReasonRequest, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    await _scoped(db, user, active, batch_id)
    batch = await service.hold(db, _tenant(user), batch_id, user, data.reason)
    await db.commit()
    return success_response(data=_batch(batch), message="Batch put on hold")


@router.post("/manufacturing/quality/batches/{batch_id}/reject")
async def reject(batch_id: uuid.UUID, data: ReasonRequest, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    await _scoped(db, user, active, batch_id)
    batch = await service.reject(db, _tenant(user), batch_id, user, data.reason)
    await db.commit()
    return success_response(data=_batch(batch), message="Batch rejected and written off")


@router.post("/manufacturing/quality/batches/{batch_id}/rework")
async def rework(batch_id: uuid.UUID, data: ReasonRequest, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    await _scoped(db, user, active, batch_id)
    batch = await service.rework(db, _tenant(user), batch_id, user, data.reason)
    await db.commit()
    return success_response(data=_batch(batch), message="Batch sent for rework")


@router.get("/manufacturing/quality/batches/{batch_id}/genealogy")
async def genealogy(batch_id: uuid.UUID, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    await _scoped(db, user, active, batch_id)
    tree = await service.genealogy(db, _tenant(user), batch_id)
    tree["batch"] = _batch(tree["batch"])
    order = tree.pop("work_order")
    tree["work_order"] = {"id": order.id, "order_number": order.order_number, "shift": order.shift, "line_equipment": order.line_equipment,
                          "operator_id": order.operator_id, "completed_at": order.completed_at} if order else None
    return success_response(data=jsonable_encoder(tree), message="Genealogy retrieved")


@router.get("/manufacturing/quality/lots/{lot_id}/forward")
async def trace_forward(lot_id: uuid.UUID, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    await _scoped(db, user, active, lot_id)
    tree = await service.trace_forward_from_lot(db, _tenant(user), lot_id)
    tree["lot"] = _batch(tree["lot"])
    tree["batches"] = [_batch(b) for b in tree["batches"]]
    return success_response(data=jsonable_encoder(tree), message="Forward trace retrieved")


@router.get("/manufacturing/inventory-reconciliation")
async def inventory_reconciliation(db: DbSession, user: CurrentUser):
    """Month close: each inventory bucket (raw, WIP, blocked, available) from the stock records against its GL account."""
    from app.modules.manufacturing.service.costing import inventory_reconciliation as reconcile
    await require_permission("costing:read")(user)
    return success_response(data=jsonable_encoder(await reconcile(db, _tenant(user))), message="Inventory reconciliation")


# ── Daily checks for what is made when sold (e.g. the water tank's free chlorine) ─────────────────────────

@router.get("/manufacturing/quality/daily-checks")
async def list_daily_checks(db: DbSession, user: CurrentUser, active_branch: ActiveBranchId, day: str | None = Query(None, description="YYYY-MM-DD, default today")):
    from datetime import date as _date

    from app.modules.manufacturing.service import at_sale
    on = _date.fromisoformat(day) if day else await at_sale.business_today(db, _tenant(user))
    rows = await at_sale.daily_checks(db, _tenant(user), on, visible_branches(user, active_branch))
    return success_response(jsonable_encoder({"day": on, "items": rows, "blocks_sales": await at_sale.blocks_sales(db, _tenant(user))}),
                            "Daily checks retrieved")


@router.post("/manufacturing/quality/daily-checks", status_code=201)
async def record_daily_check(data: dict, db: DbSession, user: CurrentUser, active_branch: ActiveBranchId):
    from app.modules.manufacturing.service import at_sale
    row = await at_sale.record_daily_check(db, user, data, active_branch)
    return success_response(jsonable_encoder(row), "Daily check recorded")
