"""Manufacturing workflow settings and the newer workflows' screens: reservations (and, as each phase lands, dashboard, reports, MRP,
scheduling, work centres and cost rates). Each route checks the RBAC permission it needs; the services check the business's switches."""
import uuid
from datetime import datetime

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.core.deps import ActiveBranchId, CurrentUser, DbSession, require_permission
from app.core.exceptions import ForbiddenError, ValidationError
from app.core.pagination import PageQuery
from app.core.period import PeriodQuery
from app.core.response import paginated_response, success_response
from app.core.sod import is_owner
from app.modules.manufacturing.service import reservations as reservation_service
from app.modules.manufacturing.service import settings as settings_service

router = APIRouter(tags=["Manufacturing - Workflows"])


def _tenant(user) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant.")
    return user.tenant_id


# ── Settings ─────────────────────────────────────────────────────────────────

class SettingsPatch(BaseModel):
    reservations_binding: bool | None = None
    actual_consumption: bool | None = None
    partial_production: bool | None = None
    conversion_costing: bool | None = None
    material_issuance: bool | None = None
    rework_orders: bool | None = None
    mrp: bool | None = None
    scheduling: bool | None = None
    routing: bool | None = None
    industry: str | None = Field(default=None, max_length=30)


@router.get("/manufacturing/settings")
async def get_settings(db: DbSession, user: CurrentUser):
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    return success_response(data={"settings": await settings_service.get_settings(db, tenant_id), "switches": settings_service.describe(),
                                  "industries": list(settings_service.INDUSTRIES), "can_change": is_owner(user)},
                            message="Manufacturing settings")


@router.get("/manufacturing/terms")
async def get_terms(db: DbSession, user: CurrentUser):
    """The words, visible fields and quality check suggestions for this business's industry. Words only: no data, so any signed-in user of
    the business may read them."""
    from app.modules.manufacturing.service.terminology import resolved
    tenant_id = _tenant(user)
    return success_response(data=resolved((await settings_service.get_settings(db, tenant_id)).get("industry")), message="Manufacturing words")


@router.put("/manufacturing/settings")
async def put_settings(data: SettingsPatch, db: DbSession, user: CurrentUser):
    tenant_id = _tenant(user)
    if not is_owner(user):
        raise ForbiddenError("Only an owner or administrator can change how manufacturing works")
    saved = await settings_service.update_settings(db, tenant_id, data.model_dump(exclude_none=True), user.id)
    if saved.get("conversion_costing") or saved.get("rework_orders"):
        from app.modules.manufacturing.service.costing_rates import ensure_accounts
        await ensure_accounts(db, tenant_id)
    await db.commit()
    return success_response(data={"settings": saved, "switches": settings_service.describe(), "industries": list(settings_service.INDUSTRIES),
                                  "can_change": True}, message="Manufacturing settings saved")


# ── Reservations ─────────────────────────────────────────────────────────────

class ReleaseReservations(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class ReservationExpiry(BaseModel):
    expires_at: datetime | None = None


@router.get("/manufacturing/reservations")
async def list_reservations(db: DbSession, user: CurrentUser, page_params: PageQuery, branch: ActiveBranchId,
                            product_id: uuid.UUID | None = Query(None)):
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    data = await reservation_service.summary(db, tenant_id, branch_id=branch, product_id=product_id, offset=page_params.offset, limit=page_params.limit)
    await db.commit()  # expired reservations were marked released
    return paginated_response(items=data["items"], total=data["total"], page=page_params.page, page_size=page_params.page_size,
                              message="Reservations", summary={"binding": data["binding"]})


@router.post("/manufacturing/orders/{id}/reservations/release")
async def release_reservations(id: uuid.UUID, data: ReleaseReservations, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    tenant_id = _tenant(user)
    await require_permission("work_orders:approve")(user)
    await _same_branch(db, tenant_id, id, branch)
    count = await reservation_service.release_order(db, tenant_id, id, user, data.reason)
    await db.commit()
    return success_response(data={"released": count}, message="Reserved materials released")


@router.put("/manufacturing/orders/{id}/reservations/expiry")
async def reservation_expiry(id: uuid.UUID, data: ReservationExpiry, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    tenant_id = _tenant(user)
    await require_permission("work_orders:approve")(user)
    await _same_branch(db, tenant_id, id, branch)
    count = await reservation_service.set_expiry(db, tenant_id, id, data.expires_at, user)
    await db.commit()
    return success_response(data={"updated": count}, message="Reservation expiry saved")


async def _same_branch(db, tenant_id: uuid.UUID, order_id: uuid.UUID, branch: uuid.UUID | None) -> None:
    """A person working in one branch acts only on that branch's work orders (as the work order routes do)."""
    from app.modules.manufacturing.repository import ProductionOrderRepository
    order = await ProductionOrderRepository(db).get_by_id_for_tenant(tenant_id, order_id)
    if order is not None and branch and order.branch_id != branch:
        raise ForbiddenError("This production order belongs to another branch")


# ── Cost rates (labour, machine, overhead) ───────────────────────────────────

class CostRateIn(BaseModel):
    kind: str | None = Field(default=None, max_length=10)
    name: str | None = Field(default=None, max_length=120)
    basis: str | None = Field(default=None, max_length=20)
    rate: float | None = Field(default=None, ge=0)
    work_centre_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    auto_apply: bool | None = None
    is_active: bool | None = None


def _rate(r) -> dict:
    return {"id": r.id, "kind": r.kind, "name": r.name, "basis": r.basis, "rate": r.rate, "work_centre_id": r.work_centre_id,
            "branch_id": r.branch_id, "auto_apply": r.auto_apply, "is_active": r.is_active}


@router.get("/manufacturing/cost-rates")
async def list_cost_rates(db: DbSession, user: CurrentUser, active_only: bool = Query(False)):
    from app.modules.manufacturing.service import costing_rates
    tenant_id = _tenant(user)
    await require_permission("costing:read")(user)
    return success_response(data=[_rate(r) for r in await costing_rates.list_rates(db, tenant_id, active_only=active_only)], message="Cost rates")


@router.post("/manufacturing/cost-rates")
async def create_cost_rate(data: CostRateIn, db: DbSession, user: CurrentUser):
    from decimal import Decimal

    from app.modules.manufacturing.service import costing_rates
    tenant_id = _tenant(user)
    await require_permission("costing:update")(user)
    payload = data.model_dump(exclude_unset=True)
    if payload.get("rate") is not None:
        payload["rate"] = Decimal(str(payload["rate"]))
    rate = await costing_rates.save_rate(db, tenant_id, payload, None, user.id)
    await db.commit()
    return success_response(data=_rate(rate), message="Cost rate saved", status_code=201)


@router.patch("/manufacturing/cost-rates/{rate_id}")
async def update_cost_rate(rate_id: uuid.UUID, data: CostRateIn, db: DbSession, user: CurrentUser):
    from decimal import Decimal

    from app.modules.manufacturing.service import costing_rates
    tenant_id = _tenant(user)
    await require_permission("costing:update")(user)
    payload = data.model_dump(exclude_unset=True)
    if payload.get("rate") is not None:
        payload["rate"] = Decimal(str(payload["rate"]))
    rate = await costing_rates.save_rate(db, tenant_id, payload, rate_id, user.id)
    await db.commit()
    return success_response(data=_rate(rate), message="Cost rate saved")


# ── Rework orders ────────────────────────────────────────────────────────────

class ReworkOrderIn(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)
    items: list[dict] = []  # extra materials: {product_id, quantity_required}
    scheduled_date: datetime | None = None


@router.post("/manufacturing/quality/batches/{batch_id}/rework-order")
async def create_rework_order(batch_id: uuid.UUID, data: ReworkOrderIn, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.schemas import ProductionItemCreate, ProductionOrderRead
    from app.modules.manufacturing.service.rework import create_rework_order as create
    tenant_id = _tenant(user)
    await require_permission("work_orders:create")(user)
    from app.modules.inventory.models.batch import InventoryBatch
    batch = await db.get(InventoryBatch, batch_id)
    if batch is not None and branch and batch.branch_id != branch:
        raise ForbiddenError("This batch belongs to another branch")
    order = await create(db, tenant_id, batch_id, reason=data.reason, items=[ProductionItemCreate(**i) for i in data.items], actor=user,
                         scheduled_date=data.scheduled_date.date() if data.scheduled_date else None)
    return success_response(data=ProductionOrderRead.model_validate(order).model_dump(), message="Rework order created", status_code=201)


@router.get("/manufacturing/quality/batches/{batch_id}/rework-costs")
async def batch_rework_costs(batch_id: uuid.UUID, db: DbSession, user: CurrentUser):
    from app.modules.manufacturing.service.rework import rework_costs
    tenant_id = _tenant(user)
    await require_permission("quality:read")(user)
    return success_response(data=await rework_costs(db, tenant_id, batch_id), message="Rework costs")


# ── Dashboard and reports ────────────────────────────────────────────────────

def _filters(product_id, status, work_centre_id, warehouse_id) -> dict:
    return {"product_id": product_id, "status": status, "work_centre_id": work_centre_id, "warehouse_id": warehouse_id}


@router.get("/manufacturing/dashboard")
async def manufacturing_dashboard(db: DbSession, user: CurrentUser, branch: ActiveBranchId, period: PeriodQuery,
                                  product_id: uuid.UUID | None = Query(None), status: str | None = Query(None),
                                  work_centre_id: uuid.UUID | None = Query(None), warehouse_id: uuid.UUID | None = Query(None)):
    from app.modules.manufacturing.service.reports import dashboard
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    data = await dashboard(db, tenant_id, branch, period, _filters(product_id, status, work_centre_id, warehouse_id))
    return success_response(data=data, message="Manufacturing dashboard")


@router.get("/manufacturing/overview")
async def manufacturing_overview(db: DbSession, user: CurrentUser, branch: ActiveBranchId, period: PeriodQuery,
                                 product_id: uuid.UUID | None = Query(None), status: str | None = Query(None),
                                 work_centre_id: uuid.UUID | None = Query(None), warehouse_id: uuid.UUID | None = Query(None)):
    """The Manufacturing Overview page in one call (cost figures are hidden from people without cost visibility, as everywhere)."""
    from app.modules.manufacturing.service.reports import overview
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    return success_response(data=await overview(db, tenant_id, branch, period, _filters(product_id, status, work_centre_id, warehouse_id)),
                            message="Manufacturing overview")


@router.get("/manufacturing/reports/{kind}")
async def manufacturing_report(kind: str, db: DbSession, user: CurrentUser, branch: ActiveBranchId, period: PeriodQuery, page_params: PageQuery,
                               product_id: uuid.UUID | None = Query(None), status: str | None = Query(None),
                               work_centre_id: uuid.UUID | None = Query(None), warehouse_id: uuid.UUID | None = Query(None),
                               format: str | None = Query(None, pattern="^(csv)$")):
    from app.modules.manufacturing.service.reports import report
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    if kind in ("costing", "labour", "losses", "plan_vs_actual", "wip"):
        await require_permission("costing:read")(user)
    if kind == "quality":
        await require_permission("quality:read")(user)
    filters = _filters(product_id, status, work_centre_id, warehouse_id)
    if format == "csv":  # every row of the report, as a download
        import csv
        import io

        from fastapi.encoders import jsonable_encoder
        from fastapi.responses import Response

        from app.core.cost_visibility import redact
        rows, _, _ = await report(db, tenant_id, kind, branch, period, 0, 100_000, filters)
        rows = redact(jsonable_encoder(rows))  # cost figures hidden from people without cost visibility, as on screen
        out = io.StringIO()
        if rows:
            from app.modules.manufacturing.service.terminology import rewrite
            columns = [k for k in rows[0] if k not in ("id", "product_id", "via")]
            industry = (await settings_service.get_settings(db, tenant_id)).get("industry")
            writer = csv.writer(out)
            writer.writerow([rewrite(c.replace("_", " ").capitalize().replace("Bom", "BOM").replace("Sku", "SKU"), industry) for c in columns])  # the screen's words
            for row in rows:
                writer.writerow(["; ".join(map(str, v)) if isinstance(v, list) else ("" if v is None else v) for v in (row.get(c) for c in columns)])
        return Response(content=out.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="manufacturing-{kind}.csv"'})
    rows, total, totals = await report(db, tenant_id, kind, branch, period, page_params.offset, page_params.limit, filters)
    return paginated_response(items=rows, total=total, page=page_params.page, page_size=page_params.page_size, message="Report", summary=totals)


# ── Material planning (MRP) ──────────────────────────────────────────────────

class RequisitionLine(BaseModel):
    product_id: uuid.UUID
    quantity: float = Field(gt=0)


class RaiseRequisitions(BaseModel):
    lines: list[RequisitionLine] = Field(min_length=1)


@router.get("/manufacturing/mrp")
async def material_plan(db: DbSession, user: CurrentUser, branch: ActiveBranchId, horizon_days: int = Query(30, ge=1, le=366)):
    from app.modules.manufacturing.service.planning import requirements
    tenant_id = _tenant(user)
    await require_permission("mrp:read")(user)
    return success_response(data=await requirements(db, tenant_id, branch, horizon_days), message="Material plan")


@router.post("/manufacturing/mrp/requisitions")
async def raise_requisitions(data: RaiseRequisitions, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service.planning import raise_requisitions as raise_them
    tenant_id = _tenant(user)
    await require_permission("mrp:create")(user)
    created = await raise_them(db, tenant_id, [line.model_dump() for line in data.lines], user, branch)
    return success_response(data=created, message=f"{len(created)} purchase requisition(s) raised for approval", status_code=201)


# ── Work centres, downtimes and the schedule ─────────────────────────────────

class WorkCentreIn(BaseModel):
    code: str | None = Field(default=None, max_length=30)
    name: str | None = Field(default=None, max_length=120)
    kind: str | None = Field(default=None, max_length=20)
    branch_id: uuid.UUID | None = None
    capacity_per_hour: float | None = Field(default=None, ge=0)
    max_parallel: int | None = Field(default=None, ge=1)
    hours_per_day: float | None = Field(default=None, gt=0, le=24)
    working_days: str | None = Field(default=None, max_length=20)
    cost_rate_per_hour: float | None = Field(default=None, ge=0)
    is_active: bool | None = None


class DowntimeIn(BaseModel):
    starts_at: datetime
    ends_at: datetime
    kind: str = "maintenance"
    reason: str | None = Field(default=None, max_length=500)


class ScheduleIn(BaseModel):
    work_centre_id: uuid.UUID
    planned_start_at: datetime
    planned_end_at: datetime | None = None
    crew_size: int | None = Field(default=None, ge=1)


def _centre(c) -> dict:
    return {"id": c.id, "code": c.code, "name": c.name, "kind": c.kind, "branch_id": c.branch_id, "capacity_per_hour": c.capacity_per_hour,
            "max_parallel": c.max_parallel, "hours_per_day": c.hours_per_day, "working_days": c.working_days,
            "cost_rate_per_hour": c.cost_rate_per_hour, "is_active": c.is_active}


def _centre_payload(data: WorkCentreIn) -> dict:
    from decimal import Decimal
    payload = data.model_dump(exclude_unset=True)
    for key in ("capacity_per_hour", "hours_per_day", "cost_rate_per_hour"):
        if payload.get(key) is not None:
            payload[key] = Decimal(str(payload[key]))
    return payload


@router.get("/manufacturing/work-centres")
async def list_work_centres(db: DbSession, user: CurrentUser, branch: ActiveBranchId, active_only: bool = Query(False)):
    from app.modules.manufacturing.service.scheduling import list_centres
    tenant_id = _tenant(user)
    await require_permission("routing:read")(user)
    return success_response(data=[_centre(c) for c in await list_centres(db, tenant_id, branch, active_only)], message="Work centres")


@router.post("/manufacturing/work-centres")
async def create_work_centre(data: WorkCentreIn, db: DbSession, user: CurrentUser):
    from app.modules.manufacturing.service.scheduling import save_centre
    tenant_id = _tenant(user)
    await require_permission("routing:create")(user)
    centre = await save_centre(db, tenant_id, _centre_payload(data), None, user.id)
    await db.commit()
    return success_response(data=_centre(centre), message="Work centre saved", status_code=201)


@router.patch("/manufacturing/work-centres/{centre_id}")
async def update_work_centre(centre_id: uuid.UUID, data: WorkCentreIn, db: DbSession, user: CurrentUser):
    from app.modules.manufacturing.service.scheduling import save_centre
    tenant_id = _tenant(user)
    await require_permission("routing:update")(user)
    centre = await save_centre(db, tenant_id, _centre_payload(data), centre_id, user.id)
    await db.commit()
    return success_response(data=_centre(centre), message="Work centre saved")


@router.post("/manufacturing/work-centres/{centre_id}/downtimes")
async def add_downtime(centre_id: uuid.UUID, data: DowntimeIn, db: DbSession, user: CurrentUser):
    from app.modules.manufacturing.service.scheduling import add_downtime as add
    tenant_id = _tenant(user)
    await require_permission("routing:update")(user)
    row = await add(db, tenant_id, centre_id, data.starts_at, data.ends_at, data.kind, data.reason, user.id)
    await db.commit()
    return success_response(data={"id": row.id}, message="Downtime added", status_code=201)


@router.delete("/manufacturing/downtimes/{downtime_id}")
async def remove_downtime(downtime_id: uuid.UUID, db: DbSession, user: CurrentUser):
    from app.modules.manufacturing.service.scheduling import remove_downtime as remove
    tenant_id = _tenant(user)
    await require_permission("routing:update")(user)
    await remove(db, tenant_id, downtime_id)
    await db.commit()
    return success_response(message="Downtime removed")


@router.get("/manufacturing/schedule")
async def production_schedule(db: DbSession, user: CurrentUser, branch: ActiveBranchId, start: datetime = Query(...), end: datetime = Query(...)):
    from app.modules.manufacturing.service.scheduling import calendar
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    return success_response(data=await calendar(db, tenant_id, start, end, branch), message="Production schedule")


@router.put("/manufacturing/orders/{id}/schedule")
async def schedule_order(id: uuid.UUID, data: ScheduleIn, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service.scheduling import schedule_order as schedule
    tenant_id = _tenant(user)
    await require_permission("work_orders:update")(user)
    await _same_branch(db, tenant_id, id, branch)
    order = await schedule(db, tenant_id, id, work_centre_id=data.work_centre_id, start=data.planned_start_at, end=data.planned_end_at,
                           crew_size=data.crew_size, actor_id=user.id)
    await db.commit()
    from app.modules.manufacturing.service import get_production_order
    return success_response(data=(await get_production_order(db, tenant_id, order.id)).model_dump(), message="Work order scheduled")


@router.delete("/manufacturing/orders/{id}/schedule")
async def unschedule_order(id: uuid.UUID, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service.scheduling import unschedule_order as unschedule
    tenant_id = _tenant(user)
    await require_permission("work_orders:update")(user)
    await _same_branch(db, tenant_id, id, branch)
    await unschedule(db, tenant_id, id, user.id)
    await db.commit()
    return success_response(message="Work order taken off the schedule")


# ── Production stages ────────────────────────────────────────────────────────

class StageFinish(BaseModel):
    good_qty: int | None = Field(default=None, ge=0)
    rejected_qty: int | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=1000)


class StageSkip(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.get("/manufacturing/orders/{id}/stages")
async def order_stages(id: uuid.UUID, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service import stages
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    await _same_branch(db, tenant_id, id, branch)
    rows = await stages.stages_of(db, tenant_id, id)
    await db.commit()
    return success_response(data=[stages.read(s) for s in rows], message="Stages")


async def _stage_branch(db, tenant_id, stage_id, branch) -> None:
    from app.modules.manufacturing.models.execution import OrderStage
    stage = await db.get(OrderStage, stage_id)
    if stage is not None and stage.tenant_id == tenant_id:
        await _same_branch(db, tenant_id, stage.production_order_id, branch)


@router.post("/manufacturing/stages/{stage_id}/start")
async def start_stage(stage_id: uuid.UUID, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service import stages
    tenant_id = _tenant(user)
    await require_permission("shop_floor:update")(user)
    await _stage_branch(db, tenant_id, stage_id, branch)
    stage = await stages.start_stage(db, tenant_id, stage_id, user.id)
    await db.commit()
    return success_response(data=stages.read(stage), message="Stage started")


@router.post("/manufacturing/stages/{stage_id}/finish")
async def finish_stage(stage_id: uuid.UUID, data: StageFinish, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service import stages
    tenant_id = _tenant(user)
    await require_permission("shop_floor:update")(user)
    await _stage_branch(db, tenant_id, stage_id, branch)
    stage = await stages.finish_stage(db, tenant_id, stage_id, data.good_qty, data.rejected_qty, data.notes, user.id)
    await db.commit()
    return success_response(data=stages.read(stage), message="Stage finished")


@router.post("/manufacturing/stages/{stage_id}/skip")
async def skip_stage(stage_id: uuid.UUID, data: StageSkip, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service import stages
    tenant_id = _tenant(user)
    await require_permission("shop_floor:update")(user)
    await _stage_branch(db, tenant_id, stage_id, branch)
    stage = await stages.skip_stage(db, tenant_id, stage_id, data.reason, user.id)
    await db.commit()
    return success_response(data=stages.read(stage), message="Stage skipped")


# ── Production planning ──────────────────────────────────────────────────────

class PlanLineIn(BaseModel):
    product_id: uuid.UUID
    quantity: int = Field(gt=0)
    start_date: str | None = None
    due_date: str | None = None
    work_centre_id: uuid.UUID | None = None
    priority: str = "normal"
    source: str | None = None


class PlanIn(BaseModel):
    name: str | None = Field(default=None, max_length=150)
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[PlanLineIn] | None = None


class PlanCancel(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.get("/manufacturing/planning/demand")
async def planning_demand(db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service.production_plans import demand
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    return success_response(data=await demand(db, tenant_id, branch), message="Production demand")


@router.get("/manufacturing/plans")
async def list_plans(db: DbSession, user: CurrentUser, branch: ActiveBranchId, page_params: PageQuery, status: str | None = Query(None)):
    from app.modules.manufacturing.service import production_plans as plans
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    rows, total = await plans.list_plans(db, tenant_id, branch, status, page_params.offset, page_params.limit)
    return paginated_response(items=[plans.read(p) for p in rows], total=total, page=page_params.page, page_size=page_params.page_size, message="Plans")


@router.post("/manufacturing/plans")
async def create_plan(data: PlanIn, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service import production_plans as plans
    tenant_id = _tenant(user)
    await require_permission("work_orders:create")(user)
    plan = await plans.create_plan(db, tenant_id, name=data.name or "", lines=[line.model_dump() for line in data.lines or []], notes=data.notes,
                                   branch_id=branch, actor_id=user.id)
    await db.commit()
    return success_response(data=plans.read(await plans._get(db, tenant_id, plan.id)), message="Plan created", status_code=201)


async def _plan_branch(db, tenant_id, plan_id, branch) -> None:
    from app.modules.manufacturing.models.execution import ProductionPlan
    plan = await db.get(ProductionPlan, plan_id)
    if plan is not None and plan.tenant_id == tenant_id and branch and plan.branch_id not in (None, branch):
        raise ForbiddenError("This plan belongs to another branch")


@router.patch("/manufacturing/plans/{plan_id}")
async def update_plan(plan_id: uuid.UUID, data: PlanIn, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service import production_plans as plans
    tenant_id = _tenant(user)
    await require_permission("work_orders:update")(user)
    await _plan_branch(db, tenant_id, plan_id, branch)
    await plans.update_plan(db, tenant_id, plan_id, name=data.name, notes=data.notes,
                            lines=[line.model_dump() for line in data.lines] if data.lines is not None else None, actor_id=user.id)
    await db.commit()
    return success_response(data=plans.read(await plans._get(db, tenant_id, plan_id)), message="Plan saved")


@router.get("/manufacturing/plans/{plan_id}/check")
async def check_plan(plan_id: uuid.UUID, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service.production_plans import check_plan as check
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    await _plan_branch(db, tenant_id, plan_id, branch)
    return success_response(data=await check(db, tenant_id, plan_id), message="Plan check")


@router.post("/manufacturing/plans/{plan_id}/approve")
async def approve_plan(plan_id: uuid.UUID, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service import production_plans as plans
    tenant_id = _tenant(user)
    await require_permission("work_orders:approve")(user)
    await _plan_branch(db, tenant_id, plan_id, branch)
    await plans.approve_plan(db, tenant_id, plan_id, user)
    await db.commit()
    return success_response(data=plans.read(await plans._get(db, tenant_id, plan_id)), message="Plan approved")


@router.post("/manufacturing/plans/{plan_id}/generate")
async def generate_plan_orders(plan_id: uuid.UUID, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service import production_plans as plans
    tenant_id = _tenant(user)
    await require_permission("work_orders:create")(user)
    await _plan_branch(db, tenant_id, plan_id, branch)
    made = await plans.generate_orders(db, tenant_id, plan_id, user)
    return success_response(data={"orders": made}, message=f"{len(made)} draft work order(s) created")


@router.post("/manufacturing/plans/{plan_id}/cancel")
async def cancel_plan(plan_id: uuid.UUID, data: PlanCancel, db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service import production_plans as plans
    tenant_id = _tenant(user)
    await require_permission("work_orders:update")(user)
    await _plan_branch(db, tenant_id, plan_id, branch)
    await plans.cancel_plan(db, tenant_id, plan_id, data.reason, user.id)
    await db.commit()
    return success_response(data=plans.read(await plans._get(db, tenant_id, plan_id)), message="Plan cancelled")


# ── Work in progress, quality summary ────────────────────────────────────────

@router.get("/manufacturing/wip")
async def work_in_progress(db: DbSession, user: CurrentUser, branch: ActiveBranchId):
    from app.modules.manufacturing.service.reports import wip
    tenant_id = _tenant(user)
    await require_permission("work_orders:read")(user)
    return success_response(data=await wip(db, tenant_id, branch), message="Work in progress")


@router.get("/manufacturing/quality/summary")
async def quality_summary(db: DbSession, user: CurrentUser, branch: ActiveBranchId, period: PeriodQuery):
    from app.modules.manufacturing.service.reports import quality_summary as summary
    tenant_id = _tenant(user)
    await require_permission("quality:read")(user)
    return success_response(data=await summary(db, tenant_id, branch, period), message="Quality summary")
