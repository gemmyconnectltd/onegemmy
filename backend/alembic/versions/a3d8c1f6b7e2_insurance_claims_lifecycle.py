"""Pharmacy insurance: one membership record per card, claims that follow the money, Pharmacy as an opt-in module.

- Customers' insurance card, type and plan move into pharmacy_insurance_patient_coverages (the one membership record) and
  leave sales_customers: insurance is optional, most pharmacy customers have none and pay 100%.
- A sale remembers the membership it uses; a claim keeps what was approved, returned and paid, and how.
- A return keeps the insurer's share of the refund, which is never paid out to the patient.
- Pharmacy is switched on by the business. Businesses that already use it (insurance data) or were given it explicitly keep it on.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a3d8c1f6b7e2"
down_revision: str | None = "f9a7c6d5e4b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COVERAGES = "pharmacy_insurance_patient_coverages"
CLAIMS = "pharmacy_insurance_claims"


def upgrade() -> None:
    # ── Memberships: the one place a customer's insurance is kept ──
    op.add_column(COVERAGES, sa.Column("insurance_type", sa.String(length=50), nullable=True))
    # A card already recorded as a membership of the same customer only fills in its type.
    op.execute(sa.text(f"""
        UPDATE {COVERAGES} c SET insurance_type = k.pharmacy_insurance_type
        FROM sales_customers k
        WHERE k.id = c.customer_id AND k.tenant_id = c.tenant_id AND c.insurance_type IS NULL
          AND k.pharmacy_insurance_plan_id = c.plan_id AND k.pharmacy_insurance_card_number = c.member_number
    """))
    # The same card on two customers can only be one membership: the oldest customer gets it, the others keep the number in their notes.
    op.execute(sa.text(f"""
        INSERT INTO {COVERAGES} (id, tenant_id, customer_id, plan_id, member_number, insurance_type, relationship_to_member,
                                 is_primary, is_active, notes, created_at, updated_at)
        SELECT gen_random_uuid(), x.tenant_id, x.id, x.pharmacy_insurance_plan_id,
               CASE WHEN x.n = 1 THEN x.card ELSE left(x.card, 60) || '-' || left(x.id::text, 8) END,
               x.pharmacy_insurance_type, 'self',
               NOT EXISTS (SELECT 1 FROM {COVERAGES} p WHERE p.customer_id = x.id AND p.is_primary),
               x.n = 1,
               CASE WHEN x.n = 1 THEN NULL ELSE 'Card ' || x.card || ' is also recorded for another customer. Check it, then activate this membership.' END,
               now(), now()
        FROM (
            SELECT k.*, btrim(k.pharmacy_insurance_card_number) AS card,
                   row_number() OVER (PARTITION BY k.tenant_id, k.pharmacy_insurance_plan_id, btrim(k.pharmacy_insurance_card_number)
                                      ORDER BY k.created_at, k.id)
                   + (SELECT count(*) FROM {COVERAGES} c WHERE c.tenant_id = k.tenant_id AND c.plan_id = k.pharmacy_insurance_plan_id
                                                       AND c.member_number = btrim(k.pharmacy_insurance_card_number)) AS n
            FROM sales_customers k
            WHERE k.pharmacy_insurance_plan_id IS NOT NULL AND btrim(coalesce(k.pharmacy_insurance_card_number, '')) <> ''
              AND NOT EXISTS (SELECT 1 FROM {COVERAGES} c WHERE c.customer_id = k.id AND c.plan_id = k.pharmacy_insurance_plan_id
                                                          AND c.member_number = btrim(k.pharmacy_insurance_card_number))
        ) x
    """))
    op.drop_index("ix_sales_customers_tenant_pharmacy_plan", table_name="sales_customers")
    op.drop_index("ix_sales_customers_tenant_pharmacy_card", table_name="sales_customers")
    op.drop_constraint("fk_sales_customers_pharmacy_insurance_plan", "sales_customers", type_="foreignkey")
    for column in ("pharmacy_insurance_plan_id", "pharmacy_insurance_type", "pharmacy_insurance_card_number"):
        op.drop_column("sales_customers", column)

    # ── The sale remembers which membership it uses ──
    op.add_column("sales_orders", sa.Column("insurance_coverage_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_sales_orders_insurance_coverage", "sales_orders", COVERAGES, ["insurance_coverage_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_sales_orders_insurance_coverage", "sales_orders", ["insurance_coverage_id"],
                    postgresql_where=sa.text("insurance_coverage_id IS NOT NULL"))
    op.add_column("sales_returns", sa.Column("insurance_refund_amount", sa.Numeric(14, 2), nullable=False, server_default="0"))

    # ── Claims: what the insurer accepted, what was returned, what was paid and how ──
    op.add_column(CLAIMS, sa.Column("approved_amount", sa.Numeric(14, 2), nullable=True))
    op.add_column(CLAIMS, sa.Column("returned_amount", sa.Numeric(14, 2), nullable=False, server_default="0"))
    op.add_column(CLAIMS, sa.Column("paid_amount", sa.Numeric(14, 2), nullable=True))
    op.add_column(CLAIMS, sa.Column("paid_on", sa.Date(), nullable=True))
    op.add_column(CLAIMS, sa.Column("payment_method", sa.String(length=20), nullable=True))
    op.add_column(CLAIMS, sa.Column("payment_reference", sa.String(length=100), nullable=True))
    op.add_column(CLAIMS, sa.Column("payment_transaction_id", sa.UUID(), nullable=True))
    op.add_column(CLAIMS, sa.Column("order_payment_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_pharmacy_claims_payment_transaction", CLAIMS, "accounting_transactions", ["payment_transaction_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_pharmacy_claims_order_payment", CLAIMS, "sales_order_payments", ["order_payment_id"], ["id"], ondelete="SET NULL")

    # A corrected sale replaces its lines: a claim line keeps its own copy of what was sold instead of blocking the correction.
    op.drop_constraint("pharmacy_insurance_claim_items_order_item_id_fkey", "pharmacy_insurance_claim_items", type_="foreignkey")
    op.alter_column("pharmacy_insurance_claim_items", "order_item_id", nullable=True)
    op.create_foreign_key("pharmacy_insurance_claim_items_order_item_id_fkey", "pharmacy_insurance_claim_items", "sales_order_items",
                          ["order_item_id"], ["id"], ondelete="SET NULL")

    # ── Pharmacy is opt-in: on only where the business chose it, was given it, or already uses it ──
    op.execute(sa.text("""
        UPDATE tenants SET module_activation = coalesce(module_activation, '{}'::jsonb) || '{"pharmacy": true}'::jsonb
        WHERE NOT (coalesce(module_activation, '{}'::jsonb) ? 'pharmacy')
          AND (features ->> 'pharmacy' = 'true' OR id IN (SELECT tenant_id FROM pharmacy_insurance_providers))
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        UPDATE tenants SET module_activation = module_activation - 'pharmacy' WHERE module_activation ->> 'pharmacy' = 'true'
    """))
    op.execute(sa.text("DELETE FROM pharmacy_insurance_claim_items WHERE order_item_id IS NULL"))
    op.drop_constraint("pharmacy_insurance_claim_items_order_item_id_fkey", "pharmacy_insurance_claim_items", type_="foreignkey")
    op.alter_column("pharmacy_insurance_claim_items", "order_item_id", nullable=False)
    op.create_foreign_key("pharmacy_insurance_claim_items_order_item_id_fkey", "pharmacy_insurance_claim_items", "sales_order_items",
                          ["order_item_id"], ["id"], ondelete="RESTRICT")
    op.drop_constraint("fk_pharmacy_claims_order_payment", CLAIMS, type_="foreignkey")
    op.drop_constraint("fk_pharmacy_claims_payment_transaction", CLAIMS, type_="foreignkey")
    for column in ("order_payment_id", "payment_transaction_id", "payment_reference", "payment_method", "paid_on", "paid_amount",
                   "returned_amount", "approved_amount"):
        op.drop_column(CLAIMS, column)
    op.drop_column("sales_returns", "insurance_refund_amount")
    op.drop_index("ix_sales_orders_insurance_coverage", table_name="sales_orders")
    op.drop_constraint("fk_sales_orders_insurance_coverage", "sales_orders", type_="foreignkey")
    op.drop_column("sales_orders", "insurance_coverage_id")
    op.add_column("sales_customers", sa.Column("pharmacy_insurance_card_number", sa.String(length=100), nullable=True))
    op.add_column("sales_customers", sa.Column("pharmacy_insurance_type", sa.String(length=50), nullable=True))
    op.add_column("sales_customers", sa.Column("pharmacy_insurance_plan_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_sales_customers_pharmacy_insurance_plan", "sales_customers", "pharmacy_insurance_plans",
                          ["pharmacy_insurance_plan_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_sales_customers_tenant_pharmacy_card", "sales_customers", ["tenant_id", "pharmacy_insurance_card_number"])
    op.create_index("ix_sales_customers_tenant_pharmacy_plan", "sales_customers", ["tenant_id", "pharmacy_insurance_plan_id"])
    op.execute(sa.text(f"""
        UPDATE sales_customers k SET pharmacy_insurance_card_number = c.member_number, pharmacy_insurance_type = c.insurance_type,
                                     pharmacy_insurance_plan_id = c.plan_id
        FROM (SELECT DISTINCT ON (customer_id) * FROM {COVERAGES} WHERE is_active ORDER BY customer_id, is_primary DESC, created_at) c
        WHERE c.customer_id = k.id
    """))
    op.drop_column(COVERAGES, "insurance_type")
