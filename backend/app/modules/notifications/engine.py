"""One way for every module to tell people about a business event.

publish(): settings → the event's rule → who (roles, named people, direct recipients; limited to the event's branch when the
rule says so; never the person who caused it) → in-app notifications and queued emails, in the caller's transaction (no
commit). Emails are sent later by deliver_due() outside any business transaction, with retries, so a mail failure never
undoes a sale. Deduplicated by key: the same event never reaches the same person twice."""
import html
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.modules.notifications.events import EVENTS, OWNER
from app.modules.notifications.models import (
    NotificationDelivery,
    NotificationRecipient,
    NotificationRule,
    NotificationSetting,
)
from app.modules.notifications.service import notify
from app.modules.tenants.models import Role, User

log = get_logger("notifications")
MAX_ATTEMPTS = 5


async def setting_of(db: AsyncSession, tenant_id: uuid.UUID) -> NotificationSetting:
    row = (await db.execute(select(NotificationSetting).where(NotificationSetting.tenant_id == tenant_id))).scalar_one_or_none()
    return row or NotificationSetting(tenant_id=tenant_id, enabled=True, in_app=True, email=True)


async def rule_of(db: AsyncSession, tenant_id: uuid.UUID, event: str) -> dict:
    d = EVENTS[event]
    row = (await db.execute(select(NotificationRule).where(NotificationRule.tenant_id == tenant_id, NotificationRule.event == event))).scalar_one_or_none()
    if row is None:
        return {"in_app": True, "email": d["email"], "roles": list(d["roles"]), "branch_scope": "branch", "severity": d["severity"]}
    return {"in_app": row.in_app, "email": row.email, "roles": list(row.roles or []), "branch_scope": row.branch_scope, "severity": row.severity or d["severity"]}


def _in_branch(user: User, branch_id: uuid.UUID | None) -> bool:
    """Business-wide people see every branch; people limited to branches only theirs."""
    if branch_id is None:
        return True
    if user.branch_ids is not None:
        return str(branch_id) in {str(b) for b in user.branch_ids}
    return user.branch_id is None or user.branch_id == branch_id


async def recipients(db: AsyncSession, tenant_id: uuid.UUID, event: str, rule: dict, branch_ids: list[uuid.UUID | None],
                     direct: set[uuid.UUID]) -> list[User]:
    roles = set(rule["roles"])
    named = (await db.execute(select(NotificationRecipient).where(
        NotificationRecipient.tenant_id == tenant_id, or_(NotificationRecipient.event == event, NotificationRecipient.event.is_(None))))).scalars().all()
    role_ids = {r.id for r in (await db.execute(select(Role).where(Role.tenant_id == tenant_id, Role.name.in_(roles)))).scalars()} if roles else set()
    users = (await db.execute(select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True)))).scalars().all()
    scoped = rule["branch_scope"] == "branch" and any(branch_ids)
    out = []
    for u in users:
        by_role = (OWNER in roles and u.is_superuser) or (u.role_id in role_ids)
        if by_role and scoped and not any(_in_branch(u, b) for b in branch_ids):
            by_role = False
        by_name = any(n.user_id == u.id and (n.branch_id is None or n.branch_id in branch_ids) for n in named)
        if u.id in direct or by_role or by_name:
            out.append(u)
    return out


def _email_html(title: str, intro: str, details: list[tuple[str, str]], link: str | None, business: str) -> str:
    from app.core.email import _branded_html, _button_html
    rows = "".join(f'<tr><td style="padding:4px 12px 4px 0;color:#8a857c;font-size:13px;">{html.escape(k)}</td>'
                   f'<td style="padding:4px 0;font-size:13px;color:#1c1917;font-weight:600;">{html.escape(str(v))}</td></tr>' for k, v in details if v not in (None, ""))
    body = (f'<p style="margin:0 0 12px;">{html.escape(intro)}</p>'
            f'<table role="presentation" cellpadding="0" cellspacing="0">{rows}<tr><td style="padding:4px 12px 4px 0;color:#8a857c;font-size:13px;">Business</td>'
            f'<td style="font-size:13px;font-weight:600;">{html.escape(business)}</td></tr></table>'
            + (_button_html(f"{settings.FRONTEND_URL.rstrip('/')}{link}", "Open in Pesaa") if link else "")
            + '<p style="margin:16px 0 0;font-size:12px;color:#a8a39a;">Sign in to Pesaa to act on it. Nothing can be approved from this email.</p>')
    return _branded_html(title, body, preheader=intro[:120])


async def publish(db: AsyncSession, tenant_id: uuid.UUID, event: str, *, title: str, body: str, dedupe: str, link: str | None = None,
                  branch_ids: list[uuid.UUID | None] | None = None, reference: str | None = None, details: list[tuple[str, str]] | None = None,
                  to: set[uuid.UUID] | None = None, actor: uuid.UUID | None = None, severity: str | None = None) -> int:
    """Tell the right people about one event. Never raises: a notification problem must not break the business action."""
    try:
        conf = await setting_of(db, tenant_id)
        if not conf.enabled:
            return 0
        rule = await rule_of(db, tenant_id, event)
        branches = branch_ids or [None]
        people = [u for u in await recipients(db, tenant_id, event, rule, branches, set(to or ())) if u.id != actor]
        if not people:
            return 0
        level = severity or rule["severity"]
        category = EVENTS[event]["category"]
        if conf.in_app and rule["in_app"]:
            await notify(db, tenant_id, [u.id for u in people], kind=event, title=title, body=body, link=link, dedupe_key=dedupe,
                         category=category, severity=level, branch_id=next((b for b in branches if b), None), reference=reference)
        if conf.email and rule["email"]:
            from app.modules.tenants.models import Tenant
            business = (await db.get(Tenant, tenant_id)).name
            page = _email_html(title, body, [("Reference", reference or ""), *(details or [])], link, business)
            subject = f"{'Approval required — ' if event == 'approval.requested' else ''}{title}"[:250]
            seen = set((await db.execute(select(NotificationDelivery.dedupe_key).where(
                NotificationDelivery.tenant_id == tenant_id, NotificationDelivery.dedupe_key.in_([f"{dedupe}:{u.id}"[:220] for u in people])))).scalars())
            for u in people:
                key = f"{dedupe}:{u.id}"[:220]
                if u.email and key not in seen:
                    db.add(NotificationDelivery(tenant_id=tenant_id, event=event, user_id=u.id, email=u.email, subject=subject, html=page,
                                                status="queued", dedupe_key=key, next_attempt_at=datetime.now(UTC)))
        await db.flush()
        return len(people)
    except Exception:
        log.exception("notifications.publish_failed", extra={"_extra_fields": {"event": event}})
        return 0


def _allowed_now(conf: NotificationSetting, now: datetime) -> bool:
    if conf.email_from_hour is None or conf.email_to_hour is None:
        return True
    h = now.hour
    a, b = conf.email_from_hour, conf.email_to_hour
    return a <= h < b if a <= b else (h >= a or h < b)


async def deliver_due(db: AsyncSession, limit: int = 50, send=None) -> int:
    """Send queued emails that are due. Failures retry with growing waits (1, 2, 4, 8 min), then stop as failed with the reason."""
    from app.core.email import send_email_message
    send = send or (lambda to, subject, page: send_email_message(to, subject, page, sender="admin", raise_errors=True, kind="notification"))
    now = datetime.now(UTC)
    rows = (await db.execute(select(NotificationDelivery).where(NotificationDelivery.status == "queued", NotificationDelivery.next_attempt_at <= now)
                             .order_by(NotificationDelivery.next_attempt_at).limit(limit).with_for_update(skip_locked=True))).scalars().all()
    confs: dict[uuid.UUID, NotificationSetting] = {}
    done = 0
    for d in rows:
        conf = confs.get(d.tenant_id) or confs.setdefault(d.tenant_id, await setting_of(db, d.tenant_id))
        if not _allowed_now(conf, now):
            d.next_attempt_at = now + timedelta(minutes=30)
            continue
        d.attempts += 1
        try:
            await send(d.email, d.subject, d.html)
            d.status, d.sent_at, d.last_error = "sent", now, None
            done += 1
        except Exception as e:  # noqa: BLE001
            d.last_error = str(e)[:500] or e.__class__.__name__
            if d.attempts >= MAX_ATTEMPTS:
                d.status = "failed"
            else:
                d.next_attempt_at = now + timedelta(minutes=2 ** (d.attempts - 1))
    await db.commit()
    return done


async def run_forever() -> None:
    """Started with the app: sends queued emails every 30 seconds and checks stock levels every 15 minutes."""
    import asyncio

    from app.core.database import AsyncSessionLocal
    tick = 0
    while True:
        try:
            async with AsyncSessionLocal() as session:
                await deliver_due(session)
            if tick % 30 == 0:
                from app.modules.notifications.stock_alerts import check_all
                async with AsyncSessionLocal() as session:
                    await check_all(session)
        except Exception:
            log.exception("notifications.worker_failed")
        tick += 1
        await asyncio.sleep(30)
