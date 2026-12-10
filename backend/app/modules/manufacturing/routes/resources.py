import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request

from app.core.deps import ActiveBranchId, CurrentUser, DbSession, require_permission
from app.core.exceptions import ForbiddenError, ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.accounting.service.workspace import resolve_branch
from app.modules.manufacturing import service
from app.modules.manufacturing.schemas import (
    MaterialIntakeCreate,
    MeterCreate,
    MeterReadingCreate,
    MeterReadingPost,
    MeterReadingReview,
    MeterUpdate,
    SupplySourceCreate,
    SupplySourceUpdate,
    UsageEntryCreate,
)


async def source_access(request: Request, user: CurrentUser):
    action = {"GET": "read", "POST": "create", "PATCH": "update", "DELETE": "delete"}[request.method]
    await require_permission(f"mrp:{action}")(user)


async def floor_access(request: Request, user: CurrentUser):
    action = {"GET": "read", "POST": "create", "PATCH": "update", "DELETE": "delete"}[request.method]
    await require_permission(f"shop_floor:{action}")(user)


sources_router = APIRouter(
    tags=["Manufacturing - Sources"], dependencies=[Depends(source_access)]
)
readings_router = APIRouter(
    tags=["Manufacturing - Meters, intake and usage"], dependencies=[Depends(floor_access)]
)


def _require_tenant(tenant_id) -> None:
    if tenant_id is None:
        raise ValidationError("This account has no tenant.")


def _assert_branch_access(user, branch_id) -> None:
    if branch_id is None or getattr(user, "branch_ids", None) is None:
        return
    allowed = {uuid.UUID(str(b)) for b in user.branch_ids}
    if branch_id not in allowed:
        raise ForbiddenError("This record belongs to another branch")


# ── Sources ────────────────────────────────────────────────────────────

@sources_router.get("/manufacturing/sources")
async def list_supply_sources(
    db: DbSession, current_user: CurrentUser, page_params: PageQuery, branch: ActiveBranchId,
    branch_id: uuid.UUID | None = Query(None), status: str | None = Query(None),
):
    _require_tenant(current_user.tenant_id)
    scoped = await resolve_branch(db, current_user, branch_id, branch)
    items = await service.list_supply_sources(
        db, current_user.tenant_id, page_params.offset, page_params.limit, scoped, status
    )
    total = await service.count_supply_sources(db, current_user.tenant_id, scoped, status)
    return paginated_response(
        items=[i.model_dump() for i in items], total=total,
        page=page_params.page, page_size=page_params.page_size,
        message="Sources retrieved successfully",
    )


@sources_router.post("/manufacturing/sources")
async def create_supply_source(
    data: SupplySourceCreate, db: DbSession, current_user: CurrentUser, branch: ActiveBranchId
):
    _require_tenant(current_user.tenant_id)
    scoped = await resolve_branch(db, current_user, data.branch_id, branch)
    obj = await service.create_supply_source(
        db, current_user.tenant_id, data.model_copy(update={"branch_id": scoped}), current_user.id
    )
    return success_response(
        data=obj.model_dump(), message="Source created successfully", status_code=201
    )


@sources_router.get("/manufacturing/sources/{id}")
async def get_supply_source(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.get_supply_source(db, current_user.tenant_id, id)
    _assert_branch_access(current_user, obj.branch_id)
    return success_response(data=obj.model_dump(), message="Source retrieved successfully")


@sources_router.patch("/manufacturing/sources/{id}")
async def update_supply_source(
    id: uuid.UUID, data: SupplySourceUpdate, db: DbSession, current_user: CurrentUser
):
    _require_tenant(current_user.tenant_id)
    current = await service.get_supply_source(db, current_user.tenant_id, id)
    _assert_branch_access(current_user, current.branch_id)
    obj = await service.update_supply_source(
        db, current_user.tenant_id, id, data, current_user.id
    )
    return success_response(data=obj.model_dump(), message="Source updated successfully")


@sources_router.delete("/manufacturing/sources/{id}")
async def delete_supply_source(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    current = await service.get_supply_source(db, current_user.tenant_id, id)
    _assert_branch_access(current_user, current.branch_id)
    await service.delete_supply_source(db, current_user.tenant_id, id)
    return success_response(message="Source deleted successfully")


# ── Meters ───────────────────────────────────────────────────────────────────

@sources_router.get("/manufacturing/meters")
async def list_meters(
    db: DbSession, current_user: CurrentUser, page_params: PageQuery, branch: ActiveBranchId,
    branch_id: uuid.UUID | None = Query(None),
    source_id: uuid.UUID | None = Query(None),
):
    _require_tenant(current_user.tenant_id)
    scoped = await resolve_branch(db, current_user, branch_id, branch)
    items = await service.list_meters(
        db, current_user.tenant_id, page_params.offset, page_params.limit, scoped, source_id
    )
    total = await service.count_meters(db, current_user.tenant_id, scoped, source_id)
    return paginated_response(
        items=[i.model_dump() for i in items], total=total,
        page=page_params.page, page_size=page_params.page_size,
        message="Meters retrieved successfully",
    )


@sources_router.post("/manufacturing/meters")
async def create_meter(
    data: MeterCreate, db: DbSession, current_user: CurrentUser, branch: ActiveBranchId
):
    _require_tenant(current_user.tenant_id)
    scoped = await resolve_branch(db, current_user, data.branch_id, branch)
    obj = await service.create_meter(
        db, current_user.tenant_id, data.model_copy(update={"branch_id": scoped})
    )
    return success_response(data=obj.model_dump(), message="Meter created successfully", status_code=201)


@sources_router.get("/manufacturing/meters/{id}")
async def get_meter(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.get_meter(db, current_user.tenant_id, id)
    _assert_branch_access(current_user, obj.branch_id)
    return success_response(data=obj.model_dump(), message="Meter retrieved successfully")


@sources_router.patch("/manufacturing/meters/{id}")
async def update_meter(
    id: uuid.UUID, data: MeterUpdate, db: DbSession, current_user: CurrentUser
):
    _require_tenant(current_user.tenant_id)
    current = await service.get_meter(db, current_user.tenant_id, id)
    _assert_branch_access(current_user, current.branch_id)
    obj = await service.update_meter(db, current_user.tenant_id, id, data)
    return success_response(data=obj.model_dump(), message="Meter updated successfully")


@sources_router.delete("/manufacturing/meters/{id}")
async def delete_meter(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    current = await service.get_meter(db, current_user.tenant_id, id)
    _assert_branch_access(current_user, current.branch_id)
    await service.delete_meter(db, current_user.tenant_id, id)
    return success_response(message="Meter deleted successfully")


# ── Meter readings ───────────────────────────────────────────────────────────

@readings_router.get("/manufacturing/meter-readings")
async def list_meter_readings(
    db: DbSession, current_user: CurrentUser, page_params: PageQuery,
    meter_id: uuid.UUID | None = Query(None), status: str | None = Query(None),
):
    _require_tenant(current_user.tenant_id)
    items = await service.list_meter_readings(
        db, current_user.tenant_id, page_params.offset, page_params.limit, meter_id, status
    )
    total = await service.count_meter_readings(db, current_user.tenant_id, meter_id, status)
    return paginated_response(
        items=[i.model_dump() for i in items], total=total,
        page=page_params.page, page_size=page_params.page_size,
        message="Meter readings retrieved successfully",
    )


@readings_router.get("/manufacturing/meters/{meter_id}/readings")
async def list_readings_for_meter(
    meter_id: uuid.UUID, db: DbSession, current_user: CurrentUser, page_params: PageQuery,
):
    _require_tenant(current_user.tenant_id)
    meter = await service.get_meter(db, current_user.tenant_id, meter_id)
    _assert_branch_access(current_user, meter.branch_id)
    items = await service.list_meter_readings(
        db, current_user.tenant_id, page_params.offset, page_params.limit, meter_id, None
    )
    total = await service.count_meter_readings(db, current_user.tenant_id, meter_id, None)
    return paginated_response(
        items=[i.model_dump() for i in items], total=total,
        page=page_params.page, page_size=page_params.page_size,
        message="Meter readings retrieved successfully",
    )


@readings_router.post("/manufacturing/meters/{meter_id}/readings")
async def create_meter_reading(
    meter_id: uuid.UUID, data: MeterReadingCreate, db: DbSession, current_user: CurrentUser,
):
    _require_tenant(current_user.tenant_id)
    meter = await service.get_meter(db, current_user.tenant_id, meter_id)
    _assert_branch_access(current_user, meter.branch_id)
    obj = await service.create_meter_reading(
        db, current_user.tenant_id, meter_id, data, current_user.id
    )
    return success_response(
        data=obj.model_dump(), message="Meter reading recorded successfully", status_code=201
    )


@readings_router.post("/manufacturing/meter-readings")
async def post_meter_reading(data: MeterReadingPost, db: DbSession, current_user: CurrentUser):
    """The same rules as recording on the meter: no lower reading without a correction/rollover/replacement and a reason, no
    duplicate meter + time, and a stated previous reading must match the last one."""
    return await create_meter_reading(data.meter_id, MeterReadingCreate(**data.model_dump(exclude={"meter_id"})), db, current_user)


@readings_router.get("/manufacturing/meter-readings/{id}")
async def get_meter_reading(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.get_meter_reading(db, current_user.tenant_id, id)
    return success_response(data=obj.model_dump(), message="Meter reading retrieved successfully")


@readings_router.post("/manufacturing/meter-readings/{id}/review")
async def review_meter_reading(
    id: uuid.UUID, data: MeterReadingReview, db: DbSession, current_user: CurrentUser,
):
    _require_tenant(current_user.tenant_id)
    from app.core.sod import is_owner_role as is_owner
    obj = await service.review_meter_reading(
        db, current_user.tenant_id, id, data, current_user.id, is_owner(current_user)
    )
    return success_response(data=obj.model_dump(), message="Meter reading reviewed successfully")


# ── Material intake ─────────────────────────────────────────────────────────────

@readings_router.get("/manufacturing/intakes")
async def list_material_intakes(
    db: DbSession, current_user: CurrentUser, page_params: PageQuery, branch: ActiveBranchId,
    branch_id: uuid.UUID | None = Query(None),
    source_id: uuid.UUID | None = Query(None),
):
    _require_tenant(current_user.tenant_id)
    scoped = await resolve_branch(db, current_user, branch_id, branch)
    items = await service.list_material_intakes(
        db, current_user.tenant_id, page_params.offset, page_params.limit, scoped, source_id
    )
    total = await service.count_material_intakes(
        db, current_user.tenant_id, scoped, source_id
    )
    return paginated_response(
        items=[i.model_dump() for i in items], total=total,
        page=page_params.page, page_size=page_params.page_size,
        message="Material intakes retrieved successfully",
    )


@readings_router.post("/manufacturing/intakes")
async def create_material_intake(
    data: MaterialIntakeCreate, db: DbSession, current_user: CurrentUser, branch: ActiveBranchId
):
    _require_tenant(current_user.tenant_id)
    scoped = await resolve_branch(db, current_user, data.branch_id, branch)
    obj = await service.create_material_intake(
        db, current_user.tenant_id, data.model_copy(update={"branch_id": scoped}), current_user.id
    )
    return success_response(
        data=obj.model_dump(), message="Material intake recorded successfully", status_code=201
    )


@readings_router.get("/manufacturing/intakes/{id}")
async def get_material_intake(id: uuid.UUID, db: DbSession, current_user: CurrentUser):
    _require_tenant(current_user.tenant_id)
    obj = await service.get_material_intake(db, current_user.tenant_id, id)
    _assert_branch_access(current_user, obj.branch_id)
    return success_response(data=obj.model_dump(), message="Material intake retrieved successfully")


# ── Usage ────────────────────────────────────────────────────────────

@readings_router.get("/manufacturing/usage")
async def list_balance_entries(
    db: DbSession, current_user: CurrentUser, page_params: PageQuery, branch: ActiveBranchId,
    branch_id: uuid.UUID | None = Query(None), category: str | None = Query(None),
    period_start: date | None = Query(None), period_end: date | None = Query(None),
):
    _require_tenant(current_user.tenant_id)
    scoped = await resolve_branch(db, current_user, branch_id, branch)
    items = await service.list_balance_entries(
        db, current_user.tenant_id, page_params.offset, page_params.limit, scoped,
        category, period_start, period_end,
    )
    total = await service.count_balance_entries(
        db, current_user.tenant_id, scoped, category, period_start, period_end
    )
    return paginated_response(
        items=[i.model_dump() for i in items], total=total,
        page=page_params.page, page_size=page_params.page_size,
        message="Usage entries retrieved successfully",
    )


@readings_router.post("/manufacturing/usage")
async def create_balance_entry(
    data: UsageEntryCreate, db: DbSession, current_user: CurrentUser, branch: ActiveBranchId
):
    _require_tenant(current_user.tenant_id)
    scoped = await resolve_branch(db, current_user, data.branch_id, branch)
    obj = await service.create_balance_entry(
        db, current_user.tenant_id, data.model_copy(update={"branch_id": scoped}), current_user.id
    )
    return success_response(
        data=obj.model_dump(), message="Usage entry recorded successfully", status_code=201
    )


@readings_router.get("/manufacturing/usage/summary")
async def usage_summary(
    period_start: date, period_end: date, db: DbSession, current_user: CurrentUser,
    branch: ActiveBranchId, branch_id: uuid.UUID | None = Query(None), resource: str = "water",
):
    _require_tenant(current_user.tenant_id)
    scoped = await resolve_branch(db, current_user, branch_id, branch)
    summary = await service.usage_summary(
        db, current_user.tenant_id, period_start, period_end, scoped, resource
    )
    return success_response(data=summary.model_dump(), message="Usage balance computed successfully")
