"""Settings → Notifications: the business's switches, per-event rules, named recipients and the email history.
Owners and people who may change business settings (tenants:update) only."""
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.modules.notifications.engine import rule_of, setting_of
from app.modules.notifications.events import CATEGORIES, EVENTS
from app.modules.notifications.models import (
    NotificationDelivery,
    NotificationRecipient,
    NotificationRule,
    NotificationSetting,
)
from app.modules.tenants.models import Role, Tenant, User


def require_admin(user: Any) -> uuid.UUID:
    if user.tenant_id is None:
        raise ValidationError("This account has no business")
    if not (user.is_superuser or (user.role or "").lower() in ("admin", "owner") or "tenants:update" in user.permissions_names):
        raise ForbiddenError("Only the owner or an administrator can change notification settings")
    return user.tenant_id


async def overview(db: AsyncSession, user: Any) -> dict:
    tenant_id = require_admin(user)
    s = await setting_of(db, tenant_id)
    industry = (await db.execute(select(Tenant.industry).where(Tenant.id == tenant_id))).scalar_one_or_none()
    roles = sorted({"Owner", *(r.name for r in (await db.execute(select(Role).where(Role.tenant_id == tenant_id))).scalars())})
    people = (await db.execute(select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True)).order_by(User.full_name))).scalars().all()
    named = (await db.execute(select(NotificationRecipient).where(NotificationRecipient.tenant_id == tenant_id))).scalars().all()
    return {
        "settings": {"enabled": s.enabled, "in_app": s.in_app, "email": s.email, "email_from_hour": s.email_from_hour, "email_to_hour": s.email_to_hour},
        "categories": list(CATEGORIES),
        "events": [{"event": k, "category": v["category"], "label": v["label"], "note": v.get("note"), **(await rule_of(db, tenant_id, k))} for k, v in EVENTS.items()
                   if v.get("industry") in (None, industry)],
        "roles": roles,
        "people": [{"id": str(u.id), "name": u.full_name, "email": u.email} for u in people],
        "recipients": [{"id": str(n.id), "user_id": str(n.user_id), "event": n.event, "branch_id": str(n.branch_id) if n.branch_id else None} for n in named],
    }


async def save_settings(db: AsyncSession, user: Any, data: dict) -> dict:
    tenant_id = require_admin(user)
    for h in (data.get("email_from_hour"), data.get("email_to_hour")):
        if h is not None and not 0 <= h <= 23:
            raise ValidationError("Hours go from 0 to 23")
    row = (await db.execute(select(NotificationSetting).where(NotificationSetting.tenant_id == tenant_id))).scalar_one_or_none()
    if row is None:
        row = NotificationSetting(tenant_id=tenant_id)
        db.add(row)
    for k in ("enabled", "in_app", "email", "email_from_hour", "email_to_hour"):
        if k in data:
            setattr(row, k, data[k])
    await db.commit()
    return await overview(db, user)


async def save_rule(db: AsyncSession, user: Any, event: str, data: dict) -> dict:
    tenant_id = require_admin(user)
    if event not in EVENTS:
        raise NotFoundError("Unknown event")
    if data.get("branch_scope", "branch") not in ("branch", "all") or data.get("severity") not in (None, "info", "warning", "critical"):
        raise ValidationError("Choose a valid branch scope and severity")
    row = (await db.execute(select(NotificationRule).where(NotificationRule.tenant_id == tenant_id, NotificationRule.event == event))).scalar_one_or_none()
    if row is None:
        row = NotificationRule(tenant_id=tenant_id, event=event)
        db.add(row)
    current = await rule_of(db, tenant_id, event)
    for k in ("in_app", "email", "roles", "branch_scope", "severity"):
        setattr(row, k, data.get(k, current[k]))
    await db.commit()
    return await overview(db, user)


async def add_recipient(db: AsyncSession, user: Any, user_id: uuid.UUID, event: str | None, branch_id: uuid.UUID | None) -> dict:
    tenant_id = require_admin(user)
    if event is not None and event not in EVENTS:
        raise NotFoundError("Unknown event")
    person = await db.get(User, user_id)
    if person is None or person.tenant_id != tenant_id:
        raise NotFoundError("Choose someone from this business")
    db.add(NotificationRecipient(tenant_id=tenant_id, user_id=user_id, event=event, branch_id=branch_id))
    await db.commit()
    return await overview(db, user)


async def remove_recipient(db: AsyncSession, user: Any, recipient_id: uuid.UUID) -> dict:
    tenant_id = require_admin(user)
    await db.execute(delete(NotificationRecipient).where(NotificationRecipient.id == recipient_id, NotificationRecipient.tenant_id == tenant_id))
    await db.commit()
    return await overview(db, user)


async def deliveries(db: AsyncSession, user: Any, status: str | None, offset: int, limit: int) -> dict:
    tenant_id = require_admin(user)
    where = [NotificationDelivery.tenant_id == tenant_id] + ([NotificationDelivery.status == status] if status else [])
    total = (await db.execute(select(func.count()).select_from(NotificationDelivery).where(*where))).scalar_one()
    rows = (await db.execute(select(NotificationDelivery).where(*where).order_by(NotificationDelivery.created_at.desc()).offset(offset).limit(limit))).scalars().all()
    return {"total": total, "items": [{"id": str(d.id), "event": EVENTS.get(d.event, {}).get("label", d.event), "email": d.email, "subject": d.subject,
                                       "status": d.status, "attempts": d.attempts, "error": d.last_error, "created_at": d.created_at, "sent_at": d.sent_at}
                                      for d in rows]}


async def retry(db: AsyncSession, user: Any, delivery_id: uuid.UUID) -> None:
    tenant_id = require_admin(user)
    d = (await db.execute(select(NotificationDelivery).where(NotificationDelivery.id == delivery_id, NotificationDelivery.tenant_id == tenant_id))).scalar_one_or_none()
    if d is None:
        raise NotFoundError("Email not found")
    d.status, d.attempts, d.next_attempt_at = "queued", 0, datetime.now(UTC)
    await db.commit()


async def test_email(db: AsyncSession, user: Any) -> None:
    """Queue a test email to the person asking (sent within a minute; it shows in the history)."""
    from app.modules.notifications.engine import _email_html
    tenant_id = require_admin(user)
    from app.modules.tenants.models import Tenant
    business = (await db.get(Tenant, tenant_id)).name
    db.add(NotificationDelivery(tenant_id=tenant_id, event="test", user_id=user.id, email=user.email, subject="Pesaa test email",
                                html=_email_html("Notifications work", "This is a test from Settings → Notifications.", [], "/settings/notifications", business),
                                status="queued", dedupe_key=f"test:{user.id}:{datetime.now(UTC).timestamp()}", next_attempt_at=datetime.now(UTC)))
    await db.commit()
