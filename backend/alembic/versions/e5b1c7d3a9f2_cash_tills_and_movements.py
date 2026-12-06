"""Till sessions and cash movements (cash-in, drops, handovers) for Cash Management

Revision ID: e5b1c7d3a9f2
Revises: d2e8f4a6b9c1

New tables only, posting nothing: a till session's expected cash comes from records that already exist (cash sales, cash
refunds, cash-paid expenses, deposits) and cash movements between people stay within Cash on Hand. Adds the till variance
review threshold to the cash policy and the handover a deposit came from.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "e5b1c7d3a9f2"
down_revision: str | None = "d2e8f4a6b9c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def _user(name: str) -> sa.Column:
    return sa.Column(name, UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


def _stamps() -> list[sa.Column]:
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def upgrade() -> None:
    op.create_table(
        "cash_till_sessions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("reference", sa.String(30), nullable=False),
        sa.Column("client_key", sa.String(100), nullable=True),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("till_label", sa.String(80), nullable=False),
        sa.Column("cashier_id", UUID, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        _user("opened_by"),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("opening_float", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("status", sa.String(12), nullable=False, server_default="open"),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        _user("closed_by"),
        sa.Column("expected_cash", sa.Numeric(14, 2), nullable=True),
        sa.Column("counted_cash", sa.Numeric(14, 2), nullable=True),
        sa.Column("variance", sa.Numeric(14, 2), nullable=True),
        sa.Column("variance_reason", sa.Text, nullable=True),
        sa.Column("summary", postgresql.JSONB, nullable=True),
        sa.Column("review_status", sa.String(16), nullable=False, server_default="none"),
        _user("reviewed_by"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_comment", sa.Text, nullable=True),
        *_stamps(),
    )
    op.create_index("uq_cash_tills_tenant_reference", "cash_till_sessions", ["tenant_id", "reference"], unique=True)
    op.create_index("uq_cash_tills_tenant_client", "cash_till_sessions", ["tenant_id", "client_key"], unique=True, postgresql_where=sa.text("client_key IS NOT NULL"))
    op.create_index("uq_cash_tills_open_cashier", "cash_till_sessions", ["tenant_id", "cashier_id"], unique=True, postgresql_where=sa.text("status = 'open'"))
    op.create_index("ix_cash_tills_tenant_branch_status", "cash_till_sessions", ["tenant_id", "branch_id", "status"])
    op.create_table(
        "cash_movements",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("reference", sa.String(30), nullable=False),
        sa.Column("client_key", sa.String(100), nullable=True),
        sa.Column("session_id", UUID, sa.ForeignKey("cash_till_sessions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        _user("from_user_id"), _user("to_user_id"),
        sa.Column("to_location", sa.String(80), nullable=True),
        sa.Column("reason", sa.Text, nullable=True),
        _user("created_by"),
        sa.Column("ack_status", sa.String(12), nullable=False, server_default="pending"),
        _user("acknowledged_by"),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("ack_note", sa.Text, nullable=True),
        *_stamps(),
    )
    op.create_index("uq_cash_movements_tenant_reference", "cash_movements", ["tenant_id", "reference"], unique=True)
    op.create_index("uq_cash_movements_tenant_client", "cash_movements", ["tenant_id", "client_key"], unique=True, postgresql_where=sa.text("client_key IS NOT NULL"))
    op.create_index("ix_cash_movements_session", "cash_movements", ["session_id"])
    op.create_index("ix_cash_movements_tenant_ack", "cash_movements", ["tenant_id", "ack_status"])
    op.add_column("cash_policies", sa.Column("till_variance_threshold", sa.Numeric(14, 2), nullable=False, server_default="0"))
    op.add_column("cash_deposits", sa.Column("handover_id", UUID, sa.ForeignKey("cash_movements.id", ondelete="SET NULL"), nullable=True))


def downgrade() -> None:
    op.drop_column("cash_deposits", "handover_id")
    op.drop_column("cash_policies", "till_variance_threshold")
    op.drop_table("cash_movements")
    op.drop_table("cash_till_sessions")
