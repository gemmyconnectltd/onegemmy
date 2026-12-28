"""Switch each existing business's specialist modules on or off to suit its industry.

Uses app/modules/tenants/industry_modules.py. Rules:
  * Core modules (sales, POS, inventory, purchases, discounts, reports) are never touched.
  * A module the business has data in is never switched off.
  * A module the business already switched on or off itself is kept, unless --override.
  * Pesaa restrictions and the plan still apply: switching on never grants a module.
  * Every change is written to the audit log, and the previous switches are saved to a
    backup file that --restore puts back.
Nothing is written unless --apply is passed.

Usage:
    cd backend
    .venv/bin/python -m scripts.apply_industry_modules                       # preview
    .venv/bin/python -m scripts.apply_industry_modules --apply               # write
    .venv/bin/python -m scripts.apply_industry_modules --tenant my-shop      # one business
    .venv/bin/python -m scripts.apply_industry_modules --restore FILE --apply
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, text

from app.core.database import AsyncSessionLocal
from app.core.logging import setup_logging
from app.modules.audit.service import record_audit
from app.modules.tenants.industry_modules import SPECIALIST_MODULES, modules_for
from app.modules.tenants.models import Tenant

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
}
ACTION = "modules.industry_defaults"


async def _used(db, tenant_id) -> set[str]:
    used = set()
    for module, tables in USAGE_TABLES.items():
        for table in tables:
            exists = (await db.execute(text("select to_regclass(:t)"), {"t": table})).scalar()
            if not exists:
                continue
            hit = (
                await db.execute(
                    text(f"select 1 from {table} where tenant_id = :id limit 1"), {"id": tenant_id}
                )
            ).first()
            if hit:
                used.add(module)
                break
    return used


async def _audit(db, tenant, before: dict, after: dict) -> None:
    diff = {
        k: {"from": before.get(k), "to": after.get(k)}
        for k in sorted(set(before) | set(after))
        if before.get(k) != after.get(k)
    }
    await record_audit(
        db,
        tenant_id=tenant.id,
        actor_user_id=None,
        actor_name="Pesaa",
        action=ACTION,
        entity_type="tenant",
        entity_id=str(tenant.id),
        summary="Modules set to suit the business's industry",
        changes=diff,
    )


async def run(apply: bool, slug: str | None, override: bool) -> None:
    async with AsyncSessionLocal() as db:
        query = select(Tenant).where(Tenant.archived_at.is_(None)).order_by(Tenant.name)
        if slug:
            query = query.where(Tenant.slug == slug)
        tenants = (await db.execute(query)).scalars().all()
        backup, changed = {}, 0
        for tenant in tenants:
            before = dict(tenant.module_activation or {})
            wanted = modules_for(tenant.industry, tenant.business_kind)
            used = await _used(db, tenant.id)
            after, on, off, kept = dict(before), [], [], []
            for key in sorted(SPECIALIST_MODULES):
                target = key in wanted or key in used
                if key in before and not override:
                    continue
                if not target and key in used:
                    kept.append(key)
                    target = True
                if before.get(key) != target:
                    after[key] = target
                    (on if target else off).append(key)
            if after == before:
                continue
            changed += 1
            kind = tenant.business_kind or "-"
            print(f"{tenant.name} [{tenant.slug}] {tenant.industry or 'no industry'} / {kind}")
            print(f"    on:  {', '.join(on) or '-'}")
            print(
                f"    off: {', '.join(off) or '-'}"
                + (f"   (kept on, has data: {', '.join(kept)})" if kept else "")
            )
            backup[str(tenant.id)] = {"slug": tenant.slug, "module_activation": before}
            if apply:
                tenant.module_activation = after
                await _audit(db, tenant, before, after)

        if apply and changed:
            path = Path(f"industry_modules_backup_{datetime.now(UTC):%Y%m%d%H%M%S}.json")
            path.write_text(json.dumps(backup, indent=2))
            await db.commit()
            print(f"\nChanged {changed} of {len(tenants)} businesses. Backup: {path.resolve()}")
        else:
            await db.rollback()
            print(
                f"\n{changed} of {len(tenants)} businesses would change."
                + ("\nPreview only. Re-run with --apply to write." if changed else "")
            )


async def restore(path: str, apply: bool) -> None:
    saved = json.loads(Path(path).read_text())
    async with AsyncSessionLocal() as db:
        for tenant_id, row in saved.items():
            tenant = await db.get(Tenant, tenant_id)
            if not tenant:
                continue
            print(f"{row['slug']}: restore {row['module_activation'] or '{}'}")
            if apply:
                before = dict(tenant.module_activation or {})
                tenant.module_activation = row["module_activation"]
                await _audit(db, tenant, before, row["module_activation"])
        await (db.commit() if apply else db.rollback())
        print("Restored." if apply else "Preview only. Re-run with --apply to restore.")


if __name__ == "__main__":
    setup_logging()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--apply", action="store_true", help="Write the changes (default is a preview)"
    )
    parser.add_argument("--tenant", help="Only this business (slug)")
    parser.add_argument(
        "--override", action="store_true", help="Also replace switches the business set itself"
    )
    parser.add_argument(
        "--restore", metavar="FILE", help="Put back the switches saved in a backup file"
    )
    args = parser.parse_args()
    if args.restore:
        asyncio.run(restore(args.restore, args.apply))
    else:
        asyncio.run(run(args.apply, args.tenant, args.override))
