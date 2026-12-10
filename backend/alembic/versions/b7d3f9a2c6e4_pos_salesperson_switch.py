"""Choosing the salesperson at the POS is a per-business switch Pesaa controls (Tenant.pos_salesperson_picker)

Revision ID: b7d3f9a2c6e4
Revises: a4c8e2f6b1d3

Off for every business: Pesaa switches it on in the admin portal for a business that asks for it. Who may pick another salesperson is the permission pos:assign_salesperson (owners always may).
Rollback: `alembic downgrade a4c8e2f6b1d3` drops the column (sales keep their salesperson).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b7d3f9a2c6e4"
down_revision: str | None = "a4c8e2f6b1d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("pos_salesperson_picker", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("tenants", "pos_salesperson_picker")
