"""Segregation of duties: the person who made or did something may not approve it.

One rule per kind of approval, set per business (tenants.sod_policy) and optionally per branch:

    {"rules": {"returns": true, ...}, "branches": {"<branch id>": {"returns": false}}, "owner_self_approve": false}

A missing rule takes its default. The manufacturing approvals (meter readings, BOMs, work orders, batch release) are always on by
default. The others are on by default for a business that manufactures (it has SKU profiles) and off for a plain shop, so a one-person
store keeps working until it chooses otherwise. The business owner may always approve their own work (production included); every
such approval is written to the audit log as an owner self-approval. Administrators and managers never approve their own work.
(`owner_self_approve` is kept in the stored policy for older clients; it no longer restricts the owner.)
"""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError

ACTIONS: dict[str, str] = {
    "meter_reading_review": "review a meter reading they recorded",
    "bom_approval": "approve a BOM they created",
    "work_order_approval": "approve a work order they created",
    "batch_release": "release a batch from a work order they completed",
    "stock_adjustment": "approve a stock adjustment they requested",
    "returns": "approve a return they recorded",
    "deposit_refund": "approve a container deposit refund they recorded",
    # Not an approval of one's own work, but the same switch: selling below the price list needs an approved price override.
    "price_override": "sell below the price list without an approved price override",
}
ALWAYS_DEFAULT = frozenset({"meter_reading_review", "bom_approval", "work_order_approval", "batch_release"})


async def is_manufacturer(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    """A business that makes its own stock. A restaurant, café or bar whose recipes are only dishes made when sold is not one: its
    stock is bought, so typed-in stock and ordinary adjustments stay as they were before it added a recipe."""
    from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile
    from app.modules.tenants.models import Tenant
    stmt = select(ManufacturingSkuProfile.id).where(ManufacturingSkuProfile.tenant_id == tenant_id)
    if (await db.execute(select(Tenant.industry).where(Tenant.id == tenant_id))).scalar_one_or_none() == "Hospitality":
        stmt = stmt.where(ManufacturingSkuProfile.make_mode != "at_sale")
    return (await db.execute(stmt.limit(1))).first() is not None


async def _policy(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    from app.modules.tenants.models import Tenant
    return (await db.execute(select(Tenant.sod_policy).where(Tenant.id == tenant_id))).scalar_one_or_none() or {}


async def rule_on(db: AsyncSession, tenant_id: uuid.UUID, action: str, branch_id: uuid.UUID | None = None) -> bool:
    policy = await _policy(db, tenant_id)
    branch_rules = (policy.get("branches") or {}).get(str(branch_id), {}) if branch_id else {}
    if action in branch_rules:
        return bool(branch_rules[action])
    rules = policy.get("rules") or {}
    if action in rules:
        return bool(rules[action])
    return action in ALWAYS_DEFAULT or await is_manufacturer(db, tenant_id)


async def enforce(db: AsyncSession, tenant_id: uuid.UUID, action: str, *, creator_id: uuid.UUID | None, actor_id: uuid.UUID | None,
                  actor_is_owner: bool = False, branch_id: uuid.UUID | None = None, entity_type: str = "", entity_id: str | None = None) -> None:
    """Refuse when the approver is the person who created the record, unless the business switched the rule off or the approver is the
    business owner (always allowed, and audited)."""
    if creator_id is None or actor_id is None or creator_id != actor_id:
        return
    if not await rule_on(db, tenant_id, action, branch_id):
        return
    if actor_is_owner:
        from app.modules.audit.service import record_audit
        await record_audit(db, tenant_id=tenant_id, actor_user_id=actor_id, actor_name=None, action="sod.owner_self_approval",
                           entity_type=entity_type or action, entity_id=entity_id, summary=f"Owner self-approved ({ACTIONS.get(action, action)})")
        return
    raise ForbiddenError(f"Segregation of duties: nobody may {ACTIONS.get(action, action)}. Someone else has to approve it.")


def is_owner(user) -> bool:
    return bool(getattr(user, "is_superuser", False) or (getattr(user, "role", "") or "").lower() in ("owner", "admin"))


def is_owner_role(user) -> bool:
    """Self-approval is for the business owner's role only: administrators and managers never approve their own work, whatever the
    setting."""
    return (getattr(user, "role", "") or "").strip().lower() in ("owner", "owner/ceo")
