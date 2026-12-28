"""Feature descriptions say what each module does for the business; plan cards show them and admins edit them

Revision ID: d5f1a3c7e9b2
Revises: c4e8b2d6f1a7

Data only: rewrites the seeded description of each top-level feature (feature_flags.description) as a customer benefit, for
example "Product catalog, stock levels, transfers and reordering" becomes "Always know what's in stock and what to reorder".
A description an administrator has already changed is left alone (only the exact seeded text is replaced). No schema change.
Rollback: `alembic downgrade c4e8b2d6f1a7` puts the seeded text back wherever the benefit text is still unchanged.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d5f1a3c7e9b2"
down_revision: str | None = "c4e8b2d6f1a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# key: (seeded description, benefit)
CHANGES: dict[str, tuple[str, str]] = {
    "sales": ("Sales orders, quotations, invoices, returns and customers", "Sell, quote and invoice in a few taps"),
    "pos": ("Tills, receipts, split payments and held sales", "Serve customers fast at the till, with receipts"),
    "inventory": ("Product catalog, stock levels, transfers and reordering", "Always know what’s in stock and what to reorder"),
    "reports": ("Overview, daily branch report, team performance, sales, finance, stock, purchases and customer reports",
                "See how your business is doing, every day"),
    "discounts": ("Discount rules, promotions, coupons and approvals", "Run promotions while keeping control of your prices"),
    "crm": ("Customer management, loyalty and follow-ups", "Know your customers and bring them back"),
    "procurement": ("Purchase orders, suppliers and receivings", "Order from suppliers and track every delivery"),
    "accounting": ("Transactions, invoices, expenses and reports", "Know your profit and keep clean books"),
    "tax": ("Tax profile, rules, tax ledger, periods, returns, payments, reconciliation and tax reports",
            "Be ready for tax time, with VAT worked out for you"),
    "hr": ("Employees, attendance and payroll", "Manage staff, attendance and payroll in one place"),
    "manufacturing": ("BOMs, work orders and production", "Know what each product costs you to make"),
    "services": ("Appointment-based and walk-in service operations — catalog, staff assignment, commissions",
                 "Run your services and pay staff commissions right"),
    "appointments": ("Scheduled bookings with check-in, staff assignment and calendar", "Take bookings and keep your calendar organised"),
    "queue": ("Fast walk-in intake for service businesses without a booking", "Serve walk-in customers in order, without the rush"),
    "repairs": ("Repair jobs, parts used and customer hand-over", "Track every repair from drop-off to pick-up"),
}

SET = sa.text("UPDATE feature_flags SET description = :new WHERE key = :key AND description = :old")


def upgrade() -> None:
    for key, (seeded, benefit) in CHANGES.items():
        op.get_bind().execute(SET, {"key": key, "old": seeded, "new": benefit})


def downgrade() -> None:
    for key, (seeded, benefit) in CHANGES.items():
        op.get_bind().execute(SET, {"key": key, "old": benefit, "new": seeded})
