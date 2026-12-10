"""Repair existing data for the quality gate and the inventory ledger (see app/modules/manufacturing/service/backfill.py).

Idempotent: deploys run it after `alembic upgrade head`; a second run changes nothing.

    uv run python -m scripts.backfill_manufacturing_round2            # every business
    uv run python -m scripts.backfill_manufacturing_round2 --tenant <uuid>
"""
import argparse
import asyncio
import uuid

from sqlalchemy import select

import app.main  # noqa: F401  (registers every ORM model)

from app.core.database import AsyncSessionLocal
from app.modules.manufacturing.service.backfill import backfill_tenant
from app.modules.tenants.models import Tenant


async def main(tenant: str | None) -> None:
    async with AsyncSessionLocal() as db:
        ids = [uuid.UUID(tenant)] if tenant else list((await db.execute(select(Tenant.id))).scalars().all())
    for tenant_id in ids:
        async with AsyncSessionLocal() as db:
            try:
                summary = await backfill_tenant(db, tenant_id)
            except Exception as exc:  # one business's bad data must not stop the others
                await db.rollback()
                print(f"{tenant_id}: FAILED {exc}")
                continue
        if len(summary) > 1:
            print(f"{tenant_id}: {summary}")
    print(f"Checked {len(ids)} businesses")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant")
    asyncio.run(main(parser.parse_args().tenant))
