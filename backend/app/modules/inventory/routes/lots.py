"""Batch management and Expiry management (pharmacies only): the batches in stock, quarantine and disposal."""
import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Query, Response

from app.core.deps import ActiveBranchId, CurrentUser, DbSession
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.inventory.schemas.batch import (
    DisposalDecisionIn,
    DisposalIn,
    QuarantineIn,
    ReleaseIn,
)
from app.modules.inventory.service import lot_control as svc

router = APIRouter(tags=["Inventory - Medicine batches"])

Window = Literal["30", "60", "90", "soon", "expired", "watch"]
Status = Literal["in_stock", "active", "near", "expired", "quarantined", "disposal", "finished", "all"]


@router.get("/inventory/lots")
async def list_lots(db: DbSession, user: CurrentUser, page: PageQuery, active_branch: ActiveBranchId, search: str | None = Query(None, max_length=100),
                    product_id: uuid.UUID | None = None, supplier_id: uuid.UUID | None = None, branch_id: uuid.UUID | None = None,
                    window: Window | None = None, status: Status = "in_stock", sort: Literal["expiry", "received"] = "expiry"):
    rows, total = await svc.list_lots(db, user, branch_id=branch_id or active_branch, sort=sort, offset=page.offset, limit=page.limit, search=search,
                                      product_id=product_id, supplier_id=supplier_id, window=window, status=status)
    return paginated_response(items=rows, total=total, page=page.page, page_size=page.page_size, message="Batches retrieved")


@router.get("/inventory/lots/summary")
async def lots_summary(db: DbSession, user: CurrentUser, active_branch: ActiveBranchId, branch_id: uuid.UUID | None = None):
    return success_response(data=await svc.summary(db, user, branch_id or active_branch), message="Batch figures retrieved")


@router.get("/inventory/lots/suppliers")
async def lots_suppliers(db: DbSession, user: CurrentUser):
    return success_response(data=await svc.suppliers(db, user), message="Suppliers retrieved")


@router.get("/inventory/lots/expiry-report")
async def expiry_report(db: DbSession, user: CurrentUser, active_branch: ActiveBranchId, branch_id: uuid.UUID | None = None, window: Window = "watch"):
    """The expiry list as a PDF, to print or keep."""
    from app.modules.inventory.service.expiry_report import build
    filename, content = await build(db, user, branch_id or active_branch, window)
    return Response(content=content, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


@router.get("/inventory/lots/till")
async def till_lots(db: DbSession, user: CurrentUser, active_branch: ActiveBranchId, product_id: Annotated[list[uuid.UUID], Query(max_length=100)]):
    """Which batch to take from the shelf for the medicines in the cart."""
    from app.modules.inventory.service import lots
    return success_response(data=await lots.for_till(db, user, product_id, active_branch), message="Batches retrieved")


@router.get("/inventory/lots/product/{product_id}")
async def product_lots(product_id: uuid.UUID, db: DbSession, user: CurrentUser, active_branch: ActiveBranchId):
    return success_response(data=await svc.product_figures(db, user, product_id, active_branch), message="Batch figures retrieved")


@router.get("/inventory/lots/{id}")
async def get_lot(id: uuid.UUID, db: DbSession, user: CurrentUser):
    return success_response(data=await svc.detail(db, user, id), message="Batch retrieved")


@router.post("/inventory/lots/{id}/quarantine")
async def quarantine(id: uuid.UUID, data: QuarantineIn, db: DbSession, user: CurrentUser):
    return success_response(data=await svc.quarantine(db, user, id, reason=data.reason, note=data.note, quantity=data.quantity), message="Batch quarantined")


@router.post("/inventory/lots/{id}/release")
async def release(id: uuid.UUID, data: ReleaseIn, db: DbSession, user: CurrentUser):
    return success_response(data=await svc.release(db, user, id, note=data.note), message="Returned to stock")


@router.post("/inventory/lots/{id}/disposal")
async def request_disposal(id: uuid.UUID, data: DisposalIn, db: DbSession, user: CurrentUser):
    obj = await svc.request_disposal(db, user, id, method=data.method, note=data.note)
    return success_response(data=obj, message="Sent for approval" if obj["disposal_requested_at"] else "Disposal recorded")


@router.post("/inventory/lots/{id}/disposal/approve")
async def approve_disposal(id: uuid.UUID, data: DisposalDecisionIn, db: DbSession, user: CurrentUser):
    return success_response(data=await svc.decide_disposal(db, user, id, approve=True, note=data.note), message="Disposal approved")


@router.post("/inventory/lots/{id}/disposal/refuse")
async def refuse_disposal(id: uuid.UUID, data: DisposalDecisionIn, db: DbSession, user: CurrentUser):
    return success_response(data=await svc.decide_disposal(db, user, id, approve=False, note=data.note), message="Disposal refused")
