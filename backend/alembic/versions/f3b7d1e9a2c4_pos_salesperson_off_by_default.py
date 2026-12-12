"""Choosing the salesperson at the POS is off again for every business; Pesaa switches it on per business

Revision ID: f3b7d1e9a2c4
Revises: e5a1c8d3f7b2

Reverses d9f4b2c7e1a3: the POS salesperson picker is hidden for every business, existing and new. Pesaa switches it on for one
business in the admin portal (Businesses › business › POS salesperson). Who may pick another person stays the permission
pos:assign_salesperson, and only people at their level or below.
Rollback: `alembic downgrade e5a1c8d3f7b2` makes new businesses start with it on again (existing values are kept).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f3b7d1e9a2c4"
down_revision: str | None = "e5a1c8d3f7b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("tenants", "pos_salesperson_picker", server_default=sa.false())
    op.execute(sa.text("UPDATE tenants SET pos_salesperson_picker = false"))


def downgrade() -> None:
    op.alter_column("tenants", "pos_salesperson_picker", server_default=sa.true())
