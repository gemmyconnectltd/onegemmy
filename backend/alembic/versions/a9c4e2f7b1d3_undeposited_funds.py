"""Undeposited funds and cash accountability: deposits, their allocations to cash payments, retention cases with history,
cash reconciliations and each business's retention policy; the cash_deposits permission

Revision ID: a9c4e2f7b1d3
Revises: f1b6d8e4a2c7

New tables only: no sale, payment or journal changes. Cash sales keep posting to Cash on Hand; these tables record which of
that cash has been banked and why the rest is held. Tracking starts on the day a business first opens the screen
(cash_policies.tracking_from), so cash handled before then is not flagged.
Permission cash_deposits (read, create, update, approve) is granted to the built-in roles that handle or review till cash.
Rollback: `alembic downgrade f1b6d8e4a2c7` drops the tables and the permission (deposits already confirmed stay in the
ledger as ordinary cash transfers).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a9c4e2f7b1d3"
down_revision: str | None = "f1b6d8e4a2c7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
GRANTS = {
    "Cashier": ("create",),
    "Cashier Supervisor": ("read", "create"),
    "Store Manager": ("read", "create", "approve"),
    "Branch Manager": ("read", "create", "approve"),
    "General Manager": ("read", "create", "approve"),
    "Operations Manager": ("read", "approve"),
    "Accountant": ("read", "create"),
    "Finance Manager": ("read", "create", "approve"),
    "Financial Controller": ("read", "approve"),
    "Treasury Officer": ("read", "create"),
    "Compliance Officer": ("read",),
    "Admin": ("read", "create", "update", "approve"),
    "Owner/CEO": ("read", "create", "update", "approve"),
}


def _user(name: str) -> sa.Column:
    return sa.Column(name, UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


def _stamps() -> list[sa.Column]:
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def _tenant() -> sa.Column:
    return sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)


def upgrade() -> None:
    op.create_table(
        "cash_policies",
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tracking_from", sa.Date, nullable=False),
        sa.Column("approval_threshold", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("manager_limit", sa.Numeric(14, 2), nullable=True),
        sa.Column("max_retention_days", sa.Integer, nullable=False, server_default="3"),
        sa.Column("escalate_after_days", sa.Integer, nullable=False, server_default="2"),
        sa.Column("explanation_min", sa.Integer, nullable=False, server_default="10"),
        sa.Column("evidence_reasons", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("independent_approval", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("confirm_deposits", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("aging_bands", postgresql.JSONB, nullable=False, server_default="[1, 3, 7, 14]"),
        _user("updated_by"), *_stamps(),
    )
    op.create_table(
        "cash_deposits",
        sa.Column("id", UUID, primary_key=True), _tenant(),
        sa.Column("reference", sa.String(30), nullable=False),
        sa.Column("client_key", sa.String(100), nullable=True),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("deposit_date", sa.Date, nullable=False),
        sa.Column("cash_account_id", UUID, sa.ForeignKey("accounting_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("bank_account_id", UUID, sa.ForeignKey("accounting_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("bank_reference", sa.String(100), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("slip_key", sa.String(64), nullable=True),
        sa.Column("slip_name", sa.String(255), nullable=True),
        sa.Column("slip_type", sa.String(40), nullable=True),
        _user("created_by"), _user("confirmed_by"),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("transaction_id", UUID, sa.ForeignKey("accounting_transactions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reversal_transaction_id", UUID, sa.ForeignKey("accounting_transactions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_reason", sa.Text, nullable=True),
        _user("reversed_by"),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        *_stamps(),
    )
    op.create_index("uq_cash_deposits_tenant_reference", "cash_deposits", ["tenant_id", "reference"], unique=True)
    op.create_index("uq_cash_deposits_tenant_client", "cash_deposits", ["tenant_id", "client_key"], unique=True,
                    postgresql_where=sa.text("client_key IS NOT NULL"))
    op.create_index("ix_cash_deposits_tenant_date", "cash_deposits", ["tenant_id", "deposit_date"])
    op.create_table(
        "cash_deposit_allocations",
        sa.Column("id", UUID, primary_key=True), _tenant(),
        sa.Column("deposit_id", UUID, sa.ForeignKey("cash_deposits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("payment_id", UUID, sa.ForeignKey("sales_order_payments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
    )
    op.create_index("uq_cash_allocation_deposit_payment", "cash_deposit_allocations", ["deposit_id", "payment_id"], unique=True)
    op.create_index("ix_cash_allocations_payment", "cash_deposit_allocations", ["payment_id"])
    op.create_table(
        "cash_retention_cases",
        sa.Column("id", UUID, primary_key=True), _tenant(),
        sa.Column("reference", sa.String(30), nullable=False),
        sa.Column("client_key", sa.String(100), nullable=True),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        _user("cashier_id"),
        sa.Column("business_date", sa.Date, nullable=False),
        sa.Column("collected", sa.Numeric(14, 2), nullable=False),
        sa.Column("retained", sa.Numeric(14, 2), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("explanation", sa.Text, nullable=False),
        sa.Column("expected_date", sa.Date, nullable=False),
        _user("reviewer_id"), _user("prepared_by"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending_review"),
        sa.Column("needs_review", sa.Boolean, nullable=False, server_default="true"),
        _user("decided_by"),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evidence_key", sa.String(64), nullable=True),
        sa.Column("evidence_name", sa.String(255), nullable=True),
        sa.Column("evidence_type", sa.String(40), nullable=True),
        *_stamps(),
    )
    op.create_index("uq_cash_cases_tenant_reference", "cash_retention_cases", ["tenant_id", "reference"], unique=True)
    op.create_index("uq_cash_cases_tenant_client", "cash_retention_cases", ["tenant_id", "client_key"], unique=True,
                    postgresql_where=sa.text("client_key IS NOT NULL"))
    op.create_index("uq_cash_cases_open_batch", "cash_retention_cases", ["tenant_id", "branch_id", "cashier_id", "business_date"],
                    unique=True, postgresql_where=sa.text("status <> 'reversed'"))
    op.create_index("ix_cash_cases_tenant_status", "cash_retention_cases", ["tenant_id", "status"])
    op.create_table(
        "cash_case_events",
        sa.Column("id", UUID, primary_key=True), _tenant(),
        sa.Column("case_id", UUID, sa.ForeignKey("cash_retention_cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        _user("actor_id"),
        sa.Column("actor_name", sa.String(200), nullable=True),
        sa.Column("comment", sa.Text, nullable=True),
        sa.Column("data", postgresql.JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_cash_case_events_case", "cash_case_events", ["case_id", "created_at"])
    op.create_table(
        "cash_reconciliations",
        sa.Column("id", UUID, primary_key=True), _tenant(),
        sa.Column("reference", sa.String(30), nullable=False),
        sa.Column("client_key", sa.String(100), nullable=True),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cash_account_id", UUID, sa.ForeignKey("accounting_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("as_of", sa.Date, nullable=False),
        sa.Column("system_balance", sa.Numeric(14, 2), nullable=False),
        sa.Column("undeposited", sa.Numeric(14, 2), nullable=False),
        sa.Column("deposits_confirmed", sa.Numeric(14, 2), nullable=False),
        sa.Column("counted", sa.Numeric(14, 2), nullable=False),
        sa.Column("variance", sa.Numeric(14, 2), nullable=False),
        sa.Column("deposit_reference", sa.String(100), nullable=True),
        sa.Column("explanation", sa.Text, nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="submitted"),
        _user("prepared_by"), _user("reviewed_by"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_comment", sa.Text, nullable=True),
        *_stamps(),
    )
    op.create_index("uq_cash_recs_tenant_reference", "cash_reconciliations", ["tenant_id", "reference"], unique=True)
    op.create_index("uq_cash_recs_tenant_client", "cash_reconciliations", ["tenant_id", "client_key"], unique=True,
                    postgresql_where=sa.text("client_key IS NOT NULL"))

    for action in ("read", "create", "update", "approve"):
        op.execute(sa.text("""
            INSERT INTO permissions (id, name, resource, action, description, created_at, updated_at)
            SELECT gen_random_uuid(), :name, 'cash_deposits', :action, :description, now(), now()
            WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE name = :name)
        """).bindparams(name=f"cash_deposits:{action}", action=action, description=f"Undeposited funds: {action}"))
    for role, actions in GRANTS.items():
        op.execute(sa.text("""
            INSERT INTO role_permissions (role_id, permission_id)
            SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
            WHERE r.name = :role AND p.name = ANY(:names)
              AND NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id)
        """).bindparams(sa.bindparam("role", value=role),
                        sa.bindparam("names", value=[f"cash_deposits:{a}" for a in actions], type_=sa.ARRAY(sa.String))))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE resource = 'cash_deposits')"))
    op.execute(sa.text("DELETE FROM permissions WHERE resource = 'cash_deposits'"))
    for table in ("cash_reconciliations", "cash_case_events", "cash_retention_cases", "cash_deposit_allocations", "cash_deposits", "cash_policies"):
        op.drop_table(table)
