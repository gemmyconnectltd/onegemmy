"""General Manager sees cost prices again: cost_prices:read on the built-in General Manager role

Revision ID: b8e2d4f6a1c3
Revises: f7c2d9e4b8a1

Cost prices are seen by the people who run the business: owners and administrators (always), Owner/CEO, Operations Manager
and, from this release, General Manager. General Manager only sees them; changing a purchase price stays with Operations
(cost_prices:update). Every other role keeps costs hidden unless an owner grants "See cost prices" on it.
No product, price or sale changes. Rollback: `alembic downgrade f7c2d9e4b8a1` removes the grant from General Manager.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b8e2d4f6a1c3"
down_revision: str | None = "f7c2d9e4b8a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
        WHERE p.name = 'cost_prices:read' AND r.name = 'General Manager'
          AND NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id)
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM role_permissions rp USING roles r, permissions p
        WHERE rp.role_id = r.id AND rp.permission_id = p.id AND r.name = 'General Manager' AND p.name = 'cost_prices:read'
    """))
