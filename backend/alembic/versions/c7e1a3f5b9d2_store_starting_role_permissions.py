"""Store the everyday permissions on every business role so Team & Access shows exactly what people can do.

Until now every business user silently had view and edit on operational records and the selling actions at the till,
without these appearing on their role. They are now written onto each existing role (nobody loses anything) and the
hidden grant is gone, so ticking or unticking in Team & Access is the whole truth. Only rows are added; no schema change.

Revision ID: c7e1a3f5b9d2
Revises: b4d6f8a1c3e5
Create Date: 2026-12-29
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c7e1a3f5b9d2"
down_revision: str | None = "b4d6f8a1c3e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copy of app.core.permission_policy.BASELINE_PERMISSIONS as of this migration.
_OPERATIONAL = (
    "items", "warehouses", "stock", "orders", "pricing", "returns", "invoices", "pos",
    "chart_of_accounts", "journal_entries", "accounts_payable", "accounts_receivable",
    "banking", "fixed_assets", "budgeting", "expenses", "tax", "employees", "organization",
    "departments", "recruitment", "attendance", "leave", "payroll", "performance", "vendors", "requisitions",
    "rfq", "purchase_orders", "goods_receipt", "contracts", "leads", "accounts", "contacts",
    "opportunities", "activities", "campaigns", "tickets", "bom", "routing", "mrp", "hospitality",
    "work_orders", "shop_floor", "quality", "costing", "services", "appointments", "queue",
    "service_commissions", "insurance",
)
STARTING = sorted(
    {f"{r}:{a}" for r in _OPERATIONAL for a in ("read", "update")}
    | {f"{r}:read" for r in (*_OPERATIONAL, "discounts", "reports")}
    | {"pos:create", "orders:create", "contacts:create", "contacts:update", "credit:create", "discounts:apply",
       "returns:create", "insurance:create", "hospitality:create"}
)


def upgrade() -> None:
    op.get_bind().execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
        WHERE r.tenant_id IS NOT NULL AND p.name = ANY(:names)
        ON CONFLICT DO NOTHING
    """), {"names": STARTING})


def downgrade() -> None:
    # The added ticks can't be told apart from ones an administrator set, so they are left in place.
    pass
