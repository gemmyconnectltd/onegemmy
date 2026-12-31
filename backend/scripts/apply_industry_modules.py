"""Switch each existing business's specialist modules on or off to suit its industry.

The same thing Super Admin › Module management › Modules by industry does, for the command line.
Uses the rules saved there (or the defaults in app/modules/tenants/industry_modules.py). Rules:
  * Core modules (sales, POS, inventory, purchases, discounts, reports) are never touched.
  * A module the business has data in is never switched off.
  * A module the business switched on or off itself is kept, unless --override.
  * Pesaa restrictions and the plan still apply: switching on never grants a module.
  * Every change is written to the audit log, and the previous switches are saved to a
    backup file that --restore puts back.
Nothing is written unless --apply is passed.

Usage:
    cd backend
    .venv/bin/python -m scripts.apply_industry_modules                       # preview
    .venv/bin/python -m scripts.apply_industry_modules --apply               # write
    .venv/bin/python -m scripts.apply_industry_modules --tenant my-shop      # one business
    .venv/bin/python -m scripts.apply_industry_modules --industry Pharmacy   # one industry
    .venv/bin/python -m scripts.apply_industry_modules --restore FILE --apply
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from app.core.database import AsyncSessionLocal
from app.core.logging import setup_logging
from app.modules.audit.service import record_audit
from app.modules.tenants.industry_rules import AUDIT_ACTION, apply_changes, plan_changes
from app.modules.tenants.models import Tenant


async def run(apply: bool, slug: str | None, override: bool, industry: str | None) -> None:
    async with AsyncSessionLocal() as db:
        changes, total = await plan_changes(db, industry=industry, slug=slug, override=override)
        for c in changes:
            t = c.tenant
            print(f"{t.name} [{t.slug}] {t.industry or 'no industry'} / {t.business_kind or '-'}")
            print(f"    on:  {', '.join(c.on) or '-'}")
            print(f"    off: {', '.join(c.off) or '-'}")
            if c.kept_data:
                print(f"    kept on, has data: {', '.join(c.kept_data)}")
            if c.kept_own:
                print(f"    kept, set by the business: {', '.join(c.kept_own)}")
        if apply and changes:
            backup = {
                str(c.tenant.id): {"slug": c.tenant.slug, "module_activation": c.before}
                for c in changes
            }
            path = Path(f"industry_modules_backup_{datetime.now(UTC):%Y%m%d%H%M%S}.json")
            path.write_text(json.dumps(backup, indent=2))
            await apply_changes(db, changes, actor_id=None, actor_name="Pesaa")
            await db.commit()
            print(f"\nChanged {len(changes)} of {total} businesses. Backup: {path.resolve()}")
        else:
            await db.rollback()
            print(f"\n{len(changes)} of {total} businesses would change.")
            if changes:
                print("Preview only. Re-run with --apply to write.")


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
                await record_audit(
                    db,
                    tenant_id=tenant.id,
                    actor_user_id=None,
                    actor_name="Pesaa",
                    action=AUDIT_ACTION,
                    entity_type="tenant",
                    entity_id=str(tenant.id),
                    summary="Module switches restored from a backup",
                    changes={"before": before, "after": row["module_activation"]},
                )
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
        "--industry",
        help='Only businesses in this industry, e.g. "Pharmacy" or "Retail & Wholesale"',
    )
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
        asyncio.run(run(args.apply, args.tenant, args.override, args.industry))
