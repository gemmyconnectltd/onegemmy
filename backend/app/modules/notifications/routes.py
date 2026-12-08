import uuid
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.deps import CurrentUser, DbSession
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.accounting.service.workspace import encoded
from app.modules.notifications import admin, service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("")
async def my_notifications(db: DbSession, user: CurrentUser):
    data = await service.mine(db, user)
    await db.commit()
    return success_response(data=encoded(data))


@router.get("/all")
async def all_notifications(db: DbSession, user: CurrentUser, page: PageQuery, category: str | None = None, unread: bool = False,
                            search: str | None = None, from_date: date | None = None, to_date: date | None = None):
    data = await service.page(db, user, category=category, unread=unread, search=search, start=from_date, end=to_date, offset=page.offset, limit=page.limit)
    return paginated_response(items=encoded(data["items"]), total=data["total"], page=page.page, page_size=page.page_size,
                              summary={"unread": data["unread"], "unread_by_category": data["unread_by_category"]})


@router.post("/read")
async def read_all(db: DbSession, user: CurrentUser):
    return success_response(data=encoded(await service.mark_read(db, user)))


class SettingsIn(BaseModel):
    enabled: bool | None = None
    in_app: bool | None = None
    email: bool | None = None
    email_from_hour: int | None = None
    email_to_hour: int | None = None


class RuleIn(BaseModel):
    in_app: bool
    email: bool
    roles: list[str]
    branch_scope: str = "branch"
    severity: str | None = None


class RecipientIn(BaseModel):
    user_id: uuid.UUID
    event: str | None = None
    branch_id: uuid.UUID | None = None


async def _admin_only(user: CurrentUser) -> None:
    """Runs before the request body is read: someone who may not change notification settings is refused (403), not told what is wrong with the body."""
    admin.require_admin(user)


AdminOnly = [Depends(_admin_only)]


async def _owner_only(user: CurrentUser) -> None:
    """Deleting is for owners and administrators, never a permission grant (the same rule as every delete in Pesaa)."""
    from app.core.exceptions import ForbiddenError
    if not (user.is_superuser or (user.role or "").lower() in ("admin", "owner")):
        raise ForbiddenError("Only the owner or an administrator can remove a recipient")


@router.get("/admin", dependencies=AdminOnly)
async def admin_overview(db: DbSession, user: CurrentUser):
    return success_response(data=await admin.overview(db, user))


@router.put("/admin/settings", dependencies=AdminOnly)
async def admin_settings(data: SettingsIn, db: DbSession, user: CurrentUser):
    return success_response(data=await admin.save_settings(db, user, data.model_dump(exclude_unset=True)), message="Saved")


@router.put("/admin/rules/{event}", dependencies=AdminOnly)
async def admin_rule(event: str, data: RuleIn, db: DbSession, user: CurrentUser):
    return success_response(data=await admin.save_rule(db, user, event, data.model_dump()), message="Saved")


@router.post("/admin/recipients", dependencies=AdminOnly)
async def admin_add_recipient(data: RecipientIn, db: DbSession, user: CurrentUser):
    return success_response(data=await admin.add_recipient(db, user, data.user_id, data.event, data.branch_id), message="Recipient added")


@router.delete("/admin/recipients/{recipient_id}", dependencies=[Depends(_owner_only)])
async def admin_remove_recipient(recipient_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return success_response(data=await admin.remove_recipient(db, user, recipient_id), message="Recipient removed")


@router.get("/admin/deliveries", dependencies=AdminOnly)
async def admin_deliveries(db: DbSession, user: CurrentUser, page: PageQuery, status: str | None = None):
    data = await admin.deliveries(db, user, status, page.offset, page.limit)
    return paginated_response(items=encoded(data["items"]), total=data["total"], page=page.page, page_size=page.page_size)


@router.post("/admin/deliveries/{delivery_id}/retry", dependencies=AdminOnly)
async def admin_retry(delivery_id: uuid.UUID, db: DbSession, user: CurrentUser):
    await admin.retry(db, user, delivery_id)
    return success_response(data=None, message="Queued again")


@router.post("/admin/test-email", dependencies=AdminOnly)
async def admin_test_email(db: DbSession, user: CurrentUser):
    await admin.test_email(db, user)
    return success_response(data=None, message="Test email queued")


@router.post("/{notification_id}/read")
async def read_one(notification_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return success_response(data=encoded(await service.mark_read(db, user, notification_id)))
