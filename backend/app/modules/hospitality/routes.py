import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter

from app.core.branches import visible_branches
from app.core.deps import ActiveBranchId, CurrentUser, DbSession
from app.core.exceptions import ValidationError
from app.core.response import success_response
from app.modules.hospitality import extras, service
from app.modules.hospitality.schemas import (
    AddItemsIn,
    AreaIn,
    CancelIn,
    HoldIn,
    ItemPatch,
    MenuItemIn,
    MergeIn,
    ModifierGroupIn,
    MoveIn,
    OpenIn,
    OrderPatch,
    PayIn,
    RecipeIn,
    ReservationIn,
    ReservationPatch,
    ReservationStatusIn,
    SeatIn,
    StationIn,
    StatusIn,
    TableIn,
    TablesBulkIn,
    WasteIn,
)

router = APIRouter(prefix="/hospitality", tags=["Hospitality"])


def _tenant(user) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no business.")
    return user.tenant_id


def _has(user, permission: str) -> bool:
    return bool(user.is_superuser or permission in (getattr(user, "permissions_names", None) or []))


# ── Setup (hospitality:approve, see core/access.py) ──

@router.get("/setup")
async def get_setup(db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.setup(db, _tenant(user), visible_branches(user, active)))


@router.post("/areas")
async def add_area(data: AreaIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.save_area(db, _tenant(user), user, active, data), message="Dining area added", status_code=201)


@router.patch("/areas/{area_id}")
async def edit_area(area_id: uuid.UUID, data: AreaIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.save_area(db, _tenant(user), user, active, data, area_id), message="Dining area saved")


@router.post("/tables")
async def add_table(data: TableIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.save_table(db, _tenant(user), user, active, data), message="Table added", status_code=201)


@router.post("/tables/bulk")
async def add_tables(data: TablesBulkIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await service.add_tables(db, _tenant(user), user, active, data)
    return success_response(data=result, message=f"{result['added']} table{'s' if result['added'] != 1 else ''} added", status_code=201)


@router.patch("/tables/{table_id}")
async def edit_table(table_id: uuid.UUID, data: TableIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.save_table(db, _tenant(user), user, active, data, table_id), message="Table saved")


@router.post("/tables/{table_id}/hold")
async def hold_table(table_id: uuid.UUID, data: HoldIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await service.set_hold(db, _tenant(user), user, visible_branches(user, active), table_id, data.hold)
    return success_response(data=result, message=f"Table {result['name']} is {data.hold or 'ready'}")


@router.post("/stations")
async def add_station(data: StationIn, db: DbSession, user: CurrentUser):
    return success_response(data=await service.save_station(db, _tenant(user), user, data), message="Station added", status_code=201)


@router.patch("/stations/{station_id}")
async def edit_station(station_id: uuid.UUID, data: StationIn, db: DbSession, user: CurrentUser):
    return success_response(data=await service.save_station(db, _tenant(user), user, data, station_id), message="Station saved")


@router.post("/modifier-groups")
async def add_group(data: ModifierGroupIn, db: DbSession, user: CurrentUser):
    return success_response(data=await service.save_modifier_group(db, _tenant(user), user, data), message="Choices added", status_code=201)


@router.patch("/modifier-groups/{group_id}")
async def edit_group(group_id: uuid.UUID, data: ModifierGroupIn, db: DbSession, user: CurrentUser):
    return success_response(data=await service.save_modifier_group(db, _tenant(user), user, data, group_id), message="Choices saved")


@router.delete("/modifier-groups/{group_id}")
async def delete_group(group_id: uuid.UUID, db: DbSession, user: CurrentUser):
    await service.delete_modifier_group(db, _tenant(user), user, group_id)
    return success_response(data=None, message="Choices removed")


@router.put("/menu-items/{product_id}")
async def menu_item(product_id: uuid.UUID, data: MenuItemIn, db: DbSession, user: CurrentUser):
    result = await service.set_menu_item(db, _tenant(user), user, product_id, data.station_id, data.available)
    return success_response(data=result, message="Menu item saved")


# ── Service ──

@router.get("/menu")
async def get_menu(db: DbSession, user: CurrentUser, active: ActiveBranchId):
    branch = await service.resolve_branch(db, _tenant(user), user, active)
    return success_response(data=await service.menu(db, _tenant(user), branch))


@router.get("/floor")
async def get_floor(db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.floor(db, _tenant(user), visible_branches(user, active)))


@router.get("/summary")
async def get_summary(db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.summary(db, _tenant(user), visible_branches(user, active)))


@router.get("/kitchen")
async def get_kitchen(db: DbSession, user: CurrentUser, active: ActiveBranchId, station_id: uuid.UUID | None = None,
                      kind: Literal["kitchen", "bar"] | None = None):
    return success_response(data=await service.kitchen(db, _tenant(user), visible_branches(user, active), station_id, kind))


@router.post("/items/status")
async def item_status(data: StatusIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await service.set_status(db, _tenant(user), user, visible_branches(user, active), data.item_ids, data.status)
    return success_response(data=result, message=f"Marked {data.status}")


@router.post("/orders")
async def open_order(data: OpenIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await service.open_order(db, _tenant(user), user, active, visible_branches(user, active), data)
    return success_response(data=result, message=f"Order #{result['number']} opened", status_code=201)


@router.get("/orders/{order_id}")
async def get_order(order_id: uuid.UUID, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.get_order(db, _tenant(user), visible_branches(user, active), order_id))


@router.patch("/orders/{order_id}")
async def edit_order(order_id: uuid.UUID, data: OrderPatch, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.update_order(db, _tenant(user), user, visible_branches(user, active), order_id, data), message="Order saved")


@router.post("/orders/{order_id}/items")
async def add_items(order_id: uuid.UUID, data: AddItemsIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await service.add_items(db, _tenant(user), user, visible_branches(user, active), order_id, data)
    return success_response(data=result, message="Sent to the kitchen and bar" if data.send else "Added to the order")


@router.post("/orders/{order_id}/send")
async def send(order_id: uuid.UUID, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.send_items(db, _tenant(user), user, visible_branches(user, active), order_id), message="Sent to the kitchen and bar")


@router.patch("/items/{item_id}")
async def edit_item(item_id: uuid.UUID, data: ItemPatch, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.update_item(db, _tenant(user), user, visible_branches(user, active), item_id, data), message="Item saved")


@router.post("/items/{item_id}/cancel")
async def cancel_item(item_id: uuid.UUID, data: CancelIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    tenant_id = _tenant(user)
    result = await service.cancel_item(db, tenant_id, user, visible_branches(user, active), item_id, data.reason, _has(user, "hospitality:approve"))
    if data.waste_reason:
        item = next((i for i in result["items"] if i["id"] == str(item_id)), None)
        try:
            waste = await extras.record_waste(db, tenant_id, user, active, WasteIn(
                product_id=item["product_id"], variant_id=item.get("variant_id"), packaging_id=item.get("packaging_id"), quantity=item["quantity"], reason=data.waste_reason,
                note=f"Cancelled on order #{result['number']}" + (f": {data.reason}" if data.reason else "")))
            result["waste"] = {"recorded": True, "adjustments": [a["number"] for a in waste["adjustments"]]}
        except Exception as exc:  # noqa: BLE001 - the cancellation stands; say why the waste was not recorded
            await db.rollback()
            result["waste"] = {"recorded": False, "error": str(getattr(exc, "detail", None) or getattr(exc, "message", None) or exc)}
    return success_response(data=result, message="Item cancelled")


@router.post("/orders/{order_id}/move")
async def move(order_id: uuid.UUID, data: MoveIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await service.move_order(db, _tenant(user), user, visible_branches(user, active), order_id, data.table_id)
    return success_response(data=result, message=f"Moved to table {result['table']}")


@router.post("/orders/{order_id}/merge")
async def merge(order_id: uuid.UUID, data: MergeIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await service.merge_orders(db, _tenant(user), user, visible_branches(user, active), order_id, data.into_order_id)
    return success_response(data=result, message=f"Merged into order #{result['number']}")


@router.post("/orders/{order_id}/cancel")
async def cancel(order_id: uuid.UUID, data: CancelIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await service.cancel_order(db, _tenant(user), user, visible_branches(user, active), order_id, data.reason, _has(user, "hospitality:approve"))
    return success_response(data=result, message=f"Order #{result['number']} cancelled")


@router.post("/orders/{order_id}/bill")
async def bill(order_id: uuid.UUID, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await service.mark_bill(db, _tenant(user), user, visible_branches(user, active), order_id), message="Bill ready")


@router.post("/orders/{order_id}/pay")
async def pay(order_id: uuid.UUID, data: PayIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await service.pay(db, _tenant(user), user, visible_branches(user, active), order_id, data,
                               can_sell_credit=_has(user, "credit:create"), can_approve_credit=_has(user, "credit:approve"),
                               can_approve_sale=_has(user, "orders:approve"))
    return success_response(data=result, message=f"Paid: sale {result.get('sale_number') or ''}".strip(), status_code=201)


# ── Recipes and margins (saving a recipe needs hospitality:approve, see core/access.py) ──

@router.get("/recipes")
async def list_recipes(db: DbSession, user: CurrentUser):
    return success_response(data=await extras.recipes(db, _tenant(user)))


@router.put("/recipes/{product_id}")
async def save_recipe(product_id: uuid.UUID, data: RecipeIn, db: DbSession, user: CurrentUser):
    return success_response(data=await extras.save_recipe(db, _tenant(user), user, product_id, data), message="Recipe saved")


# ── Wastage ──

@router.get("/wastage")
async def list_wastage(db: DbSession, user: CurrentUser, active: ActiveBranchId, date_from: datetime | None = None, date_to: datetime | None = None):
    return success_response(data=await extras.wastage(db, _tenant(user), visible_branches(user, active), date_from, date_to))


@router.post("/wastage")
async def add_wastage(data: WasteIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await extras.record_waste(db, _tenant(user), user, active, data)
    pending = any(a.get("status") == "pending" for a in result["adjustments"])
    return success_response(data=result, message="Waste sent for approval" if pending else "Waste recorded", status_code=201)


# ── Reservations and the waiting list ──

@router.get("/reservations")
async def list_reservations(db: DbSession, user: CurrentUser, active: ActiveBranchId, date_from: datetime | None = None, date_to: datetime | None = None):
    return success_response(data=await extras.reservations(db, _tenant(user), visible_branches(user, active), date_from, date_to))


@router.post("/reservations")
async def add_reservation(data: ReservationIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await extras.save_reservation(db, _tenant(user), user, active, visible_branches(user, active), data)
    return success_response(data=result, message="Added to the waiting list" if result["status"] == "waiting" else "Reservation booked", status_code=201)


@router.patch("/reservations/{reservation_id}")
async def edit_reservation(reservation_id: uuid.UUID, data: ReservationPatch, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await extras.save_reservation(db, _tenant(user), user, active, visible_branches(user, active), data, reservation_id)
    return success_response(data=result, message="Reservation saved")


@router.post("/reservations/{reservation_id}/status")
async def reservation_status(reservation_id: uuid.UUID, data: ReservationStatusIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await extras.set_reservation_status(db, _tenant(user), user, visible_branches(user, active), reservation_id, data.status)
    return success_response(data=result, message="Reservation cancelled" if data.status == "cancelled" else "Marked as no-show")


@router.post("/reservations/{reservation_id}/seat")
async def seat(reservation_id: uuid.UUID, data: SeatIn, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    result = await extras.seat_reservation(db, _tenant(user), user, active, visible_branches(user, active), reservation_id, data.table_id)
    return success_response(data=result, message=f"Seated: order #{result['number']}")


# ── Starter setup, dashboard and reports (hospitality:approve, see core/access.py) ──

@router.post("/starter")
async def starter(db: DbSession, user: CurrentUser):
    result = await extras.starter(db, _tenant(user), user)
    return success_response(data=result, message=f"Added {', '.join(result['stations'])}", status_code=201)


@router.get("/dashboard")
async def dashboard(date_from: datetime, date_to: datetime, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await extras.dashboard(db, _tenant(user), user, visible_branches(user, active), date_from, date_to))


@router.get("/reports")
async def reports(date_from: datetime, date_to: datetime, db: DbSession, user: CurrentUser, active: ActiveBranchId):
    return success_response(data=await extras.report(db, _tenant(user), user, visible_branches(user, active), date_from, date_to))
