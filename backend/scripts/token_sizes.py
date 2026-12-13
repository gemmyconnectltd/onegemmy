"""Read-only check: how big each person's sign-in token is, with and without the permission list it used to carry.

Proxies such as nginx refuse request headers over 8 KB by default and answer 400 before the API sees the request (no CORS
header, so the browser shows a CORS error). People with many permissions got such tokens; the permission list has since been
taken out of the token. Nothing is written.

Run on the server (inside the API container):
     docker exec -i onegemmy-production-api-1 uv run python -m scripts.token_sizes --tenant <uuid>   # one business
     docker exec -i onegemmy-production-api-1 uv run python -m scripts.token_sizes                   # every business, people over the limit
See docs/OPERATIONS_AUTH_TOKENS.md.
"""
import argparse
import asyncio
import uuid

from sqlalchemy import select
from sqlalchemy.orm import selectinload

import app.main  # noqa: F401  (registers every ORM model)
from app.core.database import AsyncSessionLocal
from app.core.security import create_access_token
from app.modules.auth.service import _build_token_claims
from app.modules.tenants.models.user import User

LIMIT = 8 * 1024  # nginx default (large_client_header_buffers 4 8k)


async def main(tenant: uuid.UUID | None) -> None:
    async with AsyncSessionLocal() as db:
        q = select(User).where(User.is_active.is_(True)).options(selectinload("*"))
        if tenant is not None:
            q = q.where(User.tenant_id == tenant)
        users = (await db.execute(q)).unique().scalars().all()
        over = 0
        for u in users:
            claims = _build_token_claims(u)
            now = len("Authorization: Bearer " + create_access_token(str(u.id), claims))
            # What the old token (with permissions and branch ids) measured, for comparison.
            before = len("Authorization: Bearer " + create_access_token(str(u.id), {**claims, "permissions": u.permissions_names,
                                                                                    "branch_ids": getattr(u, "branch_ids", None)}))
            over += before > LIMIT
            if tenant is not None or before > LIMIT:
                flag = "OVER the 8 KB limit before the fix" if before > LIMIT else "ok"
                print(f"{u.tenant_id}  {u.email:<40} {u.role or '':<12} {len(u.permissions_names):>4} permissions  "
                      f"header was {before:>6} bytes, now {now:>5} bytes  {flag}")
    print(f"{len(users)} active people checked, {over} had a token over the 8 KB header limit before the fix.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tenant", type=uuid.UUID, help="one business id")
    asyncio.run(main(parser.parse_args().tenant))
