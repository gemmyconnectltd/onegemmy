"""Add the permissions introduced with quality release, backdating and choosing the salesperson; let POS roles choose the salesperson

Revision ID: c2e8a4f1b9d5
Revises: b7d3f9a2c6e4

The permission catalogue is only seeded when a business registers, so pos:assign_salesperson, orders:backdate and quality:release
never reached existing databases and could not be granted. They are added here. Every existing role that may sell at the POS
(pos:create) is given pos:assign_salesperson, ready for when Pesaa switches the salesperson picker on for that business; whom a
person can pick is still limited to their own level and below, and an owner can take the permission away per role. Rollback removes the grants and
the three permissions.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c2e8a4f1b9d5"
down_revision: str | None = "b7d3f9a2c6e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW = (("pos", "assign_salesperson", "Can choose the salesperson on a sale"),
       ("orders", "backdate", "Can record sales for an earlier date"),
       ("quality", "release", "Can release batches to saleable stock"))


def upgrade() -> None:
    for resource, action, description in NEW:
        op.execute(sa.text("""
            INSERT INTO permissions (id, name, resource, action, description, created_at, updated_at)
            SELECT md5(random()::text || clock_timestamp()::text || :name)::uuid, :name, :resource, :action, :description, now(), now()
            WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE name = :name)
        """).bindparams(name=f"{resource}:{action}", resource=resource, action=action, description=description))
    op.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT DISTINCT rp.role_id, (SELECT id FROM permissions WHERE name = 'pos:assign_salesperson')
        FROM role_permissions rp JOIN permissions p ON p.id = rp.permission_id
        WHERE p.name = 'pos:create'
          AND NOT EXISTS (SELECT 1 FROM role_permissions x WHERE x.role_id = rp.role_id
                          AND x.permission_id = (SELECT id FROM permissions WHERE name = 'pos:assign_salesperson'))
    """))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE name IN "
                       "('pos:assign_salesperson', 'orders:backdate', 'quality:release'))"))
    op.execute(sa.text("DELETE FROM permissions WHERE name IN ('pos:assign_salesperson', 'orders:backdate', 'quality:release')"))
