"""Wholesale is a per-business switch Pesaa turns on (Tenant.wholesale), off by default

Revision ID: d8f2a6c4e1b7
Revises: c5b9e3a7d2f8

Businesses that already made a wholesale sale keep it on, so nothing they use disappears. Everyone else starts with it
off and sees no wholesale anywhere until Pesaa switches it on. Rollback: `alembic downgrade c5b9e3a7d2f8` drops the column
(wholesale prices and orders are kept).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d8f2a6c4e1b7"
down_revision: str | None = "c5b9e3a7d2f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("wholesale", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute(sa.text("UPDATE tenants SET wholesale = true WHERE id IN (SELECT DISTINCT tenant_id FROM sales_orders WHERE sales_channel = 'wholesale')"))


def downgrade() -> None:
    op.drop_column("tenants", "wholesale")
