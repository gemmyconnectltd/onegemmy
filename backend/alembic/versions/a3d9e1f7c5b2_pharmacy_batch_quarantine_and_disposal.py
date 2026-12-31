"""Medicine batches can be quarantined and disposed of: why, their value while on hold, and who asked to destroy them

Revision ID: a3d9e1f7c5b2
Revises: e7b4c2d9a1f6
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a3d9e1f7c5b2"
down_revision: str | None = "e7b4c2d9a1f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("inventory_batches", sa.Column("hold_reason", sa.String(20), nullable=True))
    op.add_column("inventory_batches", sa.Column("hold_value", sa.Numeric(14, 2), nullable=False, server_default="0"))
    op.add_column("inventory_batches", sa.Column("disposal_method", sa.String(20), nullable=True))
    op.add_column("inventory_batches", sa.Column("disposal_note", sa.Text(), nullable=True))
    op.add_column("inventory_batches", sa.Column("disposal_requested_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("inventory_batches", sa.Column("disposal_requested_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_inventory_batches_disposal_requested_by", "inventory_batches", "users", ["disposal_requested_by"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_inventory_batches_disposal_requested_by", "inventory_batches", type_="foreignkey")
    for column in ("disposal_requested_by", "disposal_requested_at", "disposal_note", "disposal_method", "hold_value", "hold_reason"):
        op.drop_column("inventory_batches", column)
