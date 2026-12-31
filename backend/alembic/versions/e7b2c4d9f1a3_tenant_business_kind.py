"""The kind of business within its industry (tenants.business_kind), chosen in onboarding

Revision ID: e7b2c4d9f1a3
Revises: d5f1a3c7e9b2

Additive only: one nullable column. Existing businesses keep NULL (they never chose one) and nothing about them changes.
Rollback: `alembic downgrade d5f1a3c7e9b2` drops the column.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e7b2c4d9f1a3"
down_revision: str | None = "d5f1a3c7e9b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("business_kind", sa.String(length=80), nullable=True))


def downgrade() -> None:
    op.drop_column("tenants", "business_kind")
