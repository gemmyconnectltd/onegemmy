"""Transferring a business's ownership from one email to another (platform administrators only).

One transaction moves ownership: the new owner gets full access, the previous owner becomes an administrator or loses
access, and the change is audited with its reason. The new owner can be someone already in the business (promoted) or a
new email (an account is created and invited with a temporary password). An email that belongs to another business or
to Pesaa staff is refused: an account belongs to one business. Passwords are never returned."""
import html
import secrets
import uuid
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select

from app.core.deps import DbSession, SuperUser
from app.core.email import send_invite_email, send_notice_email
from app.core.exceptions import ConflictError, ValidationError
from app.core.response import success_response
from app.core.security import hash_password
from app.modules.admin.analytics import invalidate_analytics_cache
from app.modules.admin.lifecycle import audit, get_tenant
from app.modules.audit.models import AuditLog
from app.modules.tenants import service
from app.modules.tenants.models import Tenant, User
from app.modules.tenants.repository import UserRepository

router = APIRouter(prefix="/admin", tags=["Super Admin"])
ACTION = "tenant.ownership_transfer"


class OwnershipTransfer(BaseModel):
    new_owner_email: EmailStr
    new_owner_name: str | None = Field(default=None, max_length=255)
    # When the business has more than one owner, which one hands over. Optional with a single owner.
    from_user_id: uuid.UUID | None = None
    previous_owner: Literal["admin", "deactivate"] = "admin"
    update_business_email: bool = False
    reason: str = Field(min_length=5, max_length=1000)
    confirm_name: str
    notify: bool = True

    @field_validator("new_owner_email", mode="before")
    @classmethod
    def _email(cls, v: str) -> str:
        return (v or "").strip().lower()

    @field_validator("new_owner_name", "reason", "confirm_name", mode="before")
    @classmethod
    def _trim(cls, v: str | None) -> str | None:
        return v.strip() if isinstance(v, str) else v


def _person(u: User) -> dict:
    return {"id": str(u.id), "full_name": u.full_name, "email": u.email, "is_active": u.is_active,
            "last_login": u.last_login.isoformat() if u.last_login else None}


async def _owners(db, tenant_id: uuid.UUID) -> list[User]:
    return list((await db.execute(select(User).where(
        User.tenant_id == tenant_id, User.is_superuser.is_(True), User.is_active.is_(True)).order_by(User.created_at))).scalars().all())


@router.get("/tenants/{tenant_id}/ownership")
async def ownership(tenant_id: uuid.UUID, db: DbSession, _: SuperUser):
    """The current owner(s) and the business's past ownership transfers, newest first."""
    await get_tenant(db, tenant_id)
    rows = (await db.execute(select(AuditLog).where(
        AuditLog.action == ACTION, AuditLog.entity_type == "tenant", AuditLog.entity_id == str(tenant_id),
    ).order_by(AuditLog.created_at.desc()).limit(20))).scalars().all()
    history = [{
        "at": r.created_at.isoformat() if r.created_at else None, "by": r.actor_name,
        "from_email": (r.changes or {}).get("from", {}).get("email"), "to_email": (r.changes or {}).get("to", {}).get("email"),
        "new_account": (r.changes or {}).get("to", {}).get("new_account", False),
        "previous_owner": (r.changes or {}).get("previous_owner"), "reason": (r.changes or {}).get("reason"),
    } for r in rows]
    return success_response(data={"owners": [_person(u) for u in await _owners(db, tenant_id)], "history": history})


@router.post("/tenants/{tenant_id}/transfer-ownership")
async def transfer_ownership(tenant_id: uuid.UUID, data: OwnershipTransfer, db: DbSession, admin: SuperUser):
    # Locks the business so two transfers can't run at once and leave two owners.
    tenant = (await db.execute(select(Tenant).where(Tenant.id == tenant_id).with_for_update())).scalar_one_or_none()
    if tenant is None:
        await get_tenant(db, tenant_id)  # raises "Business not found"
    if tenant.archived_at is not None:
        raise ValidationError("This business is archived")
    if data.confirm_name != tenant.name.strip():
        raise ValidationError("The business name does not match")

    owners = await _owners(db, tenant_id)
    if data.from_user_id:
        previous = next((u for u in owners if u.id == data.from_user_id), None)
        if previous is None:
            raise ValidationError("That person isn't an owner of this business")
    elif len(owners) > 1:
        raise ValidationError("This business has more than one owner. Choose which one hands over ownership.")
    else:
        previous = owners[0] if owners else None  # a business left without an owner simply gets one

    email = str(data.new_owner_email)
    if previous and previous.email.lower() == email:
        raise ValidationError("That email already belongs to the current owner. Enter the new owner's email.")
    target = await UserRepository(db).get_by_email_global(email)
    if target is not None and target.tenant_id != tenant_id:
        raise ConflictError("This email is used by an account in another business, or by Pesaa staff. Use a different email.")
    if target is not None and target.is_superuser and target.is_active:
        raise ConflictError(f"{target.email} is already an owner of this business")

    owner_role = await service.resolve_role_id(db, tenant_id, "owner")
    temp_password: str | None = None
    if target is None:
        if not data.new_owner_name or len(data.new_owner_name) < 2:
            raise ValidationError("Enter the new owner's full name: this email has no account yet.")
        temp_password = secrets.token_urlsafe(12)
        target = User(tenant_id=tenant_id, email=email, full_name=data.new_owner_name, hashed_password=hash_password(temp_password),
                      must_change_password=True)
        db.add(target)
    was_active = bool(target.is_active) if target.id else False
    # Full access everywhere: no branch limits or switched-off modules carry over from an employee account.
    target.role, target.role_id, target.is_superuser, target.is_active = "owner", owner_role, True, True
    target.branch_id, target.branch_ids, target.disabled_modules = None, None, None

    previous_now = None
    if previous:
        previous.is_superuser = False
        previous.role, previous.role_id = "admin", await service.resolve_role_id(db, tenant_id, "admin")
        if data.previous_owner == "deactivate":
            previous.is_active = False
        previous_now = "deactivated" if data.previous_owner == "deactivate" else "admin"
    old_business_email = tenant.email
    if data.update_business_email:
        tenant.email = email
    await db.flush()

    new_account = temp_password is not None
    await audit(db, admin, tenant, ACTION,
                f"Ownership of '{tenant.name}' transferred from {previous.email if previous else 'no owner'} to {email}", {
                    "from": {"id": str(previous.id), "email": previous.email} if previous else None,
                    "to": {"id": str(target.id), "email": email, "new_account": new_account, "reactivated": bool(target.id) and not new_account and not was_active},
                    "previous_owner": previous_now, "reason": data.reason,
                    "business_email": {"before": old_business_email, "after": tenant.email} if data.update_business_email else None,
                })
    await db.commit()
    invalidate_analytics_cache()

    name = html.escape(tenant.name)
    emailed = {"new_owner": False, "previous_owner": False}
    if new_account:  # the invite carries the sign-in details; it is always sent, or the new owner couldn't sign in
        emailed["new_owner"] = await send_invite_email(to=email, full_name=target.full_name, tenant_name=tenant.name, temp_password=temp_password)
    elif data.notify:
        emailed["new_owner"] = await send_notice_email(
            email, f"You are now the owner of {tenant.name} on Pesaa", "You are now the owner",
            f"<p>Hi {html.escape(target.full_name or 'there')},</p><p>You are now the owner of <strong>{name}</strong> on Pesaa, "
            "with full access to every part of the business. Sign in with your usual email and password.</p>",
            "Ownership of the business is now yours.")
    if previous and data.notify:
        after = ("You keep access as an administrator." if previous_now == "admin"
                 else "Your access to the business has been closed.")
        emailed["previous_owner"] = await send_notice_email(
            previous.email, f"Ownership of {tenant.name} has been transferred", "Ownership transferred",
            f"<p>Hi {html.escape(previous.full_name or 'there')},</p><p>Ownership of <strong>{name}</strong> on Pesaa has been "
            f"transferred to {html.escape(email)}. {after}</p><p>If you didn't expect this, reply to this email or contact Pesaa support straight away.</p>",
            "The business has a new owner.")

    return success_response(data={
        "owner": {**_person(target), "new_account": new_account},
        "previous_owner": {"email": previous.email, "now": previous_now} if previous else None,
        "emailed": emailed,
    }, message="Ownership transferred")
