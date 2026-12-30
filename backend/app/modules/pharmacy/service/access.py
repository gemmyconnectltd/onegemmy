"""Who may use insurance: the business has Pharmacy switched on, and so does the person."""
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError
from app.modules.tenants.service.feature import feature_enabled


async def require_insurance(db: AsyncSession, tenant_id: uuid.UUID, actor=None) -> None:
    if not await feature_enabled(db, tenant_id, "pharmacy"):
        raise ForbiddenError("Insurance needs the Pharmacy module. An administrator can turn it on in Business Settings → Features & Modules.")
    if actor is not None and not actor.is_superuser and "pharmacy" in (getattr(actor, "disabled_modules", None) or []):
        raise ForbiddenError("Pharmacy has been switched off for your account. Ask an administrator of your business.")
