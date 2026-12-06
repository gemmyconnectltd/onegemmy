"""Purchase prices are entered only by people allowed to: the cost_prices:update permission

Revision ID: f1b6d8e4a2c7
Revises: e7a3c5b9d2f1

Adds cost_prices:update ("Change cost prices"), separate from seeing them (cost_prices:read). Purchase prices are managed
centrally: the built-in Admin, Owner/CEO and Operations Manager roles get both, in every business. The General Manager role
no longer gets them by default (it received "See cost prices" in e7a3c5b9d2f1, the release before): owners and
administrators always see and change costs whatever their role, and anyone else only once an owner grants the permission.
Rollback: `alembic downgrade e7a3c5b9d2f1` removes cost_prices:update and gives General Manager "See cost prices" again.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f1b6d8e4a2c7"
down_revision: str | None = "e7a3c5b9d2f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = ("Admin", "Owner/CEO", "Operations Manager")
NAMES = ("cost_prices:read", "cost_prices:update")


def _grant(names: Sequence[str], roles: Sequence[str]) -> None:
    op.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
        WHERE p.name = ANY(:names) AND r.name = ANY(:roles)
          AND NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id)
    """).bindparams(sa.bindparam("names", value=list(names), type_=sa.ARRAY(sa.String)),
                    sa.bindparam("roles", value=list(roles), type_=sa.ARRAY(sa.String))))


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO permissions (id, name, resource, action, description, created_at, updated_at)
        SELECT gen_random_uuid(), 'cost_prices:update', 'cost_prices', 'update', 'Can enter and change cost prices', now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE name = 'cost_prices:update')
    """))
    _grant(NAMES, ROLES)
    op.execute(sa.text("""
        DELETE FROM role_permissions rp USING roles r, permissions p
        WHERE rp.role_id = r.id AND rp.permission_id = p.id AND r.name = 'General Manager' AND p.name = 'cost_prices:read'
    """))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE name = 'cost_prices:update')"))
    op.execute(sa.text("DELETE FROM permissions WHERE name = 'cost_prices:update'"))
    op.execute(sa.text("""
        DELETE FROM role_permissions rp USING roles r, permissions p
        WHERE rp.role_id = r.id AND rp.permission_id = p.id AND r.name = 'Operations Manager' AND p.name = 'cost_prices:read'
    """))
    _grant(("cost_prices:read",), ("General Manager",))
