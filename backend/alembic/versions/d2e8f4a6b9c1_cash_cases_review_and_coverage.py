"""Retained cash: each case covers the cash collected up to when it was opened; review status and deposit progress kept apart;
approver comments; reversing journals linked to what they reverse

Revision ID: d2e8f4a6b9c1
Revises: a9c4e2f7b1d3

- cash_retention_cases.covers_from / covers_until: the case explains the batch's cash collected in (covers_from, covers_until].
  Cash collected later is not part of it: it needs its own explanation (a new case). Existing cases cover up to when they
  were opened. The one-case-per-batch index is dropped: a batch can now have one case per stretch of held cash.
- review_status (draft, pending_review, approved, rejected, clarification) and deposit_progress (held, partial, deposited)
  replace the single mixed status; status keeps only the lifecycle (open, closed, reversed).
- escalated_at: set when no independent manager can review a case.
- cash_policies.approve_comment_above: approving cash held at or above this amount needs a comment.
- cash_case_reviews: one row per review decision (reviewer, decision, comments, time).
- accounting_transactions.reversal_of_id: a reversing journal points at the journal it reverses (filled for existing ones).
No posting changes.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "d2e8f4a6b9c1"
down_revision: str | None = "a9c4e2f7b1d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("cash_retention_cases", sa.Column("covers_from", sa.DateTime(timezone=True), nullable=True))
    op.add_column("cash_retention_cases", sa.Column("covers_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("cash_retention_cases", sa.Column("review_status", sa.String(16), nullable=False, server_default="pending_review"))
    op.add_column("cash_retention_cases", sa.Column("deposit_progress", sa.String(12), nullable=False, server_default="held"))
    op.add_column("cash_retention_cases", sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE cash_retention_cases SET covers_until = created_at")
    op.execute("""UPDATE cash_retention_cases SET
        review_status = CASE WHEN status IN ('draft','pending_review','approved','rejected','clarification') THEN status ELSE 'approved' END,
        deposit_progress = CASE WHEN status = 'closed' THEN 'deposited' ELSE 'held' END,
        status = CASE WHEN status IN ('closed','reversed') THEN status ELSE 'open' END""")
    op.alter_column("cash_retention_cases", "covers_until", nullable=False)
    op.alter_column("cash_retention_cases", "status", server_default="open")
    op.drop_index("uq_cash_cases_open_batch", table_name="cash_retention_cases")
    op.create_index("ix_cash_cases_batch", "cash_retention_cases", ["tenant_id", "business_date", "branch_id", "cashier_id"])

    op.add_column("cash_policies", sa.Column("approve_comment_above", sa.Numeric(14, 2), nullable=True))

    op.create_table(
        "cash_case_reviews",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("case_id", UUID, sa.ForeignKey("cash_retention_cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("comments", sa.Text, nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_cash_case_reviews_case", "cash_case_reviews", ["case_id", "reviewed_at"])
    op.execute("""INSERT INTO cash_case_reviews (id, tenant_id, case_id, reviewer_id, decision, comments, reviewed_at)
        SELECT gen_random_uuid(), tenant_id, case_id, actor_id, kind, comment, created_at FROM cash_case_events
        WHERE kind IN ('approved','rejected','clarification')""")

    op.add_column("accounting_transactions", sa.Column("reversal_of_id", UUID, sa.ForeignKey("accounting_transactions.id", ondelete="SET NULL"), nullable=True))
    op.execute("""UPDATE accounting_transactions t SET reversal_of_id = o.id FROM accounting_transactions o
        WHERE t.client_reference LIKE 'rev:%' AND o.id::text = substring(t.client_reference from 5) AND o.tenant_id = t.tenant_id""")


def downgrade() -> None:
    op.drop_column("accounting_transactions", "reversal_of_id")
    op.drop_index("ix_cash_case_reviews_case", table_name="cash_case_reviews")
    op.drop_table("cash_case_reviews")
    op.drop_column("cash_policies", "approve_comment_above")
    op.drop_index("ix_cash_cases_batch", table_name="cash_retention_cases")
    op.execute("""UPDATE cash_retention_cases SET status = CASE WHEN status IN ('closed','reversed') THEN status ELSE review_status END""")
    op.alter_column("cash_retention_cases", "status", server_default="pending_review")
    for column in ("escalated_at", "deposit_progress", "review_status", "covers_until", "covers_from"):
        op.drop_column("cash_retention_cases", column)
    op.create_index("uq_cash_cases_open_batch", "cash_retention_cases", ["tenant_id", "branch_id", "cashier_id", "business_date"],
                    unique=True, postgresql_where=sa.text("status <> 'reversed'"))
