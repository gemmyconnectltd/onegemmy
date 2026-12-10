"""Deliveries (dispatch, proof of delivery, exceptions) and the returnable-container ledger."""
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field

from app.core.branches import visible_branches
from app.core.deps import ActiveBranchId, CurrentUser, DbSession, require_permission
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.sales.service import containers as container_service
from app.modules.sales.service import delivery as service

# ── Schemas ──────────────────────────────────────────────────────────────────


class DeliveryLineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    order_item_id: uuid.UUID | None
    product_id: uuid.UUID | None
    product_name: str
    batch_id: uuid.UUID | None
    batch_number: str | None
    quantity: Decimal
    delivered_qty: Decimal | None
    containers: int


class DeliveryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    delivery_number: str
    branch_id: uuid.UUID | None
    order_id: uuid.UUID
    customer_id: uuid.UUID | None
    status: str
    vehicle: str | None
    driver_id: uuid.UUID | None
    route: str | None
    delivery_note: str | None
    pod_received_by: str | None
    pod_signature_url: str | None
    pod_photo_url: str | None
    exception_type: str | None
    exception_reason: str | None
    exception_approved_by: uuid.UUID | None
    empties_collected: int
    payment_collected: Decimal
    loaded_at: object | None = None
    dispatched_at: object | None = None
    delivered_at: object | None = None
    closed_at: object | None = None
    lines: list[DeliveryLineRead] = []


class DeliveryCreate(BaseModel):
    order_id: uuid.UUID
    vehicle: str | None = Field(default=None, max_length=60)
    driver_id: uuid.UUID | None = None
    route: str | None = Field(default=None, max_length=120)
    notes: str | None = None


class DispatchIn(BaseModel):
    vehicle: str | None = Field(default=None, max_length=60)
    driver_id: uuid.UUID | None = None
    route: str | None = Field(default=None, max_length=120)
    delivery_note: str | None = Field(default=None, max_length=60)


class DeliveredLine(BaseModel):
    line_id: uuid.UUID
    delivered_qty: Decimal = Field(ge=0)


class DeliveredIn(BaseModel):
    lines: list[DeliveredLine] = []
    received_by: str | None = Field(default=None, max_length=120)
    signature_url: str | None = Field(default=None, max_length=500)
    photo_url: str | None = Field(default=None, max_length=500)
    exception_type: Literal["short", "refused", "damaged", "failed"] | None = None
    exception_reason: str | None = Field(default=None, max_length=2000)
    empties_collected: int = Field(default=0, ge=0)
    payment_collected: Decimal = Field(default=Decimal(0), ge=0)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class ContainerEntryIn(BaseModel):
    kind: Literal["opening", "empty_returned", "adjustment", "deposit_received", "deposit_refunded"]
    customer_id: uuid.UUID | None = None
    asset_type: str = Field(min_length=1, max_length=60)
    quantity: int = 0
    amount: Decimal = Field(default=Decimal(0), ge=0)
    reason: str | None = Field(default=None, max_length=1000)
    payment_method: str | None = None


class GradeIn(BaseModel):
    reusable: int = Field(default=0, ge=0)
    damaged: int = Field(default=0, ge=0)
    rejected: int = Field(default=0, ge=0)


class DecisionIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=1000)


# ── Deliveries ───────────────────────────────────────────────────────────────

DELIVERY_ACTIONS = {"load": "update", "dispatch": "approve", "delivered": "update", "authorise": "approve", "close": "update", "cancel": "approve"}


async def delivery_access(request: Request, user: CurrentUser):
    step = request.url.path.rstrip("/").rsplit("/", 1)[-1]
    action = {"GET": "read", "POST": "create"}.get(request.method, "update")
    if request.method == "POST" and step in DELIVERY_ACTIONS:
        action = DELIVERY_ACTIONS[step]
    await require_permission(f"deliveries:{action}")(user)


router = APIRouter(tags=["Sales - Deliveries"], dependencies=[Depends(delivery_access)])


def _tenant(user):
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant.")


def _out(d) -> dict:
    return jsonable_encoder(DeliveryRead.model_validate(d))


async def _done(db, user, d, message: str):
    await db.commit()
    return success_response(data=_out(await service._get(db, user, d.id)), message=message)


@router.get("/sales/deliveries")
async def list_deliveries(db: DbSession, user: CurrentUser, page: PageQuery, active: ActiveBranchId, status: str | None = Query(None)):
    _tenant(user)
    rows, total = await service.list_deliveries(db, user, status=status, branches=visible_branches(user, active), offset=page.offset, limit=page.limit)
    return paginated_response(items=[_out(d) for d in rows], total=total, page=page.page, page_size=page.page_size, message="Deliveries retrieved")


@router.get("/sales/deliveries/{delivery_id}")
async def get_delivery(delivery_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _tenant(user)
    return success_response(data=_out(await service._get(db, user, delivery_id)), message="Delivery retrieved")


@router.post("/sales/deliveries")
async def create_delivery(data: DeliveryCreate, db: DbSession, user: CurrentUser):
    _tenant(user)
    d = await service.create_delivery(db, user, data.order_id, vehicle=data.vehicle, driver_id=data.driver_id, route=data.route, notes=data.notes)
    return await _done(db, user, d, "Delivery planned")


@router.post("/sales/deliveries/{delivery_id}/load")
async def load(delivery_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return await _done(db, user, await service.load(db, user, delivery_id), "Delivery loaded")


@router.post("/sales/deliveries/{delivery_id}/dispatch")
async def dispatch(delivery_id: uuid.UUID, data: DispatchIn, db: DbSession, user: CurrentUser):
    d = await service.dispatch(db, user, delivery_id, vehicle=data.vehicle, driver_id=data.driver_id, route=data.route, delivery_note=data.delivery_note)
    return await _done(db, user, d, "Delivery dispatched")


@router.post("/sales/deliveries/{delivery_id}/delivered")
async def delivered(delivery_id: uuid.UUID, data: DeliveredIn, db: DbSession, user: CurrentUser):
    d = await service.record_delivery(db, user, delivery_id, delivered={line.line_id: line.delivered_qty for line in data.lines},
                                      received_by=data.received_by, signature_url=data.signature_url, photo_url=data.photo_url,
                                      exception_type=data.exception_type, exception_reason=data.exception_reason,
                                      empties_collected=data.empties_collected, payment_collected=data.payment_collected)
    return await _done(db, user, d, "Delivery recorded")


@router.post("/sales/deliveries/{delivery_id}/authorise")
async def authorise(delivery_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return await _done(db, user, await service.authorise_exception(db, user, delivery_id), "Delivery exception authorised")


@router.post("/sales/deliveries/{delivery_id}/close")
async def close(delivery_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return await _done(db, user, await service.close(db, user, delivery_id), "Delivery closed")


@router.post("/sales/deliveries/{delivery_id}/cancel")
async def cancel(delivery_id: uuid.UUID, data: ReasonIn, db: DbSession, user: CurrentUser):
    return await _done(db, user, await service.cancel(db, user, delivery_id, data.reason), "Delivery cancelled")


# ── Containers ───────────────────────────────────────────────────────────────

async def container_access(request: Request, user: CurrentUser):
    step = request.url.path.rstrip("/").rsplit("/", 1)[-1]
    needed = "orders:read"
    if request.method == "POST":
        needed = {"inspect": "stock:update", "decide": "deliveries:approve"}.get(step, "orders:create")
    await require_permission(needed)(user)


containers_router = APIRouter(tags=["Sales - Returnable containers"], dependencies=[Depends(container_access)])


def _entry(e) -> dict:
    return jsonable_encoder({c: getattr(e, c) for c in ("id", "customer_id", "branch_id", "product_id", "asset_type", "kind", "quantity", "amount", "status",
                                                        "grade", "order_id", "delivery_id", "reason", "created_by", "decided_by", "created_at")})


@containers_router.get("/sales/containers/balances")
async def balances(db: DbSession, user: CurrentUser, active: ActiveBranchId, customer_id: uuid.UUID | None = None):
    _tenant(user)
    rows = await container_service.customer_balances(db, user.tenant_id, customer_id, visible_branches(user, active))
    return success_response(data=jsonable_encoder(rows), message="Container balances")


@containers_router.get("/sales/containers/pool")
async def pool(db: DbSession, user: CurrentUser, active: ActiveBranchId):
    _tenant(user)
    return success_response(data=jsonable_encoder(await container_service.pool(db, user.tenant_id, visible_branches(user, active))), message="Container pool")


@containers_router.get("/sales/containers/entries")
async def entries(db: DbSession, user: CurrentUser, page: PageQuery, active: ActiveBranchId, customer_id: uuid.UUID | None = None,
                  status: str | None = Query(None)):
    from sqlalchemy import func, select

    from app.modules.sales.models.container import ContainerLedgerEntry as E
    _tenant(user)
    where = [E.tenant_id == user.tenant_id]
    if customer_id:
        where.append(E.customer_id == customer_id)
    if status:
        where.append(E.status == status)
    if (branches := visible_branches(user, active)) is not None:
        where.append(E.branch_id.in_(branches))
    total = (await db.execute(select(func.count()).select_from(E).where(*where))).scalar_one()
    rows = (await db.execute(select(E).where(*where).order_by(E.created_at.desc()).offset(page.offset).limit(page.limit))).scalars().all()
    return paginated_response(items=[_entry(e) for e in rows], total=total, page=page.page, page_size=page.page_size, message="Container entries")


@containers_router.post("/sales/containers/entries")
async def record(data: ContainerEntryIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    _tenant(user)
    e = await container_service.record_entry(db, user.tenant_id, user.id, kind=data.kind, customer_id=data.customer_id, asset_type=data.asset_type,
                                             quantity=data.quantity, amount=data.amount, reason=data.reason, branch_id=active, payment_method=data.payment_method)
    await db.commit()
    return success_response(data=_entry(e), message="Container entry recorded", status_code=201)


@containers_router.post("/sales/containers/entries/{entry_id}/inspect")
async def inspect(entry_id: uuid.UUID, data: GradeIn, db: DbSession, user: CurrentUser):
    _tenant(user)
    rows = await container_service.inspect_empty(db, user.tenant_id, entry_id, user.id, data.model_dump())
    await db.commit()
    return success_response(data=[_entry(e) for e in rows], message="Empties graded")


@containers_router.post("/sales/containers/entries/{entry_id}/decide")
async def decide(entry_id: uuid.UUID, data: DecisionIn, db: DbSession, user: CurrentUser):
    _tenant(user)
    e = await container_service.decide(db, user.tenant_id, entry_id, user, data.approve, data.note)
    await db.commit()
    return success_response(data=_entry(e), message="Decision recorded")
