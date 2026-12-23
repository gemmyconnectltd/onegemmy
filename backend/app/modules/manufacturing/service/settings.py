"""Manufacturing workflow switches, per business (`Tenant.features["manufacturing_settings"]`).

Every newer workflow is OFF until the business switches it on, so a business already producing keeps exactly the flow it has: approve,
then complete once, materials taken at completion for the planned quantities (backflush), material cost only. The switches are checked
in the services (`require`), not only on the screens, so calling the API directly can't use a workflow the business hasn't chosen.

Switching a workflow off later never rewrites what was recorded with it: posted journals, stock movements, consumption and output records
stay as they are; the switch only decides which actions are offered from then on.

The module itself stays on/off with `Tenant.features["manufacturing"]`, which these settings never change.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, ValidationError
from app.modules.tenants.models import Tenant

# key → (label, what switching it on means). Order is the order shown in Manufacturing › Settings.
SWITCHES: dict[str, tuple[str, str]] = {
    "reservations_binding": ("Hold reserved materials", "Materials reserved for an approved work order can't be sold, transferred or adjusted away."),
    "actual_consumption": ("Record actual consumption", "Record what each material really used, with wastage, damage and returns, instead of the planned quantity."),
    "partial_production": ("Partial production", "Record output in several runs, each with its own batch, and cancel what's left."),
    "conversion_costing": ("Labour, machine and overhead costs", "Add labour, machine and overhead costs to each output, from rates you set."),
    "material_issuance": ("Issue materials before production", "Issue materials to the work order before production (work in progress), with returns of what's unused."),
    "rework_orders": ("Rework orders", "Rework a rejected or held batch as its own order, with extra materials and costs, then inspect it again."),
    "mrp": ("Material planning (MRP)", "See shortages across open work orders and raise purchase requests for them."),
    "scheduling": ("Scheduling and work centres", "Plan work orders on work centres with capacity, shifts and conflict checks."),
    "routing": ("Production stages and by-products", "Run a work order through stages and record by-products and co-products."),
    "daily_check_blocks_sales": ("Block refill sales without today's water check",
                                 ("Products made when sold (refills) can't be sold until today's daily check is recorded and passed for the branch "
                                  "(Manufacturing › Quality).")),
    "refills_allow_short": ("Allow refills when stock shows short",
                            ("Refills and exchanges still sell when a material shows short (for example water not counted yet). Stock may go "
                             "below zero; each such sale is flagged and listed in the short-stock report below.")),
}
INDUSTRIES = ("general", "water", "food", "bakery", "furniture", "cosmetics", "chemicals", "packaging", "agro_processing", "assembly")
DEFAULTS: dict[str, Any] = {**{key: False for key in SWITCHES}, "industry": "general"}


def _read(features: dict | None) -> dict[str, Any]:
    saved = (features or {}).get("manufacturing_settings") or {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


async def get_settings(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, Any]:
    features = (await db.execute(select(Tenant.features).where(Tenant.id == tenant_id))).scalar_one_or_none()
    return _read(features)


async def is_on(db: AsyncSession, tenant_id: uuid.UUID, key: str) -> bool:
    return bool((await get_settings(db, tenant_id)).get(key))


async def require(db: AsyncSession, tenant_id: uuid.UUID, key: str) -> None:
    """Refuse an action of a workflow this business hasn't switched on."""
    if not await is_on(db, tenant_id, key):
        label = SWITCHES[key][0]
        raise ForbiddenError(f"{label} is not switched on for this business. An owner can switch it on in Manufacturing › Settings.")


async def update_settings(db: AsyncSession, tenant_id: uuid.UUID, patch: dict[str, Any], actor_id: uuid.UUID | None = None) -> dict[str, Any]:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise ValidationError("Business not found")
    if "industry" in patch and patch["industry"] not in INDUSTRIES:
        raise ValidationError(f"Industry must be one of: {', '.join(INDUSTRIES)}")
    before = _read(tenant.features)
    after = {**before, **{k: (bool(v) if k in SWITCHES else v) for k, v in patch.items() if k in DEFAULTS}}
    tenant.features = {**(tenant.features or {}), "manufacturing_settings": after}  # a new dict, so the JSON column is saved
    changed = {k: {"from": before[k], "to": after[k]} for k in DEFAULTS if before[k] != after[k]}
    if changed:
        from app.modules.audit.service import record_audit
        await record_audit(db, tenant_id=tenant_id, actor_user_id=actor_id, actor_name=None, action="manufacturing.settings", entity_type="tenant",
                           entity_id=str(tenant_id), summary="Manufacturing workflows changed: " + ", ".join(
                               f"{SWITCHES[k][0] if k in SWITCHES else k} {'on' if v['to'] is True else 'off' if v['to'] is False else v['to']}"
                               for k, v in changed.items()), changes=changed)
    await db.flush()
    return after


def describe() -> list[dict[str, str]]:
    """The switches for the settings screen."""
    return [{"key": k, "label": label, "help": help_text} for k, (label, help_text) in SWITCHES.items()]
