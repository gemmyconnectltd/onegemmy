"""Stock Adjustments: raise, preview, approve and follow reasoned stock corrections."""
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.core.deps import ActiveBranchId, CurrentUser, DbSession
from app.core.exceptions import ForbiddenError, ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.inventory.models.packaging import ADJUSTMENT_REASONS
from app.modules.inventory.service import adjustment as svc

router = APIRouter(tags=["Inventory - Stock adjustments"])

Reason = Literal["damaged", "expired", "lost", "theft", "found", "count_correction", "opening_stock", "internal_use", "sample", "spillage", "preparation_waste", "returned_food", "other"]
assert set(Reason.__args__) == set(ADJUSTMENT_REASONS)


def _tenant(user) -> None:
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant.")


class AdjustmentIn(BaseModel):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None
    direction: Literal["increase", "decrease"]
    quantity: float = Field(gt=0, le=100_000_000, allow_inf_nan=False)  # in the package when packaging_id is given, else base units
    packaging_id: uuid.UUID | None = None
    reason: Reason
    note: str | None = Field(None, max_length=2000)
    attachment_url: str | None = Field(None, max_length=500)


class DecisionIn(BaseModel):
    note: str | None = Field(None, max_length=1000)


@router.get("/inventory/stock-adjustments/reasons")
async def reasons(user: CurrentUser):
    return success_response(data=[{"key": k, "label": svc.REASON_LABEL[k], "only": "decrease" if k in svc.DECREASE_ONLY else "increase" if k in svc.INCREASE_ONLY else None}
                                  for k in ADJUSTMENT_REASONS], message="Reasons retrieved")


@router.get("/inventory/stock-adjustments")
async def list_adjustments(db: DbSession, user: CurrentUser, page: PageQuery, active_branch: ActiveBranchId,
                           status: Literal["pending", "posted", "rejected", "cancelled"] | None = None,
                           direction: Literal["increase", "decrease"] | None = None, reason: Reason | None = None,
                           product_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None, search: str | None = Query(None, max_length=100),
                           from_date: date | None = None, to_date: date | None = None):
    _tenant(user)
    rows, total, summary = await svc.list_adjustments(db, user, active_branch, status=status, direction=direction, reason=reason, product_id=product_id,
                                                      warehouse_id=warehouse_id, search=search, from_date=from_date, to_date=to_date,
                                                      offset=page.offset, limit=page.limit)
    return paginated_response(items=rows, total=total, page=page.page, page_size=page.page_size, message="Stock adjustments retrieved", summary=summary)


@router.get("/inventory/stock-adjustments/summary")
async def adjustment_summary(db: DbSession, user: CurrentUser, active_branch: ActiveBranchId, from_date: date | None = None, to_date: date | None = None):
    _tenant(user)
    _, _, summary = await svc.list_adjustments(db, user, active_branch, status=None, direction=None, reason=None, product_id=None, warehouse_id=None,
                                               search=None, from_date=from_date, to_date=to_date, offset=0, limit=1)
    return success_response(data=summary, message="Summary retrieved")


@router.post("/inventory/stock-adjustments/preview")
async def preview(data: AdjustmentIn, db: DbSession, user: CurrentUser, active_branch: ActiveBranchId):
    _tenant(user)
    return success_response(data=await svc.preview(db, user, active_branch, data.model_dump()), message="Preview")


@router.post("/inventory/stock-adjustments", status_code=201)
async def create(data: AdjustmentIn, db: DbSession, user: CurrentUser, active_branch: ActiveBranchId):
    _tenant(user)
    row = await svc.create(db, user, active_branch, data.model_dump())
    message = "Adjustment posted" if row["status"] == "posted" else "Adjustment sent for approval"
    return success_response(data=row, message=message, status_code=201)


@router.get("/inventory/stock-adjustments/{id}")
async def get(id: uuid.UUID, db: DbSession, user: CurrentUser):
    _tenant(user)
    return success_response(data=await svc.get(db, user, id), message="Stock adjustment retrieved")


def _may_decide(user) -> None:
    from app.modules.approvals.service import can_decide
    if not (can_decide(user, "stock_adjustment") or "stock:approve" in (user.permissions_names or ())):
        raise ForbiddenError("Approving stock adjustments needs approval authority")


@router.post("/inventory/stock-adjustments/{id}/approve")
async def approve(id: uuid.UUID, db: DbSession, user: CurrentUser, data: DecisionIn | None = None):
    _tenant(user)
    _may_decide(user)
    row = await svc.decide(db, user, id, True, data.note if data else None)
    return success_response(data=row, message="Adjustment approved and posted" if row["status"] == "posted" else "Approved, but it could not be posted")


@router.post("/inventory/stock-adjustments/{id}/reject")
async def reject(id: uuid.UUID, data: DecisionIn, db: DbSession, user: CurrentUser):
    _tenant(user)
    _may_decide(user)
    return success_response(data=await svc.decide(db, user, id, False, data.note), message="Adjustment rejected")


@router.post("/inventory/stock-adjustments/{id}/retry")
async def retry(id: uuid.UUID, db: DbSession, user: CurrentUser):
    _tenant(user)
    _may_decide(user)
    return success_response(data=await svc.retry(db, user, id), message="Tried again")


@router.post("/inventory/stock-adjustments/{id}/cancel")
async def cancel(id: uuid.UUID, db: DbSession, user: CurrentUser):
    _tenant(user)
    return success_response(data=await svc.cancel(db, user, id), message="Adjustment withdrawn")
