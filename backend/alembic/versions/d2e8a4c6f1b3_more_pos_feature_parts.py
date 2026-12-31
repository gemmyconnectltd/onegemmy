"""Point of Sale: the rest of the till as parts (split payment, paying later, till tools, cashier controls)

Revision ID: d2e8a4c6f1b3
Revises: f3a9d6c2e8b4

So every part of the till can be switched per industry or per business. Additive: thirteen rows, switched on, only where
the POS module exists; no business loses anything until Pesaa switches a part off. Rollback: `alembic downgrade f3a9d6c2e8b4`
(also removes any restriction on these parts, by the foreign key).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d2e8a4c6f1b3"
down_revision: str | None = "f3a9d6c2e8b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# key, module, parent, level, name, description, sort — a frozen copy of the matching rows in feature_tree.TREE
ROWS = [
    ("pos.split", "pos", "pos.payments", "feature", "Split payment", "Take one sale in several payment methods", 14),
    ("pos.paying_later", "pos", None, "submodule", "Paying later", "Sales the customer settles later", 30),
    ("pos.credit", "pos", "pos.paying_later", "feature", "On credit", "Sell now; the customer pays all of it later", 31),
    ("pos.partial", "pos", "pos.paying_later", "feature", "Partial payment", "Take part of the total now and the rest later", 32),
    ("pos.till_tools", "pos", None, "submodule", "Till tools", "Holding, quoting and returns at the till", 40),
    ("pos.hold", "pos", "pos.till_tools", "feature", "Hold sales", "Park a sale and pick it up again later", 41),
    ("pos.quotes", "pos", "pos.till_tools", "feature", "Quotations", "Give the customer a quotation from the cart", 42),
    ("pos.returns", "pos", "pos.till_tools", "feature", "Returns", "Take goods back at the till", 43),
    ("pos.cashier", "pos", None, "submodule", "Cashier controls", "What the cashier may change on a sale", 50),
    ("pos.price_change", "pos", "pos.cashier", "feature", "Change the price", "Type a different unit price on a line", 51),
    ("pos.backdate", "pos", "pos.cashier", "feature", "Sale date", "Record a sale for an earlier date and time", 52),
    ("pos.new_customer", "pos", "pos.cashier", "feature", "Add a customer", "Create a new customer at the till", 53),
    ("pos.notes", "pos", "pos.cashier", "feature", "Sale notes", "Add a note to the sale", 54),
]


def upgrade() -> None:
    insert = sa.text("""
        INSERT INTO module_features (id, key, module_key, parent_key, level, name, description, sort_order, is_active)
        SELECT gen_random_uuid(), :key, :module, :parent, :level, :name, :description, :sort, true
        WHERE EXISTS (SELECT 1 FROM feature_flags f WHERE f.key = :module)
          AND NOT EXISTS (SELECT 1 FROM module_features m WHERE m.key = :key)
    """)
    for key, module, parent, level, name, description, sort in ROWS:
        op.execute(insert.bindparams(key=key, module=module, parent=parent, level=level, name=name, description=description, sort=sort))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM module_features WHERE key IN :keys").bindparams(sa.bindparam("keys", tuple(r[0] for r in ROWS), expanding=True)))
