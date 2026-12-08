import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.repository import BaseRepository
from app.modules.manufacturing.models.bom import BillOfMaterial


class BomRepository(BaseRepository[BillOfMaterial]):
    model = BillOfMaterial

    async def get_by_id_for_tenant(self, tenant_id: uuid.UUID, id: uuid.UUID) -> BillOfMaterial | None:
        # populate_existing: see ProductionOrderRepository.get_by_id_for_tenant —
        # same expire_on_commit=False staleness risk for a just-created object.
        result = await self.db.execute(
            select(BillOfMaterial)
            .options(selectinload(BillOfMaterial.items))
            .where(BillOfMaterial.id == id, BillOfMaterial.tenant_id == tenant_id)
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def list_for_tenant(
        self, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
        product_id: uuid.UUID | None = None, status: str | None = None,
    ) -> list[BillOfMaterial]:
        stmt = select(BillOfMaterial).options(selectinload(BillOfMaterial.items)).where(
            BillOfMaterial.tenant_id == tenant_id
        )
        if product_id:
            stmt = stmt.where(BillOfMaterial.product_id == product_id)
        if status:
            stmt = stmt.where(BillOfMaterial.status == status)
        result = await self.db.execute(
            stmt.order_by(BillOfMaterial.created_at.desc()).offset(offset).limit(limit)
        )
        return list(result.scalars().all())

    async def count_for_tenant(
        self, tenant_id: uuid.UUID, product_id: uuid.UUID | None = None, status: str | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(BillOfMaterial).where(
            BillOfMaterial.tenant_id == tenant_id
        )
        if product_id:
            stmt = stmt.where(BillOfMaterial.product_id == product_id)
        if status:
            stmt = stmt.where(BillOfMaterial.status == status)
        return (await self.db.execute(stmt)).scalar_one()

    async def max_version(self, tenant_id: uuid.UUID, product_id: uuid.UUID) -> int:
        result = await self.db.execute(
            select(func.max(BillOfMaterial.version)).where(
                BillOfMaterial.tenant_id == tenant_id,
                BillOfMaterial.product_id == product_id,
            )
        )
        return result.scalar_one() or 0

    async def approved_for_product(
        self, tenant_id: uuid.UUID, product_id: uuid.UUID
    ) -> BillOfMaterial | None:
        result = await self.db.execute(
            select(BillOfMaterial)
            .options(selectinload(BillOfMaterial.items))
            .where(
                BillOfMaterial.tenant_id == tenant_id,
                BillOfMaterial.product_id == product_id,
                BillOfMaterial.status == "Approved",
            )
            .order_by(BillOfMaterial.version.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()
