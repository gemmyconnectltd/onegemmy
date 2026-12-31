"""Super Admin › Module management › Modules by industry.

Which specialist modules and Point of Sale add-ons each industry (and kind of business) uses, and switching existing businesses
to match. Same rules and safeguards as scripts/apply_industry_modules.py.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.deps import DbSession, SuperUser
from app.core.exceptions import NotFoundError
from app.core.response import success_response
from app.modules.tenants.industry_catalogue import business_counts, load_catalogue
from app.modules.tenants.industry_modules import (
    ADDON_NEEDS,
    CORE_MODULES,
    POS_ADDONS,
    SPECIALIST_MODULES,
)
from app.modules.tenants.industry_rules import (
    PART,
    apply_changes,
    load_rules,
    move_business,
    plan_changes,
    save_rules,
)
from app.modules.tenants.models import FeatureFlag, ModuleFeature, Tenant
from app.modules.tenants.service.feature import DEPENDENCIES

router = APIRouter(prefix="/admin/industry-modules", tags=["Super Admin"])

Industry = Annotated[str | None, Query(max_length=100)]


class RulesIn(BaseModel):
    industries: dict[str, list[str]] = Field(default_factory=dict)
    # Kinds that differ from their industry; a kind left out follows its industry.
    kinds: dict[str, list[str]] = Field(default_factory=dict)


class ApplyIn(BaseModel):
    industry: str | None = Field(None, max_length=100)
    override: bool = False
    # Only these businesses; left out, every business that would change is updated.
    tenant_ids: list[uuid.UUID] | None = Field(None, max_length=5000)


async def _overview(db: DbSession) -> dict:
    rules = await load_rules(db)
    names = dict((await db.execute(select(FeatureFlag.key, FeatureFlag.name))).all())
    catalogue = await load_catalogue(db)
    industry_counts, kind_counts = await business_counts(db, catalogue)
    return {
        "modules": [
            {
                "key": k,
                "name": names.get(k, k),
                "needs": [n for n in DEPENDENCIES.get(k, ()) if n in SPECIALIST_MODULES],
            }
            for k in sorted(SPECIALIST_MODULES, key=lambda k: names.get(k, k))
        ],
        # Submodules and features that can be switched off for an industry, as rule keys ("part:<key>").
        "parts": [
            {"key": PART + f.key, "name": f.name, "module": f.module_key, "module_name": names.get(f.module_key, f.module_key),
             "parent": PART + f.parent_key if f.parent_key else None, "level": f.level, "description": f.description}
            for f in (await db.execute(select(ModuleFeature).order_by(ModuleFeature.module_key, ModuleFeature.sort_order,
                                                                     ModuleFeature.key))).scalars()
        ],
        # The Point of Sale is on for everyone; these are its add-ons, set by industry like a module.
        "pos_addons": [
            {"key": k, "name": name, "needs": list(ADDON_NEEDS.get(k, ()))} for k, (_column, name) in POS_ADDONS.items()
        ],
        "core": [
            {"key": k, "name": names.get(k, k)}
            for k in sorted(CORE_MODULES, key=lambda k: names.get(k, k))
        ],
        "industries": [
            {
                "value": i["value"],
                "label": i["label"],
                "modules": sorted(rules.industries[i["value"]]),
                "active": i.get("active", True),
                "businesses": industry_counts.get(i["value"], 0),
                "kinds": [
                    {
                        "value": k["value"],
                        "label": k["label"],
                        "modules": sorted(rules.kinds[k["value"]])
                        if k["value"] in rules.kinds
                        else None,
                        "businesses": kind_counts.get(k["value"], 0),
                    }
                    for k in catalogue.kinds.get(i["value"], [])
                ],
            }
            for i in catalogue.industries
        ],
    }


@router.get("")
async def industry_modules(db: DbSession, _: SuperUser):
    return success_response(data=await _overview(db))


@router.put("")
async def update_industry_modules(data: RulesIn, db: DbSession, admin: SuperUser):
    await save_rules(
        db,
        data.industries,
        data.kinds,
        actor_id=admin.id,
        actor_name=admin.full_name or admin.email,
    )
    await db.commit()
    return success_response(data=await _overview(db), message="Modules by industry saved")


def _row(change) -> dict:
    t = change.tenant
    return {
        "tenant_id": str(t.id),
        "name": t.name,
        "slug": t.slug,
        "industry": t.industry,
        "business_kind": t.business_kind,
        "on": change.on,
        "off": change.off,
        "kept_data": change.kept_data,
        "kept_own": change.kept_own,
    }


@router.get("/preview")
async def preview_industry_modules(
    db: DbSession, _: SuperUser, industry: Industry = None, override: bool = False
):
    changes, total = await plan_changes(db, industry=industry or None, override=override)
    return success_response(data={"changes": [_row(c) for c in changes], "businesses": total})


@router.post("/apply")
async def apply_industry_modules(data: ApplyIn, db: DbSession, admin: SuperUser):
    changes, total = await plan_changes(db, industry=data.industry or None, override=data.override)
    if data.tenant_ids is not None:
        chosen = set(data.tenant_ids)
        changes = [c for c in changes if c.tenant.id in chosen]
    changed = await apply_changes(
        db, changes, actor_id=admin.id, actor_name=admin.full_name or admin.email
    )
    await db.commit()
    noun = "business" if changed == 1 else "businesses"
    return success_response(
        data={"changed": changed, "businesses": total},
        message=f"Modules updated for {changed} {noun}",
    )


class MoveIn(BaseModel):
    industry: str = Field(..., max_length=100)
    business_kind: str | None = Field(None, max_length=80)
    update_modules: bool = True


async def _business(db: DbSession, tenant_id: uuid.UUID) -> Tenant:
    tenant = await db.get(Tenant, tenant_id)
    if not tenant or tenant.archived_at:
        raise NotFoundError("Business not found")
    return tenant


@router.get("/businesses/{tenant_id}/move-preview")
async def preview_move(
    tenant_id: uuid.UUID,
    db: DbSession,
    _: SuperUser,
    industry: Annotated[str | None, Query(max_length=100)] = None,
    business_kind: Annotated[str | None, Query(max_length=80)] = None,
):
    """Where the business is now and, given an industry, which modules would change if it moved. Nothing is saved."""
    tenant = await _business(db, tenant_id)
    changes = []
    if industry:
        changes, _ = await plan_changes(
            db, tenant_id=tenant.id, as_industry=(industry, business_kind)
        )
    return success_response(
        data={
            "tenant": {
                "id": str(tenant.id),
                "name": tenant.name,
                "industry": tenant.industry,
                "business_kind": tenant.business_kind,
            },
            "change": _row(changes[0]) if changes else None,
        }
    )


@router.post("/businesses/{tenant_id}/move")
async def move(tenant_id: uuid.UUID, data: MoveIn, db: DbSession, admin: SuperUser):
    tenant = await _business(db, tenant_id)
    await move_business(
        db,
        tenant,
        data.industry,
        data.business_kind,
        update_modules=data.update_modules,
        actor_id=admin.id,
        actor_name=admin.full_name or admin.email,
    )
    await db.commit()
    return success_response(
        data={"industry": tenant.industry, "business_kind": tenant.business_kind},
        message=f"{tenant.name} moved to {tenant.industry}",
    )
