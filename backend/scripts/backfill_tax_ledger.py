"""Tax Management setup for every business (idempotent, safe on every deploy):
- the tax profile and VAT codes, with each business's current VAT rate carried over as an approved version (pricing unchanged);
- the old tax settings as codes pending review, and the old tax payments as read-only legacy payments;
- the tax ledger filled from every posted journal, then checked against the general ledger (differences are logged, not fixed).

Run: uv run python -m scripts.backfill_tax_ledger"""
import asyncio
from decimal import Decimal

from sqlalchemy import select

import app.main  # noqa: F401  (registers every ORM model)
from app.core.database import AsyncSessionLocal
from app.modules.tax import ledger, rules
from app.modules.tenants.models.tenant import Tenant


async def main() -> None:
    async with AsyncSessionLocal() as db:
        tenant_ids = list((await db.execute(select(Tenant.id))).scalars())
    done = problems = 0
    for tenant_id in tenant_ids:
        try:
            async with AsyncSessionLocal() as db:
                await rules.ensure_setup(db, tenant_id)
                moved = await rules.migrate_legacy(db, tenant_id)
                entries = await ledger.sync_all(db, tenant_id)
                diffs = [r for r in await ledger.verify(db, tenant_id) if Decimal(r["difference"]) != 0]
                await db.commit()
            done += 1
            if entries or moved["codes"] or moved["payments"] or diffs:
                print(f"Tax setup {tenant_id}: {entries} ledger lines, {moved['codes']} old settings, {moved['payments']} old payments"
                      + (f"; ledger differs from the general ledger on {', '.join(d['label'] for d in diffs)}" if diffs else ""))
        except Exception as exc:  # noqa: BLE001 - one business never stops the others
            problems += 1
            print(f"Tax setup {tenant_id}: FAILED ({exc})")
    print(f"Tax setup: {done} businesses ready, {problems} failed")


if __name__ == "__main__":
    asyncio.run(main())
