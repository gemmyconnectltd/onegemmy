"""A daily check on what is made when sold (e.g. free chlorine in the water tank), per branch and tank, pass or fail.
Manufacturing settings may require today's passed check before refill sales (`daily_check_blocks_sales`)."""
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.models import UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

RESULTS = ("pass", "fail")


class DailyCheck(UUIDPKMixin, TenantScopedMixin, Base):
    __tablename__ = "manufacturing_daily_checks"

    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    check_date: Mapped[date] = mapped_column(Date, nullable=False)
    tank: Mapped[str | None] = mapped_column(String(80), nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[str | None] = mapped_column(String(60), nullable=True)
    result: Mapped[str] = mapped_column(String(10), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_mfg_daily_checks_day", "tenant_id", "check_date", "branch_id"),)
