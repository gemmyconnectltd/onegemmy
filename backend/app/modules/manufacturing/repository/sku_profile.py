import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.repository import BaseRepository
from app.modules.manufacturing.models.sku_profile import ManufacturingSkuProfile


class SkuProfileRepository(BaseRepository[ManufacturingSkuProfile]):
    model = ManufacturingSkuProfile

    async def get_by_id_for_tenant(
        self, tenant_id: uuid.UUID, id: uuid.UUID
    ) -> ManufacturingSkuProfile | None:
        result = await self.db.execute(
            select(ManufacturingSkuProfile)
            .options(selectinload(ManufacturingSkuProfile.product))
            .where(
                ManufacturingSkuProfile.id == id,
                ManufacturingSkuProfile.tenant_id == tenant_id,
            )
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def get_by_product_for_tenant(
        self, tenant_id: uuid.UUID, product_id: uuid.UUID
    ) -> ManufacturingSkuProfile | None:
        result = await self.db.execute(
            select(ManufacturingSkuProfile)
            .where(
                ManufacturingSkuProfile.tenant_id == tenant_id,
                ManufacturingSkuProfile.product_id == product_id,
            )
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def list_for_tenant(
        self, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
        is_active: bool | None = None,
    ) -> list[ManufacturingSkuProfile]:
        stmt = select(ManufacturingSkuProfile).options(
            selectinload(ManufacturingSkuProfile.product)
        ).where(ManufacturingSkuProfile.tenant_id == tenant_id)
        if is_active is not None:
            stmt = stmt.where(ManufacturingSkuProfile.is_active.is_(is_active))
        result = await self.db.execute(
            stmt.order_by(ManufacturingSkuProfile.created_at.desc()).offset(offset).limit(limit)
        )
        return list(result.scalars().all())

    async def count_for_tenant(self, tenant_id: uuid.UUID, is_active: bool | None = None) -> int:
        stmt = select(func.count()).select_from(ManufacturingSkuProfile).where(
            ManufacturingSkuProfile.tenant_id == tenant_id
        )
        if is_active is not None:
            stmt = stmt.where(ManufacturingSkuProfile.is_active.is_(is_active))
        return (await self.db.execute(stmt)).scalar_one()
