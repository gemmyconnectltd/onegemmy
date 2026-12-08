"""Sales Manager records end-of-day bank deposits: cash_deposits read and create on the built-in Sales Manager role

Revision ID: a2e6c8f4d1b9
Revises: b7d1e4c9a2f3

The Sales Manager can see the cash collected in their branches and record the deposit taken to the bank or mobile money.
Confirming deposits and approving retained cash stay with finance (cash_deposits:approve), so one person never both
records and confirms a deposit. Rollback: `alembic downgrade b7d1e4c9a2f3` removes the two grants from Sales Manager.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a2e6c8f4d1b9"
down_revision: str | None = "b7d1e4c9a2f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAMES = ("cash_deposits:read", "cash_deposits:create")


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
        WHERE r.name = 'Sales Manager' AND p.name = ANY(:names)
          AND NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id)
    """).bindparams(sa.bindparam("names", value=list(NAMES), type_=sa.ARRAY(sa.String))))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM role_permissions rp USING roles r, permissions p
        WHERE rp.role_id = r.id AND rp.permission_id = p.id AND r.name = 'Sales Manager' AND p.name = ANY(:names)
    """).bindparams(sa.bindparam("names", value=list(NAMES), type_=sa.ARRAY(sa.String))))
