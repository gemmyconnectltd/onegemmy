"""Bring the website's built-in content into the CMS (pages, menus, global content), published as it is today.

Idempotent: pages already in the CMS, and menus or global content already published, are left alone. Deploys run it after migrations.
    uv run python -m scripts.import_website_content
"""
import asyncio

import app.main  # noqa: F401  (registers every ORM model)
from app.core.database import AsyncSessionLocal
from app.modules.website.seed import import_builtin_content


async def main() -> None:
    async with AsyncSessionLocal() as db:
        result = await import_builtin_content(db)
    print(f"Website content: {len(result['pages'])} pages added, published {', '.join(result['published']) or 'nothing new'}")


if __name__ == "__main__":
    asyncio.run(main())
