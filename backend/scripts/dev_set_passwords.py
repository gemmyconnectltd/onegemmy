"""LOCAL DEVELOPMENT ONLY: give every account in the local database one known password, so the login page's Quick login can
sign in as anyone.

    python -m scripts.dev_set_passwords            # back up the current passwords, then set every account to the dev password
    python -m scripts.dev_set_passwords --restore  # put back the passwords from the latest backup

Refuses unless ENVIRONMENT is "local" and DATABASE_URL points at this computer. Passwords are stored scrambled, so the backup
holds the scrambled values (in backend/.dev-password-backups/, never committed). Accounts created later keep their own
password until this is run again. Production is never touched.
"""
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKUPS = Path(__file__).resolve().parent.parent / ".dev-password-backups"


async def main(restore: bool) -> None:
    from app.core.config import settings
    from app.core.dev_accounts import DEV_PASSWORD
    if settings.ENVIRONMENT != "local" or not any(h in str(settings.DATABASE_URL) for h in ("@localhost", "@127.0.0.1", "@[::1]")):
        raise SystemExit("Refusing: this only runs with ENVIRONMENT=local against a database on this computer.")
    from sqlalchemy import select, update

    import app.main  # noqa: F401 - registers every model
    from app.core.database import AsyncSessionLocal
    from app.core.security import hash_password
    from app.modules.tenants.models import User
    async with AsyncSessionLocal() as db:
        if restore:
            files = sorted(BACKUPS.glob("*.json"))
            if not files:
                raise SystemExit("No backup found.")
            saved = json.loads(files[-1].read_text())
            for user_id, hashed in saved.items():
                await db.execute(update(User).where(User.id == user_id).values(hashed_password=hashed))
            await db.commit()
            print(f"Restored {len(saved)} passwords from {files[-1]}")
            return
        rows = (await db.execute(select(User.id, User.hashed_password))).all()
        BACKUPS.mkdir(exist_ok=True)
        target = BACKUPS / f"{datetime.now(UTC):%Y%m%d-%H%M%S}.json"
        target.write_text(json.dumps({str(i): h for i, h in rows}))
        await db.execute(update(User).values(hashed_password=hash_password(DEV_PASSWORD)))
        await db.commit()
        print(f"Backed up {len(rows)} passwords to {target}")
        print(f"Every local account now signs in with: {DEV_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(main("--restore" in sys.argv))
