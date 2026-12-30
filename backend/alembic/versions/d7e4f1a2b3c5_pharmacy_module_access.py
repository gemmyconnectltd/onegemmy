"""Add Pharmacy to the platform module catalogue and employee access matrix.

Pharmacy currently has a frontend workspace only. This migration adds the durable
module and permission identifiers now so Super Admin can enable the workspace for
individual employees through the existing disabled_modules flow. No existing
employee is disabled and no pharmacy data is created.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d7e4f1a2b3c5"
down_revision: str | None = "c4e8b2d6f1a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO feature_flags (id, key, name, module, description, default_enabled, is_active)
        SELECT gen_random_uuid(), 'pharmacy', 'Pharmacy', 'pharmacy',
               'Pharmacy operations, insurance management and future dispensing workflows', true, true
        WHERE NOT EXISTS (SELECT 1 FROM feature_flags WHERE key = 'pharmacy')
    """))
    op.execute(sa.text("""
        INSERT INTO permissions (id, name, resource, action, description, created_at, updated_at)
        SELECT gen_random_uuid(), 'pharmacy:' || action, 'pharmacy', action,
               'Can ' || action || ' pharmacy', now(), now()
        FROM unnest(ARRAY['create', 'read', 'update', 'delete', 'approve']) AS actions(action)
        WHERE NOT EXISTS (
            SELECT 1 FROM permissions p WHERE p.name = 'pharmacy:' || action
        )
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM role_permissions
        WHERE permission_id IN (SELECT id FROM permissions WHERE resource = 'pharmacy')
    """))
    op.execute(sa.text("DELETE FROM permissions WHERE resource = 'pharmacy'"))
    op.execute(sa.text("DELETE FROM feature_flags WHERE key = 'pharmacy'"))
