import uuid

from fastapi import APIRouter

from app.core.deps import CurrentUser, DbSession
from app.core.response import success_response
from app.modules.accounting.service.workspace import encoded
from app.modules.notifications import service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("")
async def my_notifications(db: DbSession, user: CurrentUser):
    data = await service.mine(db, user)
    await db.commit()
    return success_response(data=encoded(data))


@router.post("/read")
async def read_all(db: DbSession, user: CurrentUser):
    return success_response(data=encoded(await service.mark_read(db, user)))


@router.post("/{notification_id}/read")
async def read_one(notification_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return success_response(data=encoded(await service.mark_read(db, user, notification_id)))
