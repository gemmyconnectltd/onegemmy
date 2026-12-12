"""Choosing the salesperson at the POS is on by default, for every business

Revision ID: d9f4b2c7e1a3
Revises: c2e8a4f1b9d5

Every business, existing and new, gets the POS salesperson picker. Pesaa can still switch it off for one business in the admin
portal. Who may pick another person stays the permission pos:assign_salesperson, and only people at their level or below.
Rollback: `alembic downgrade c2e8a4f1b9d5` makes new businesses start with it off again (existing values are kept).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d9f4b2c7e1a3"
down_revision: str | None = "c2e8a4f1b9d5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("tenants", "pos_salesperson_picker", server_default=sa.true())
    op.execute(sa.text("UPDATE tenants SET pos_salesperson_picker = true"))


def downgrade() -> None:
    op.alter_column("tenants", "pos_salesperson_picker", server_default=sa.false())
