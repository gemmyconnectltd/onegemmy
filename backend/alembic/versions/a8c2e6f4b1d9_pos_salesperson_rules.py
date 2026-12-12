"""Per-business rules for the POS salesperson picker: who may pick, who is listed, which levels may be credited

Revision ID: a8c2e6f4b1d9
Revises: f3b7d1e9a2c4

Pesaa sets these in the admin portal (Businesses › business › POS salesperson). Empty means the defaults: the owner plus anyone
with "Choose the salesperson" may pick; they see the owner and people at their level or below; every level may be credited.
Rollback: `alembic downgrade f3b7d1e9a2c4` drops the rules (every business goes back to the defaults).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a8c2e6f4b1d9"
down_revision: str | None = "f3b7d1e9a2c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("pos_salesperson_rules", postgresql.JSONB(astext_type=sa.Text()), nullable=False,
                                       server_default="{}"))


def downgrade() -> None:
    op.drop_column("tenants", "pos_salesperson_rules")
