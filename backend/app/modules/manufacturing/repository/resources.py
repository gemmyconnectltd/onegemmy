import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.repository import BaseRepository
from app.modules.manufacturing.models.resources import (
    MaterialIntake,
    Meter,
    MeterReading,
    SupplySource,
    UsageEntry,
)


class SupplySourceRepository(BaseRepository[SupplySource]):
    model = SupplySource

    async def get_by_id_for_tenant(self, tenant_id: uuid.UUID, id: uuid.UUID) -> SupplySource | None:
        result = await self.db.execute(
            select(SupplySource)
            .where(SupplySource.id == id, SupplySource.tenant_id == tenant_id)
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def list_for_tenant(
        self, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
        branch_id: uuid.UUID | None = None, status: str | None = None,
    ) -> list[SupplySource]:
        stmt = select(SupplySource).where(SupplySource.tenant_id == tenant_id)
        if branch_id:
            stmt = stmt.where(SupplySource.branch_id == branch_id)
        if status:
            stmt = stmt.where(SupplySource.status == status)
        result = await self.db.execute(
            stmt.order_by(SupplySource.name).offset(offset).limit(limit)
        )
        return list(result.scalars().all())

    async def count_for_tenant(
        self, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None, status: str | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(SupplySource).where(SupplySource.tenant_id == tenant_id)
        if branch_id:
            stmt = stmt.where(SupplySource.branch_id == branch_id)
        if status:
            stmt = stmt.where(SupplySource.status == status)
        return (await self.db.execute(stmt)).scalar_one()


class MeterRepository(BaseRepository[Meter]):
    model = Meter

    async def get_by_id_for_tenant(self, tenant_id: uuid.UUID, id: uuid.UUID) -> Meter | None:
        result = await self.db.execute(
            select(Meter)
            .options(selectinload(Meter.source))
            .where(Meter.id == id, Meter.tenant_id == tenant_id)
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def list_for_tenant(
        self, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
        branch_id: uuid.UUID | None = None, source_id: uuid.UUID | None = None,
    ) -> list[Meter]:
        stmt = select(Meter).options(selectinload(Meter.source)).where(
            Meter.tenant_id == tenant_id
        )
        if branch_id:
            stmt = stmt.where(Meter.branch_id == branch_id)
        if source_id:
            stmt = stmt.where(Meter.source_id == source_id)
        result = await self.db.execute(
            stmt.order_by(Meter.meter_ref).offset(offset).limit(limit)
        )
        return list(result.scalars().all())

    async def count_for_tenant(
        self, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None,
        source_id: uuid.UUID | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(Meter).where(Meter.tenant_id == tenant_id)
        if branch_id:
            stmt = stmt.where(Meter.branch_id == branch_id)
        if source_id:
            stmt = stmt.where(Meter.source_id == source_id)
        return (await self.db.execute(stmt)).scalar_one()


class MeterReadingRepository(BaseRepository[MeterReading]):
    model = MeterReading

    async def get_by_id_for_tenant(self, tenant_id: uuid.UUID, id: uuid.UUID) -> MeterReading | None:
        result = await self.db.execute(
            select(MeterReading)
            .options(selectinload(MeterReading.meter))
            .where(MeterReading.id == id, MeterReading.tenant_id == tenant_id)
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def last_for_meter(self, tenant_id: uuid.UUID, meter_id: uuid.UUID) -> MeterReading | None:
        result = await self.db.execute(
            select(MeterReading)
            .where(MeterReading.tenant_id == tenant_id, MeterReading.meter_id == meter_id)
            .order_by(MeterReading.reading_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def exists_at(self, tenant_id: uuid.UUID, meter_id: uuid.UUID, reading_at) -> bool:
        result = await self.db.execute(
            select(MeterReading.id).where(
                MeterReading.tenant_id == tenant_id,
                MeterReading.meter_id == meter_id,
                MeterReading.reading_at == reading_at,
            ).limit(1)
        )
        return result.first() is not None

    async def list_for_tenant(
        self, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
        meter_id: uuid.UUID | None = None, status: str | None = None,
    ) -> list[MeterReading]:
        stmt = select(MeterReading).options(selectinload(MeterReading.meter)).where(
            MeterReading.tenant_id == tenant_id
        )
        if meter_id:
            stmt = stmt.where(MeterReading.meter_id == meter_id)
        if status:
            stmt = stmt.where(MeterReading.status == status)
        result = await self.db.execute(
            stmt.order_by(MeterReading.reading_at.desc()).offset(offset).limit(limit)
        )
        return list(result.scalars().all())

    async def count_for_tenant(
        self, tenant_id: uuid.UUID, meter_id: uuid.UUID | None = None, status: str | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(MeterReading).where(MeterReading.tenant_id == tenant_id)
        if meter_id:
            stmt = stmt.where(MeterReading.meter_id == meter_id)
        if status:
            stmt = stmt.where(MeterReading.status == status)
        return (await self.db.execute(stmt)).scalar_one()


class MaterialIntakeRepository(BaseRepository[MaterialIntake]):
    model = MaterialIntake

    async def get_by_id_for_tenant(self, tenant_id: uuid.UUID, id: uuid.UUID) -> MaterialIntake | None:
        result = await self.db.execute(
            select(MaterialIntake)
            .options(selectinload(MaterialIntake.source))
            .where(MaterialIntake.id == id, MaterialIntake.tenant_id == tenant_id)
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def list_for_tenant(
        self, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
        branch_id: uuid.UUID | None = None, source_id: uuid.UUID | None = None,
    ) -> list[MaterialIntake]:
        stmt = select(MaterialIntake).options(selectinload(MaterialIntake.source)).where(
            MaterialIntake.tenant_id == tenant_id
        )
        if branch_id:
            stmt = stmt.where(MaterialIntake.branch_id == branch_id)
        if source_id:
            stmt = stmt.where(MaterialIntake.source_id == source_id)
        result = await self.db.execute(
            stmt.order_by(MaterialIntake.intake_at.desc()).offset(offset).limit(limit)
        )
        return list(result.scalars().all())

    async def count_for_tenant(
        self, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None,
        source_id: uuid.UUID | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(MaterialIntake).where(MaterialIntake.tenant_id == tenant_id)
        if branch_id:
            stmt = stmt.where(MaterialIntake.branch_id == branch_id)
        if source_id:
            stmt = stmt.where(MaterialIntake.source_id == source_id)
        return (await self.db.execute(stmt)).scalar_one()


class UsageEntryRepository(BaseRepository[UsageEntry]):
    model = UsageEntry

    async def get_by_id_for_tenant(self, tenant_id: uuid.UUID, id: uuid.UUID) -> UsageEntry | None:
        result = await self.db.execute(
            select(UsageEntry).where(
                UsageEntry.id == id, UsageEntry.tenant_id == tenant_id
            ).execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def list_for_tenant(
        self, tenant_id: uuid.UUID, offset: int = 0, limit: int = 50,
        branch_id: uuid.UUID | None = None, category: str | None = None,
        period_start=None, period_end=None,
    ) -> list[UsageEntry]:
        stmt = select(UsageEntry).where(UsageEntry.tenant_id == tenant_id)
        if branch_id:
            stmt = stmt.where(UsageEntry.branch_id == branch_id)
        if category:
            stmt = stmt.where(UsageEntry.category == category)
        if period_start:
            stmt = stmt.where(UsageEntry.period_date >= period_start)
        if period_end:
            stmt = stmt.where(UsageEntry.period_date <= period_end)
        result = await self.db.execute(
            stmt.order_by(UsageEntry.period_date.desc()).offset(offset).limit(limit)
        )
        return list(result.scalars().all())

    async def count_for_tenant(
        self, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None,
        category: str | None = None, period_start=None, period_end=None,
    ) -> int:
        stmt = select(func.count()).select_from(UsageEntry).where(
            UsageEntry.tenant_id == tenant_id
        )
        if branch_id:
            stmt = stmt.where(UsageEntry.branch_id == branch_id)
        if category:
            stmt = stmt.where(UsageEntry.category == category)
        if period_start:
            stmt = stmt.where(UsageEntry.period_date >= period_start)
        if period_end:
            stmt = stmt.where(UsageEntry.period_date <= period_end)
        return (await self.db.execute(stmt)).scalar_one()
