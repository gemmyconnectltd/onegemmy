"""Insurance: optional plans, coverage rules, claim lines, returns and undoing an insurer's payment

Revision ID: f3a9d6c2e8b4
Revises: c7e1a3f5b9d2

Adds insurance_plans (an insurer's products, optional), insurance_rules (another share for a product, a category or everything) and
insurance_claim_items (what each side pays per sale line). A card may name its plan, a start date and a type; an insurer may have a
limit per sale. A sale remembers the card it is charged to (sales_orders.insurance_card_id, filled in from existing claims) and a
return keeps the insurer's part of the refund, which is never paid out to the patient. Insurers' payments can be undone. Existing
insurers, cards, claims and payments keep working unchanged.
Rollback: `alembic downgrade c7e1a3f5b9d2` drops these tables and columns.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "f3a9d6c2e8b4"
down_revision: str | None = "c7e1a3f5b9d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
MONEY = sa.Numeric(14, 2)


def _base() -> list:
    return [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    ]


def _terms() -> list:
    return [
        sa.Column("coverage_percent", sa.Numeric(7, 4), nullable=False),
        sa.Column("maximum_amount", MONEY),
        sa.Column("valid_from", sa.Date),
        sa.Column("valid_until", sa.Date),
        sa.Column("notes", sa.Text),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
    ]


def upgrade() -> None:
    op.add_column("insurance_providers", sa.Column("maximum_amount", MONEY))
    op.add_column("insurance_providers", sa.Column("contact_name", sa.String(150)))

    op.create_table(
        "insurance_plans", *_base(),
        sa.Column("provider_id", UUID, sa.ForeignKey("insurance_providers.id", ondelete="RESTRICT"), nullable=False, index=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("code", sa.String(50)),
        *_terms(),
        sa.UniqueConstraint("tenant_id", "provider_id", "name", name="uq_insurance_plans_name"),
        sa.CheckConstraint("coverage_percent BETWEEN 0 AND 100", name="ck_insurance_plans_percent"),
        sa.CheckConstraint("maximum_amount >= 0", name="ck_insurance_plans_maximum"),
    )
    op.create_table(
        "insurance_rules", *_base(),
        sa.Column("provider_id", UUID, sa.ForeignKey("insurance_providers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan_id", UUID, sa.ForeignKey("insurance_plans.id", ondelete="CASCADE"), index=True),
        sa.Column("product_id", UUID, sa.ForeignKey("inventory_products.id", ondelete="CASCADE"), index=True),
        sa.Column("category_id", UUID, sa.ForeignKey("inventory_categories.id", ondelete="CASCADE"), index=True),
        *_terms(),
        sa.CheckConstraint("product_id IS NULL OR category_id IS NULL", name="ck_insurance_rules_one_scope"),
        sa.CheckConstraint("coverage_percent BETWEEN 0 AND 100", name="ck_insurance_rules_percent"),
        sa.CheckConstraint("maximum_amount >= 0", name="ck_insurance_rules_maximum"),
    )
    op.create_index("ix_insurance_rules_provider", "insurance_rules", ["tenant_id", "provider_id"])

    op.add_column("insurance_cards", sa.Column("plan_id", UUID, sa.ForeignKey("insurance_plans.id", name="fk_insurance_cards_plan", ondelete="RESTRICT")))
    op.create_index("ix_insurance_cards_plan_id", "insurance_cards", ["plan_id"])
    op.add_column("insurance_cards", sa.Column("insurance_type", sa.String(20)))
    op.add_column("insurance_cards", sa.Column("valid_from", sa.Date))
    op.add_column("insurance_cards", sa.Column("notes", sa.Text))
    op.add_column("insurance_cards", sa.Column("is_primary", sa.Boolean, nullable=False, server_default=sa.false()))

    op.add_column("insurance_claims", sa.Column("plan_id", UUID, sa.ForeignKey("insurance_plans.id", name="fk_insurance_claims_plan", ondelete="SET NULL")))
    op.add_column("insurance_claims", sa.Column("returned_amount", MONEY, nullable=False, server_default="0"))
    op.create_table(
        "insurance_claim_items",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("claim_id", UUID, sa.ForeignKey("insurance_claims.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("order_item_id", UUID, sa.ForeignKey("sales_order_items.id", ondelete="SET NULL"), index=True),
        sa.Column("product_name", sa.String(255), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("coverage_percent", sa.Numeric(7, 4), nullable=False),
        sa.Column("insurer_amount", MONEY, nullable=False),
        sa.Column("patient_amount", MONEY, nullable=False),
    )

    op.add_column("insurance_remittances", sa.Column("reversed_at", sa.DateTime(timezone=True)))
    op.add_column("insurance_remittances", sa.Column("reversed_by", UUID, sa.ForeignKey("users.id", name="fk_insurance_remittances_reversed_by", ondelete="SET NULL")))
    op.add_column("insurance_remittances", sa.Column("reversal_reason", sa.Text))

    op.add_column("sales_orders", sa.Column("insurance_card_id", UUID, sa.ForeignKey("insurance_cards.id", name="fk_sales_orders_insurance_card", ondelete="SET NULL")))
    op.execute(sa.text("UPDATE sales_orders o SET insurance_card_id = c.card_id FROM insurance_claims c WHERE c.order_id = o.id AND c.card_id IS NOT NULL"))
    op.create_index("ix_sales_orders_insurance_card", "sales_orders", ["insurance_card_id"], postgresql_where=sa.text("insurance_card_id IS NOT NULL"))
    op.add_column("sales_returns", sa.Column("insurance_refund_amount", MONEY, nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("sales_returns", "insurance_refund_amount")
    op.drop_column("sales_orders", "insurance_card_id")
    for column in ("reversal_reason", "reversed_by", "reversed_at"):
        op.drop_column("insurance_remittances", column)
    op.drop_table("insurance_claim_items")
    for column in ("returned_amount", "plan_id"):
        op.drop_column("insurance_claims", column)
    for column in ("is_primary", "notes", "valid_from", "insurance_type", "plan_id"):
        op.drop_column("insurance_cards", column)
    op.drop_table("insurance_rules")
    op.drop_table("insurance_plans")
    for column in ("contact_name", "maximum_amount"):
        op.drop_column("insurance_providers", column)
