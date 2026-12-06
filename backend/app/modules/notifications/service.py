"""Create and read in-app notifications. Creating is idempotent per (person, dedupe key)."""
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.modules.notifications.models import UserNotification


async def notify(db: AsyncSession, tenant_id: uuid.UUID, user_ids: Iterable[uuid.UUID | None], *, kind: str, title: str,
                 body: str | None = None, link: str | None = None, dedupe_key: str) -> int:
    """Adds one notification per person (skipping anyone already notified about the same event). Caller commits."""
    people = {u for u in user_ids if u}
    if not people:
        return 0
    already = set((await db.execute(select(UserNotification.user_id).where(
        UserNotification.user_id.in_(people), UserNotification.dedupe_key == dedupe_key))).scalars())
    added = 0
    for user_id in people - already:
        db.add(UserNotification(tenant_id=tenant_id, user_id=user_id, kind=kind, title=title[:200], body=body, link=link,
                                dedupe_key=dedupe_key[:200], created_at=datetime.now(UTC)))
        added += 1
    if added:
        await db.flush()
    return added


def _tenant(user) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no business")
    return user.tenant_id


async def mine(db: AsyncSession, user, limit: int = 30) -> dict:
    tenant_id = _tenant(user)
    rows = (await db.execute(select(UserNotification).where(UserNotification.tenant_id == tenant_id, UserNotification.user_id == user.id)
                             .order_by(UserNotification.created_at.desc()).limit(limit))).scalars().all()
    unread = (await db.execute(select(func.count()).select_from(UserNotification).where(
        UserNotification.tenant_id == tenant_id, UserNotification.user_id == user.id, UserNotification.read_at.is_(None)))).scalar_one()
    return {"unread": unread, "items": [{"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "link": n.link,
                                         "read": n.read_at is not None, "created_at": n.created_at} for n in rows]}


async def mark_read(db: AsyncSession, user, notification_id: uuid.UUID | None = None) -> dict:
    tenant_id = _tenant(user)
    stmt = update(UserNotification).where(UserNotification.tenant_id == tenant_id, UserNotification.user_id == user.id,
                                          UserNotification.read_at.is_(None))
    if notification_id is not None:
        found = (await db.execute(select(UserNotification.id).where(UserNotification.id == notification_id, UserNotification.user_id == user.id,
                                                                    UserNotification.tenant_id == tenant_id))).first()
        if found is None:
            raise NotFoundError("Notification not found")
        stmt = stmt.where(UserNotification.id == notification_id)
    await db.execute(stmt.values(read_at=datetime.now(UTC)))
    await db.commit()
    return await mine(db, user)
