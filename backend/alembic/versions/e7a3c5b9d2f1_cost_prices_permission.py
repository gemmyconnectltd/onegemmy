"""Cost prices are visible only to people allowed to see them: the cost_prices:read permission

Revision ID: e7a3c5b9d2f1
Revises: d4f8b2a6c1e3

Adds the permission cost_prices:read ("See cost prices") and gives it to the built-in roles that run the whole business
(Admin, Owner/CEO, General Manager) in every business. Owners and administrators always see costs whatever their role;
everyone else sees them only once an owner grants the permission on their role. No product, price or sale changes.
Rollback: `alembic downgrade d4f8b2a6c1e3` removes the permission and its grants (costs are then hidden from everyone
but owners and administrators until the code is rolled back too).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e7a3c5b9d2f1"
down_revision: str | None = "d4f8b2a6c1e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = ("Admin", "Owner/CEO", "General Manager")


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO permissions (id, name, resource, action, description, created_at, updated_at)
        SELECT gen_random_uuid(), 'cost_prices:read', 'cost_prices', 'read', 'Can see cost prices', now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE name = 'cost_prices:read')
    """))
    op.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
        WHERE p.name = 'cost_prices:read' AND r.name = ANY(:roles)
          AND NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id)
    """).bindparams(sa.bindparam("roles", value=list(ROLES), type_=sa.ARRAY(sa.String))))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE name = 'cost_prices:read')"))
    op.execute(sa.text("DELETE FROM permissions WHERE name = 'cost_prices:read'"))
