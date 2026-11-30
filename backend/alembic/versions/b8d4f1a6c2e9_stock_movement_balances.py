"""Stock audit trail: every stock movement records the quantity before and after it

Revision ID: b8d4f1a6c2e9
Revises: a7c3e9f2b5d8

Adds inventory_stock_movements.balance_before / balance_after: what that warehouse held of the item just before the movement and
just after it. With the movement's user_id and created_at (already recorded) this is the full trail of every adjustment, count,
sale, receipt and transfer: previous quantity, updated quantity, who, date and time.
1. Existing movements are filled in from the ledger itself, in the order they were recorded (running balance per warehouse and item).
   The append-only guard is switched off only for that one statement, in the same transaction.
2. A BEFORE INSERT trigger sets both on every new movement, whichever code path writes it.
Rollback drops the trigger, its function and the two columns. No movement's quantity is changed.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b8d4f1a6c2e9"
down_revision: str | None = "a7c3e9f2b5d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The order movements were written in. Several movements of one request share created_at (the transaction's time), so time
    # alone can't order them; existing rows are numbered in their stored order when the column is added.
    op.execute("ALTER TABLE inventory_stock_movements ADD COLUMN seq BIGINT GENERATED ALWAYS AS IDENTITY")
    op.create_index("ix_stock_movements_seq", "inventory_stock_movements", ["seq"])
    op.add_column("inventory_stock_movements", sa.Column("balance_before", sa.Numeric(14, 3), nullable=True))
    op.add_column("inventory_stock_movements", sa.Column("balance_after", sa.Numeric(14, 3), nullable=True))
    # The ledger is append-only (trigger inventory_stock_movements_no_change). This one-off fill writes only the two new columns, inside
    # this migration's transaction, and the guard is back on before the transaction ends.
    op.execute("ALTER TABLE inventory_stock_movements DISABLE TRIGGER inventory_stock_movements_no_change")
    op.execute("""
        UPDATE inventory_stock_movements m SET balance_after = r.running, balance_before = r.running - m.quantity
        FROM (
            SELECT id, SUM(quantity) OVER (PARTITION BY tenant_id, warehouse_id, product_id, variant_id
                                           ORDER BY created_at, seq ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running
            FROM inventory_stock_movements
        ) r
        WHERE r.id = m.id
    """)
    op.execute("ALTER TABLE inventory_stock_movements ENABLE TRIGGER inventory_stock_movements_no_change")
    op.execute("""
        CREATE OR REPLACE FUNCTION inventory_stock_movements_balances() RETURNS trigger AS $$
        BEGIN
            SELECT COALESCE(SUM(quantity), 0) INTO NEW.balance_before
            FROM inventory_stock_movements
            WHERE tenant_id = NEW.tenant_id AND warehouse_id = NEW.warehouse_id AND product_id = NEW.product_id
              AND variant_id IS NOT DISTINCT FROM NEW.variant_id;
            NEW.balance_after := NEW.balance_before + NEW.quantity;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER inventory_stock_movements_balances BEFORE INSERT ON inventory_stock_movements
        FOR EACH ROW EXECUTE FUNCTION inventory_stock_movements_balances()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS inventory_stock_movements_balances ON inventory_stock_movements")
    op.execute("DROP FUNCTION IF EXISTS inventory_stock_movements_balances()")
    op.drop_column("inventory_stock_movements", "balance_after")
    op.drop_column("inventory_stock_movements", "balance_before")
    op.drop_index("ix_stock_movements_seq", table_name="inventory_stock_movements")
    op.drop_column("inventory_stock_movements", "seq")
