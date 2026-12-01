import uuid

from sqlalchemy import Boolean, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin
from app.modules.tenants.models.mixins import TenantScopedMixin

# type: Assets | Liabilities | Equity | Revenue | Expense
# normal_balance: debit | credit


class Account(UUIDPKMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "accounting_accounts"

    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    normal_balance: Mapped[str] = mapped_column(String(6), nullable=False)  # debit | credit
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    group_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # Profit-and-loss section (service/pnl_sections.py): sales | other_income for Revenue; cogs | operating | other_expense for
    # Expense. None falls back to the code range. Reporting only: changing it never touches a journal.
    pnl_section: Mapped[str | None] = mapped_column(String(20), nullable=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounting_accounts.id", ondelete="RESTRICT"), nullable=True)
    # Cash-type accounts (Assets 10xx) only: cash_in_hand | mobile_money | bank (service/cash_kinds.py). None falls back to the
    # code range and name. It decides which money tile and Bank/MoMo split the account's balance counts in.
    cash_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)

    transaction_lines = relationship("TransactionLine", back_populates="account", lazy="noload")
    budgets = relationship("Budget", back_populates="account", lazy="noload")
    expenses = relationship("Expense", back_populates="account", lazy="noload")

    __table_args__ = (
        Index("uq_accounting_accounts_tenant_code", "tenant_id", "code", unique=True),
        Index("ix_accounting_accounts_tenant_id", "tenant_id"),
        Index("ix_accounting_accounts_type", "tenant_id", "type"),
        Index("ix_accounting_accounts_tenant_parent", "tenant_id", "parent_id"),
    )
