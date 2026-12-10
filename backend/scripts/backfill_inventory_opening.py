"""Inventory in the ledger for every business (round 4): scoped chart of accounts, branch attribution and opening balances.
See app/modules/accounting/service/inventory_opening.py. Idempotent: a second run posts nothing.

    uv run python -m scripts.backfill_inventory_opening --report             # before/after numbers only, nothing written
    uv run python -m scripts.backfill_inventory_opening                       # every business
    uv run python -m scripts.backfill_inventory_opening --tenant <uuid>
    uv run python -m scripts.backfill_inventory_opening --schema r4copy       # against a copy of the database in another schema
    uv run python -m scripts.backfill_inventory_opening --reverse TXN-0104,TXN-0133 --tenant <uuid> --reason "..."
"""
import argparse
import asyncio
import json
import uuid

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.main  # noqa: F401  (registers every ORM model)
from app.core.config import settings
from app.core.sod import is_manufacturer
from app.modules.accounting.models import Account, Transaction, TransactionLine
from app.modules.accounting.service.account import (
    MANUFACTURING_ACCOUNT_CODES,
    seed_default_accounts,
)
from app.modules.accounting.service.inventory_opening import backfill, reconciliation
from app.modules.tenants.models import Tenant


def _sessions(schema: str | None):
    if not schema:
        from app.core.database import AsyncSessionLocal
        return AsyncSessionLocal
    engine = create_async_engine(settings.DATABASE_URL, connect_args={"server_settings": {"search_path": schema}})
    return async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


async def _revenue(db, tenant_id) -> float:
    debit = func.coalesce(func.sum(TransactionLine.amount).filter(TransactionLine.type == "debit"), 0)
    credit = func.coalesce(func.sum(TransactionLine.amount).filter(TransactionLine.type == "credit"), 0)
    d, c = (await db.execute(select(debit, credit).join(Transaction, Transaction.id == TransactionLine.transaction_id)
                             .join(Account, Account.id == TransactionLine.account_id)
                             .where(Transaction.tenant_id == tenant_id, Transaction.status == "Posted", Account.code == "4000"))).one()
    return float(c - d)


async def _scope_accounts(db, tenant_id) -> list[str]:
    """Manufacturing accounts on a business that makes nothing are deactivated, only when nothing ever posted to them."""
    if await is_manufacturer(db, tenant_id):
        return []
    off = []
    for account in (await db.execute(select(Account).where(Account.tenant_id == tenant_id, Account.code.in_(sorted(MANUFACTURING_ACCOUNT_CODES)),
                                                          Account.is_active.is_(True)))).scalars().all():
        used = (await db.execute(select(func.count()).select_from(TransactionLine).where(TransactionLine.account_id == account.id))).scalar_one()
        if not used:
            account.is_active = False
            off.append(account.code)
    return off


async def _reverse(sessions, tenant_id: uuid.UUID, refs: list[str], reason: str) -> None:
    from app.modules.accounting.service.transaction import reverse_journal
    async with sessions() as db:
        for ref in refs:
            original = (await db.execute(select(Transaction).where(Transaction.tenant_id == tenant_id, Transaction.reference == ref))).scalar_one()
            prior = (await db.execute(select(Transaction.reference).where(Transaction.tenant_id == tenant_id,
                                                                          Transaction.client_reference == f"rev:{original.id}"))).scalar_one_or_none()
            if prior:
                print(f"{ref}: already reversed by {prior}")
                continue
            # Dated in the original's own period (when it is still open), so the correction lands where the mistake did.
            txn = await reverse_journal(db, tenant_id, None, original, reason, posting_date=original.transaction_date)
            print(f"{ref}: reversed by {txn.reference}")
        await db.commit()


async def main(args) -> None:
    sessions = _sessions(args.schema)
    if args.schema:
        async with sessions() as db:
            print("Database schema:", (await db.execute(text("show search_path"))).scalar_one())
    if args.reverse:
        await _reverse(sessions, uuid.UUID(args.tenant), [r.strip() for r in args.reverse.split(",") if r.strip()], args.reason)
        return
    async with sessions() as db:
        ids = [uuid.UUID(args.tenant)] if args.tenant else list((await db.execute(select(Tenant.id).order_by(Tenant.name))).scalars().all())
    report = []
    for tenant_id in ids:
        async with sessions() as db:
            name = (await db.execute(select(Tenant.name).where(Tenant.id == tenant_id))).scalar_one()
            before = await reconciliation(db, tenant_id)
            revenue = await _revenue(db, tenant_id)
            entry = {"tenant": name, "before": before["total"], "revenue": revenue}
            if not args.report:
                try:
                    await seed_default_accounts(db, tenant_id)  # commits
                    if await is_manufacturer(db, tenant_id):  # the manufacturing repair first (quality gate, returns to hold)
                        from app.modules.manufacturing.service.backfill import backfill_tenant
                        entry["manufacturing"] = await backfill_tenant(db, tenant_id)  # commits
                    entry["accounts_deactivated"] = await _scope_accounts(db, tenant_id)
                    entry["posted"] = (await backfill(db, tenant_id))["posted"]
                    await db.commit()
                except Exception as exc:  # noqa: BLE001  one business's bad data must not stop the others
                    await db.rollback()
                    entry["error"] = str(exc)[:300]
                after = await reconciliation(db, tenant_id)
                entry["after"] = after["total"]
                entry["after_rows"] = after["rows"]
                entry["revenue_after"] = await _revenue(db, tenant_id)
            report.append(entry)
    if args.json:
        with open(args.json, "w") as fh:  # noqa: ASYNC230  a one-off report at the end of the run
            json.dump(report, fh, default=str, indent=1)
    moved = [e for e in report if e.get("posted") or e.get("error") or e.get("accounts_deactivated") or abs(e["before"]["difference"]) >= 0.005]
    print(f"{'Business':38} {'Stock value':>18} {'GL before':>16} {'Diff before':>18} {'GL after':>18} {'Diff after':>11} {'Journals':>8}")
    for e in moved:
        after = e.get("after", {})
        print(f"{e['tenant'][:38]:38} {e['before']['stock_value']:>18,.2f} {e['before']['gl']:>16,.2f} {e['before']['difference']:>18,.2f} "
              f"{after.get('gl', 0):>18,.2f} {after.get('difference', 0):>11,.2f} {len(e.get('posted', [])):>8}" + (f"  ERROR {e['error']}" if e.get("error") else ""))
    print(f"{len(report)} businesses checked; {sum(len(e.get('posted', [])) for e in report)} journals posted; "
          f"{sum(1 for e in report if e.get('error'))} errors")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant")
    parser.add_argument("--schema", help="run against a copy of the database kept in this schema")
    parser.add_argument("--report", action="store_true", help="print the numbers only; write nothing")
    parser.add_argument("--json", help="also write the full per-business report here")
    parser.add_argument("--reverse", help="journal references to reverse (with --tenant and --reason)")
    parser.add_argument("--reason", default="Not a real stock gain")
    asyncio.run(main(parser.parse_args()))
