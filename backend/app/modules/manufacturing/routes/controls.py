"""Segregation-of-duties settings: which approvals must be done by someone other than the person who created the record, per business
and per branch, and whether the owner may approve their own work. Only owners and administrators change them; every change is audited."""
import uuid

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.core.deps import CurrentUser, DbSession
from app.core.exceptions import ForbiddenError, ValidationError
from app.core.response import success_response
from app.core.sod import ACTIONS, is_owner, is_owner_role, rule_on

router = APIRouter(tags=["Manufacturing - Controls"])


class SodPolicy(BaseModel):
    rules: dict[str, bool] = {}
    branches: dict[uuid.UUID, dict[str, bool]] = {}
    owner_self_approve: bool = False


async def _view(db, tenant_id) -> dict:
    from app.modules.tenants.models import Tenant
    policy = (await db.execute(select(Tenant.sod_policy).where(Tenant.id == tenant_id))).scalar_one_or_none() or {}
    return {"actions": [{"key": k, "label": f"Nobody may {v}", "enforced": await rule_on(db, tenant_id, k)} for k, v in ACTIONS.items()],
            "rules": policy.get("rules") or {}, "branches": policy.get("branches") or {}, "owner_self_approve": bool(policy.get("owner_self_approve"))}


@router.get("/manufacturing/controls/segregation")
async def get_policy(db: DbSession, user: CurrentUser):
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant.")
    return success_response(data=await _view(db, user.tenant_id), message="Segregation of duties")


@router.put("/manufacturing/controls/segregation")
async def set_policy(data: SodPolicy, db: DbSession, user: CurrentUser):
    from app.modules.audit.service import record_audit
    from app.modules.tenants.models import Branch, Tenant
    if user.tenant_id is None:
        raise ValidationError("This account has no tenant.")
    if not is_owner(user):
        raise ForbiddenError("Only an owner or administrator can change segregation of duties")
    unknown = set(data.rules) | {k for b in data.branches.values() for k in b}
    if unknown - set(ACTIONS):
        raise ValidationError(f"Unknown rule: {', '.join(sorted(unknown - set(ACTIONS)))}")
    if data.branches:
        mine = set((await db.execute(select(Branch.id).where(Branch.tenant_id == user.tenant_id))).scalars().all())
        if set(data.branches) - mine:
            raise ValidationError("A branch is not in this business")
    tenant = await db.get(Tenant, user.tenant_id)
    before = tenant.sod_policy or {}
    if bool(before.get("owner_self_approve")) != data.owner_self_approve and not is_owner_role(user):
        raise ForbiddenError("Only the business owner can allow or stop the owner approving their own work")
    tenant.sod_policy = {"rules": data.rules, "branches": {str(k): v for k, v in data.branches.items()}, "owner_self_approve": data.owner_self_approve}
    await record_audit(db, tenant_id=user.tenant_id, actor_user_id=user.id, actor_name=user.full_name or user.email, action="sod.policy_changed",
                       entity_type="tenant", entity_id=str(user.tenant_id), summary="Segregation of duties changed",
                       changes={"before": before, "after": tenant.sod_policy})
    await db.commit()
    return success_response(data=await _view(db, user.tenant_id), message="Segregation of duties saved")
