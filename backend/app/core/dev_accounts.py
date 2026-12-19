"""Local development only: every active business in the local database and its active users, for the login page's Quick login.

Answers only when all of these hold, otherwise 404 (as if it didn't exist):
- ENVIRONMENT is "local";
- DATABASE_URL points at this computer (localhost, 127.0.0.1 or ::1);
- the request comes from this computer directly (loopback, no proxy forwarding headers).

It lists names, emails and roles. Passwords are stored scrambled and never read; it also says the local dev password that
scripts/dev_set_passwords.py gives every local account, so Quick login can fill it in.
"""
from fastapi import APIRouter, Request
from sqlalchemy import select

from app.core.config import settings
from app.core.deps import DbSession
from app.core.exceptions import NotFoundError
from app.core.response import success_response

router = APIRouter(tags=["Local development"])

# The password scripts/dev_set_passwords.py gives every account in the local database (never used anywhere else).
DEV_PASSWORD = "dev12345"

LOCAL_HOSTS = ("@localhost", "@127.0.0.1", "@[::1]")
LOOPBACK = {"127.0.0.1", "::1", "localhost"}
FORWARDED = ("x-forwarded-for", "x-real-ip", "forwarded")


def _allowed(request: Request) -> bool:
    if settings.ENVIRONMENT != "local":
        return False
    if not any(host in str(settings.DATABASE_URL) for host in LOCAL_HOSTS):
        return False
    if any(request.headers.get(h) for h in FORWARDED):
        return False
    return (request.client.host if request.client else "") in LOOPBACK


@router.get("/dev/login-accounts", include_in_schema=False)
async def login_accounts(request: Request, db: DbSession):
    if not _allowed(request):
        raise NotFoundError("Not found")
    from app.modules.tenants.models import Role, Tenant, User
    tenants = (await db.execute(select(Tenant.id, Tenant.name, Tenant.slug).where(Tenant.is_active.is_(True)).order_by(Tenant.name))).all()
    users = (await db.execute(select(User.email, User.full_name, User.role, User.is_superuser, User.tenant_id, Role.name)
                              .outerjoin(Role, Role.id == User.role_id).where(User.is_active.is_(True))
                              .order_by(User.is_superuser.desc(), User.full_name))).all()
    groups: dict = {}
    for email, name, role, superuser, tenant_id, role_name in users:
        groups.setdefault(tenant_id, []).append({"email": email, "name": name, "role": role_name or (role or "member").title(),
                                                 "platform_admin": bool(superuser and tenant_id is None)})
    out = [{"tenant": "Pesaa platform", "slug": None, "users": groups[None]}] if groups.get(None) else []
    out += [{"tenant": name, "slug": slug, "users": groups[tid]} for tid, name, slug in tenants if groups.get(tid)]
    return success_response(data={"groups": out, "dev_password": DEV_PASSWORD}, message="Local accounts")
