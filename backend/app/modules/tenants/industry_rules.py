"""Modules by industry, as Pesaa set them in Super Admin, and switching existing businesses to them.

The defaults live in industry_modules.py; Super Admin's edits are stored in platform_settings
("industry_modules"), so no code change or deploy is needed to change them. What Pesaa last switched for
each business is kept too ("industry_modules_applied"), so a later run can tell Pesaa's switches from the
ones a business administrator changed by hand, and leaves the latter alone.
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.modules.audit.service import record_audit
from app.modules.currency.models.currency import PlatformSetting
from app.modules.tenants.industry_catalogue import OTHER, load_catalogue
from app.modules.tenants.industry_modules import (
    INDUSTRY_MODULES,
    KIND_MODULES,
    MANAGED,
    POS_ADDONS,
    _with_needs,
)
from app.modules.tenants.models import ModuleFeature, Tenant, TenantFeatureRestriction

# A submodule or feature switched off for an industry is kept in the same lists as "part:<key>". Updating a business then
# restricts it there (a TenantFeatureRestriction marked with PART_REASON), and lifting it removes only such a row: a part
# Pesaa restricted for one business by hand is that business's own and stays.
PART = "part:"
PART_REASON = "Switched off for its industry (Modules by industry)"

RULES_KEY = "industry_modules"
APPLIED_KEY = "industry_modules_applied"
# Modules that could be set by industry before saved rules recorded which ones they knew. A module that became manageable
# later (Insurance, Discounts) keeps its default in rules saved before it, instead of silently counting as "off".
LEGACY_MANAGED = frozenset({"crm", "accounting", "tax", "hr", "manufacturing", "services", "appointments", "queue", "repairs"})
AUDIT_ACTION = "modules.industry_defaults"

# Tables that only fill when a business really uses the module (not posted automatically).
USAGE_TABLES: dict[str, tuple[str, ...]] = {
    "crm": ("crm_campaigns", "crm_activities", "crm_email_logs"),
    "accounting": (
        "accounting_expenses",
        "accounting_manual_debts",
        "accounting_budgets",
        "accounting_fixed_assets",
    ),
    "tax": ("tax_periods", "accounting_tax_payments"),
    "hr": ("hr_employees", "hr_payroll_entries", "hr_attendance"),
    "manufacturing": (
        "manufacturing_boms",
        "manufacturing_production_orders",
        "manufacturing_outputs",
    ),
    "services": ("services", "appointments", "queue_entries"),
    "appointments": ("appointments",),
    "queue": ("queue_entries",),
    "repairs": ("repair_jobs",),
    "insurance": ("insurance_claims", "insurance_cards"),
    "pos.sale_options": ("manufacturing_sale_options",),
}
# Add-ons used when certain rows exist: table and condition.
USAGE_WHERE: dict[str, tuple[str, str]] = {"pos.wholesale": ("sales_orders", "sales_channel = 'wholesale'")}



@dataclass
class Rules:
    industries: dict[str, frozenset[str]]
    kinds: dict[str, frozenset[str]]  # only kinds that differ from their industry

    def modules_for(self, industry: str | None, business_kind: str | None) -> frozenset[str]:
        if business_kind in self.kinds:
            return self.kinds[business_kind]
        return self.industries.get(industry or "", self.industries["Other"])


@dataclass
class Change:
    tenant: Tenant
    before: dict
    after: dict
    on: list[str] = field(default_factory=list)
    off: list[str] = field(default_factory=list)
    kept_data: list[str] = field(
        default_factory=list
    )  # would go off, but the business has data in it
    kept_own: list[str] = field(default_factory=list)  # the business switched it itself


def current_switches(tenant: Tenant) -> dict:
    """The business's module switches (module_activation) together with its POS add-ons, read from their own columns."""
    out = dict(tenant.module_activation or {})
    out.update({key: bool(getattr(tenant, column)) for key, (column, _name) in POS_ADDONS.items()})
    return out


def default_rules() -> Rules:
    return Rules(
        industries={k: _with_needs(set(v)) for k, v in INDUSTRY_MODULES.items()},
        kinds={k: _with_needs(set(v)) for k, v in KIND_MODULES.items()},
    )


async def _setting(db: AsyncSession, key: str) -> PlatformSetting | None:
    return await db.get(PlatformSetting, key)


async def load_rules(db: AsyncSession) -> Rules:
    rules = default_rules()
    catalogue = await load_catalogue(db)
    for i in catalogue.industries:  # an industry added in Super Admin starts like "Other"
        rules.industries.setdefault(i["value"], rules.industries[OTHER])
    kind_values = catalogue.kind_values()
    row = await _setting(db, RULES_KEY)
    saved = row.value if row and isinstance(row.value, dict) else {}
    newer = MANAGED - set(saved.get("managed") or LEGACY_MANAGED)  # unknown when these rules were saved
    parts = await part_keys(db)

    def keep(keys, default: frozenset[str]) -> frozenset[str]:
        return _with_needs((set(keys) & MANAGED) | (default & newer)) | (set(keys) & parts)

    for industry, keys in (saved.get("industries") or {}).items():
        if industry in rules.industries:
            rules.industries[industry] = keep(keys, rules.industries[industry])
    if "kinds" in saved:
        rules.kinds = {
            k: keep(v, rules.kinds.get(k, rules.industries[OTHER]))
            for k, v in (saved.get("kinds") or {}).items()
            if k in kind_values
        }
    return rules


async def part_keys(db: AsyncSession) -> frozenset[str]:
    """Every submodule and feature that can be switched off by industry, as rule keys."""
    return frozenset(PART + k for k in (await db.execute(select(ModuleFeature.key))).scalars().all())


def _check_keys(keys: list[str], where: str, parts: frozenset[str]) -> set[str]:
    unknown = sorted(set(keys) - MANAGED - parts)
    if unknown:
        raise ValidationError(f"{where}: {', '.join(unknown)} cannot be set by industry.")
    return set(keys)


async def save_rules(
    db: AsyncSession,
    industries: dict[str, list[str]],
    kinds: dict[str, list[str]],
    *,
    actor_id: uuid.UUID | None,
    actor_name: str,
) -> Rules:
    catalogue = await load_catalogue(db)
    unknown = sorted(set(industries) - {i["value"] for i in catalogue.industries})
    if unknown:
        raise ValidationError(f"Unknown industry: {', '.join(unknown)}")
    unknown = sorted(set(kinds) - catalogue.kind_values())
    if unknown:
        raise ValidationError(f"Unknown kind of business: {', '.join(unknown)}")
    before = await load_rules(db)
    parts = await part_keys(db)
    value = {
        "industries": {k: sorted(_with_needs(_check_keys(v, k, parts))) for k, v in industries.items()},
        "kinds": {k: sorted(_with_needs(_check_keys(v, k, parts))) for k, v in kinds.items()},
        "managed": sorted(MANAGED),
    }
    row = await _setting(db, RULES_KEY)
    if row:
        row.value, row.updated_by = value, actor_id
    else:
        db.add(PlatformSetting(key=RULES_KEY, value=value, updated_by=actor_id))
    await db.flush()
    after = await load_rules(db)
    diff = {
        name: {"from": sorted(before.industries[name]), "to": sorted(after.industries[name])}
        for name in after.industries
        if before.industries[name] != after.industries[name]
    }
    for kind in sorted(set(before.kinds) | set(after.kinds)):
        if before.kinds.get(kind) != after.kinds.get(kind):
            old, new = before.kinds.get(kind), after.kinds.get(kind)
            diff[kind] = {
                "from": sorted(old) if old is not None else "same as industry",
                "to": sorted(new) if new is not None else "same as industry",
            }
    await record_audit(
        db,
        tenant_id=None,
        actor_user_id=actor_id,
        actor_name=actor_name,
        action="modules.industry_rules",
        entity_type="platform_setting",
        entity_id=RULES_KEY,
        summary="Modules by industry updated",
        changes=diff,
    )
    return after


async def _used(db: AsyncSession, tenant_ids: list[uuid.UUID]) -> dict[uuid.UUID, set[str]]:
    used: dict[uuid.UUID, set[str]] = {}
    if not tenant_ids:
        return used
    checks = [(m, t, "true") for m, tables in USAGE_TABLES.items() for t in tables]
    checks += [(m, t, where) for m, (t, where) in USAGE_WHERE.items()]
    for module, table, where in checks:
        if not (await db.execute(text("select to_regclass(:t)"), {"t": table})).scalar():
            continue
        rows = await db.execute(
            text(f"select distinct tenant_id from {table} where tenant_id = any(:ids) and {where}"),
            {"ids": tenant_ids},
        )
        for (tid,) in rows:
            used.setdefault(tid, set()).add(module)
    return used


async def _restrictions(db: AsyncSession, tenant_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, str | None]]:
    """Each business's switched-off submodules and features, with the reason each was switched off."""
    out: dict[uuid.UUID, dict[str, str | None]] = {}
    if tenant_ids:
        rows = await db.execute(select(TenantFeatureRestriction.tenant_id, TenantFeatureRestriction.feature_key,
                                       TenantFeatureRestriction.reason).where(TenantFeatureRestriction.tenant_id.in_(tenant_ids)))
        for tid, key, reason in rows:
            out.setdefault(tid, {})[key] = reason
    return out


async def _applied(db: AsyncSession) -> dict[str, dict[str, bool]]:
    row = await _setting(db, APPLIED_KEY)
    return dict(row.value) if row and isinstance(row.value, dict) else {}


async def plan_changes(
    db: AsyncSession,
    *,
    industry: str | None = None,
    slug: str | None = None,
    override: bool = False,
    tenant_id: uuid.UUID | None = None,
    as_industry: tuple[str | None, str | None] | None = None,
) -> tuple[list[Change], int]:
    """What would change, business by business. Returns (changes, businesses looked at).

    ``as_industry`` (industry, kind) works out one business as if it were already in that industry.
    """
    rules = await load_rules(db)
    defaults = default_rules()
    query = select(Tenant).where(Tenant.archived_at.is_(None)).order_by(Tenant.name)
    if slug:
        query = query.where(Tenant.slug == slug)
    if tenant_id:
        query = query.where(Tenant.id == tenant_id)
    if industry == "Other":
        query = query.where(
            (Tenant.industry.is_(None))
            | (Tenant.industry.notin_([i["value"] for i in (await load_catalogue(db)).industries if i["value"] != OTHER]))
        )
    elif industry:
        query = query.where(Tenant.industry == industry)
    tenants = (await db.execute(query)).scalars().all()
    used = await _used(db, [t.id for t in tenants])
    applied = await _applied(db)
    restricted = await _restrictions(db, [t.id for t in tenants])
    changes = []
    for tenant in tenants:
        before = current_switches(tenant)
        own_parts = restricted.get(tenant.id, {})
        before.update({PART + k: True for k in own_parts})
        now_industry, now_kind = as_industry or (tenant.industry, tenant.business_kind)
        wanted = rules.modules_for(now_industry, now_kind)
        # A switch Pesaa never set by industry (the business is new to this, or the switch became manageable later) counts
        # as Pesaa's when it matches the original defaults; otherwise it is the business's own and is kept.
        first = defaults.modules_for(tenant.industry, tenant.business_kind)
        # POS add-ons started off for every business before industries set them, so off is Pesaa's and on was a hand switch.
        ours = {k: v for k, v in before.items() if k in MANAGED and v == (k in first and k not in POS_ADDONS)}
        ours.update({PART + k: True for k, reason in own_parts.items() if reason == PART_REASON})
        ours.update(applied.get(str(tenant.id)) or {})
        has_data = used.get(tenant.id, set())
        change = Change(tenant=tenant, before=before, after=dict(before))
        parts = {k for k in (*wanted, *before) if k.startswith(PART)}
        for key in sorted(MANAGED | parts):
            target = key in wanted
            if key in before and not override and ours.get(key) != before[key]:
                if before[key] != target:
                    change.kept_own.append(key)
                continue
            if not target and key in has_data:
                change.kept_data.append(key)
                target = True
            # An unset module is on until switched; an unset part is not switched off.
            if before.get(key, False if key.startswith(PART) else None) != target:
                change.after[key] = target
                # A part's key is on when the part is switched off: list it the way people read it.
                switched_on = not target if key.startswith(PART) else target
                (change.on if switched_on else change.off).append(key)
        if change.after != before:
            changes.append(change)
    return changes, len(tenants)


async def apply_changes(
    db: AsyncSession, changes: list[Change], *, actor_id: uuid.UUID | None, actor_name: str
) -> int:
    """Write the switches, remember them as Pesaa's and audit each business. Does not commit."""
    applied = await _applied(db)
    for change in changes:
        change.tenant.module_activation = {
            k: v for k, v in change.after.items() if k not in POS_ADDONS and not k.startswith(PART)
        }
        for key, (column, _name) in POS_ADDONS.items():
            setattr(change.tenant, column, bool(change.after.get(key)))
        for key, off in change.after.items():
            if not key.startswith(PART) or bool(change.before.get(key)) == off:
                continue
            feature = key[len(PART):]
            if off:
                db.add(TenantFeatureRestriction(tenant_id=change.tenant.id, feature_key=feature, reason=PART_REASON,
                                                created_by=actor_id))
            else:
                await db.execute(delete(TenantFeatureRestriction).where(
                    TenantFeatureRestriction.tenant_id == change.tenant.id, TenantFeatureRestriction.feature_key == feature))
        # What Pesaa set; a switch kept as the business (or Pesaa by hand) had it stays theirs.
        applied[str(change.tenant.id)] = {
            k: v for k, v in change.after.items() if (k in MANAGED or k.startswith(PART)) and k not in change.kept_own
        }
        await record_audit(
            db,
            tenant_id=change.tenant.id,
            actor_user_id=actor_id,
            actor_name=actor_name,
            action=AUDIT_ACTION,
            entity_type="tenant",
            entity_id=str(change.tenant.id),
            summary="Modules set to suit the business's industry",
            changes={"before": change.before, "after": change.after},
        )
    row = await _setting(db, APPLIED_KEY)
    if row:
        row.value = applied
    else:
        db.add(PlatformSetting(key=APPLIED_KEY, value=applied, updated_by=actor_id))
    await db.flush()
    return len(changes)


async def move_business(
    db: AsyncSession,
    tenant: Tenant,
    industry: str,
    business_kind: str | None,
    *,
    update_modules: bool,
    actor_id: uuid.UUID | None,
    actor_name: str,
) -> Change | None:
    """Move a business to another industry (and kind), optionally switching its modules to suit. Does not commit."""
    catalogue = await load_catalogue(db)
    if not catalogue.industry(industry):
        raise ValidationError(
            "Choose an industry from the list.",
            field_errors={"industry": ["Choose an industry from the list."]},
        )
    kinds = [k["value"] for k in catalogue.kinds_for(industry)]
    business_kind = kinds[0] if len(kinds) == 1 else business_kind
    if business_kind not in kinds:
        message = "Choose what kind of business it is from the list for its industry."
        raise ValidationError(message, field_errors={"business_kind": [message]})
    before = {"industry": tenant.industry, "business_kind": tenant.business_kind}
    change = None
    if update_modules:
        changes, _ = await plan_changes(
            db, tenant_id=tenant.id, as_industry=(industry, business_kind)
        )
        change = changes[0] if changes else None
    tenant.industry, tenant.business_kind = industry, business_kind
    await record_audit(
        db,
        tenant_id=tenant.id,
        actor_user_id=actor_id,
        actor_name=actor_name,
        action="tenant.industry_change",
        entity_type="tenant",
        entity_id=str(tenant.id),
        summary=f"Moved from {before['industry'] or 'no industry'} to {industry}",
        changes={"before": before, "after": {"industry": industry, "business_kind": business_kind}},
    )
    if change:
        await apply_changes(db, [change], actor_id=actor_id, actor_name=actor_name)
    await db.flush()
    return change
