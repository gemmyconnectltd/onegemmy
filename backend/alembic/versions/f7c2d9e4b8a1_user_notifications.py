"""In-app notifications per person (the top bar's bell)

Revision ID: f7c2d9e4b8a1
Revises: e5b1c7d3a9f2

New table only. Rollback: `alembic downgrade e5b1c7d3a9f2` drops it.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "f7c2d9e4b8a1"
down_revision: str | None = "e5b1c7d3a9f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "user_notifications",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text, nullable=True),
        sa.Column("link", sa.String(500), nullable=True),
        sa.Column("dedupe_key", sa.String(200), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("uq_user_notifications_user_dedupe", "user_notifications", ["user_id", "dedupe_key"], unique=True)
    op.create_index("ix_user_notifications_user_unread", "user_notifications", ["user_id", "read_at", "created_at"])


def downgrade() -> None:
    op.drop_table("user_notifications")
