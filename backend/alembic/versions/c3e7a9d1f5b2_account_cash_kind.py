"""accounting_accounts.cash_kind: each cash-type account is cash in hand, mobile money or bank

Revision ID: c3e7a9d1f5b2
Revises: b8d4f1a6c2e9
"""
import sqlalchemy as sa

from alembic import op

revision = "c3e7a9d1f5b2"
down_revision = "b8d4f1a6c2e9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("accounting_accounts", sa.Column("cash_kind", sa.String(20), nullable=True))
    op.create_check_constraint("ck_accounting_accounts_cash_kind", "accounting_accounts",
                               "cash_kind IS NULL OR cash_kind IN ('cash_in_hand', 'mobile_money', 'bank')")
    # Existing cash-type accounts (Assets 10xx) get the kind they were already counted as (service/cash_kinds.py):
    # a mobile-money name or 102x -> mobile money; 101x or a bank name -> bank; the rest (the tills and safe, 100x) -> cash in hand.
    op.execute("""
        UPDATE accounting_accounts SET cash_kind = CASE
            WHEN code LIKE '102%' OR lower(name) LIKE '%momo%' OR lower(name) LIKE '%mtn%' OR lower(name) LIKE '%airtel%'
                 OR lower(name) LIKE '%mobile%' THEN 'mobile_money'
            WHEN code LIKE '101%' OR lower(name) LIKE '%bank%' THEN 'bank'
            ELSE 'cash_in_hand' END
        WHERE type = 'Assets' AND code LIKE '10%' AND cash_kind IS NULL
    """)


def downgrade() -> None:
    op.drop_constraint("ck_accounting_accounts_cash_kind", "accounting_accounts", type_="check")
    op.drop_column("accounting_accounts", "cash_kind")
