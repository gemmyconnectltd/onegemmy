"""Tax Management becomes a module of its own

Revision ID: c3d7e1f9a4b2
Revises: b9e4d7a2f6c8

Tax Management shipped inside Accounting. It gets its own flag so Pesaa can sell it, switch it on or restrict it per business
from Super Admin, and a business administrator can turn it off. Nobody loses anything: a business Pesaa restricted from
Accounting, or whose administrator switched Accounting off, gets the same for Tax Management. Plan prices are frozen history and
are not edited: plans made before this change are read as covering Tax Management wherever they cover Accounting
(see SPLIT_FROM_ACCOUNTING). Switching it off hides the Tax Management screens only; sales, purchases, expenses and payroll keep
recording their VAT and the tax ledger keeps reading journals, so nothing is missing when it is switched back on.
Rollback: `alembic downgrade b9e4d7a2f6c8`.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'c3d7e1f9a4b2'
down_revision: str | None = 'b9e4d7a2f6c8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO feature_flags (id, key, name, module, description, default_enabled, is_active)
        SELECT gen_random_uuid(), 'tax', 'Tax Management', 'tax',
               'Tax profile, rules, tax ledger, periods, returns, payments, reconciliation and tax reports', true, true
        WHERE NOT EXISTS (SELECT 1 FROM feature_flags f WHERE f.key = 'tax')
    """))
    op.execute(sa.text("""
        UPDATE tenants SET features = features || jsonb_build_object('tax', features->'accounting')
        WHERE jsonb_exists(features, 'accounting') AND NOT jsonb_exists(features, 'tax')
    """))
    op.execute(sa.text("""
        UPDATE tenants SET module_activation = module_activation || jsonb_build_object('tax', module_activation->'accounting')
        WHERE jsonb_exists(module_activation, 'accounting') AND NOT jsonb_exists(module_activation, 'tax')
    """))


def downgrade() -> None:
    op.execute(sa.text("UPDATE tenants SET features = features - 'tax', module_activation = module_activation - 'tax'"))
    op.execute(sa.text("DELETE FROM feature_flags WHERE key = 'tax'"))
