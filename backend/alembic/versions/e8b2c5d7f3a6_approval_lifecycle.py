"""Approval requests get a reference number and their own execution record (approved is not the same as done)

Revision ID: e8b2c5d7f3a6
Revises: d6a3f9c1e7b4

Backfill: every existing request gets REQ-nnnnn in the order it was made, per business. Approved requests that were applied
are "executed"; approved discounts used at a sale are "executed", unused ones "waiting"; approved transfers "waiting" until
completed. Nothing is deleted. Rollback: `alembic downgrade d6a3f9c1e7b4` drops the new columns.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e8b2c5d7f3a6"
down_revision: str | None = "d6a3f9c1e7b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for name, kind in (("reference", sa.String(20)), ("execution_status", sa.String(12)), ("executed_at", sa.DateTime(timezone=True)),
                       ("execution_error", sa.Text()), ("result_ref", sa.String(120))):
        op.add_column("approval_requests", sa.Column(name, kind, nullable=True))
    op.execute("""
        UPDATE approval_requests r SET reference = 'REQ-' || lpad(n.rn::text, 5, '0')
        FROM (SELECT id, row_number() OVER (PARTITION BY tenant_id ORDER BY created_at, id) AS rn FROM approval_requests) n WHERE n.id = r.id
    """)
    op.execute("""
        UPDATE approval_requests SET
          execution_status = CASE WHEN applied_at IS NOT NULL THEN 'executed' ELSE 'waiting' END,
          executed_at = applied_at
        WHERE status = 'approved'
    """)
    op.create_index("ix_approval_requests_reference", "approval_requests", ["tenant_id", "reference"])
    op.create_index("ix_approval_requests_requester", "approval_requests", ["tenant_id", "requested_by", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_approval_requests_requester", "approval_requests")
    op.drop_index("ix_approval_requests_reference", "approval_requests")
    for name in ("result_ref", "execution_error", "executed_at", "execution_status", "reference"):
        op.drop_column("approval_requests", name)
