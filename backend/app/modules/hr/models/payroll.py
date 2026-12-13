import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin


class PayrollEntry(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "hr_payroll_entries"

    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM
    base_salary: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    bonus: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    deductions: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    net_pay: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    # Statutory deductions from the approved Tax Management rules in force at the end of the period (never from unreviewed
    # rates). `deductions` is their total plus `other_deductions` (what HR entered); employer RSSB is a cost on top of gross.
    other_deductions: Mapped[float] = mapped_column(Numeric(14, 2), default=0, server_default="0")
    paye: Mapped[float] = mapped_column(Numeric(14, 2), default=0, server_default="0")
    rssb_employee: Mapped[float] = mapped_column(Numeric(14, 2), default=0, server_default="0")
    rssb_employer: Mapped[float] = mapped_column(Numeric(14, 2), default=0, server_default="0")
    paye_code: Mapped[str | None] = mapped_column(String(30))
    paye_rule_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    rssb_rule_version_ids: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # calculated | not_configured (no approved rule: nothing statutory deducted) | manual (HR entered every deduction itself)
    statutory_status: Mapped[str] = mapped_column(String(20), default="not_configured", server_default="not_configured")
    status: Mapped[str] = mapped_column(String(20), default="Pending")  # Pending | Paid
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    employee = relationship("Employee", back_populates="payroll_entries", lazy="joined")

    __table_args__ = (
        Index("uq_hr_payroll_tenant_employee_period", "tenant_id", "employee_id", "period", unique=True),
        Index("ix_hr_payroll_tenant_id", "tenant_id"),
        Index("ix_hr_payroll_period", "period"),
    )
