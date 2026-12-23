"""Manufacturing sale options are a per-business switch Pesaa turns on (Tenant.sale_options), off by default

Revision ID: a1c4e7f20b93
Revises: 990180dd1c0f

Additive: one column. A business that already set up sale options keeps them on, so nothing it uses disappears; every other
business starts with them off and sees no Refill / New container options until Pesaa switches them on. Rollback:
`alembic downgrade 990180dd1c0f` drops the column (options and past sales are kept).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a1c4e7f20b93"
down_revision: str | None = "990180dd1c0f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("sale_options", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute(sa.text("UPDATE tenants SET sale_options = true WHERE id IN (SELECT DISTINCT tenant_id FROM manufacturing_sale_options)"))


def downgrade() -> None:
    op.drop_column("tenants", "sale_options")
