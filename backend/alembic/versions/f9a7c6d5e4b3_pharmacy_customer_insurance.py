"""Add pharmacy-only insurance fields to customer records."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f9a7c6d5e4b3"
down_revision: str | None = "e8f5a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sales_customers",
        sa.Column("pharmacy_insurance_card_number", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "sales_customers",
        sa.Column("pharmacy_insurance_type", sa.String(length=50), nullable=True),
    )
    op.add_column(
        "sales_customers",
        sa.Column("pharmacy_insurance_plan_id", sa.UUID(), nullable=True),
    )
    op.create_foreign_key(
        "fk_sales_customers_pharmacy_insurance_plan",
        "sales_customers",
        "pharmacy_insurance_plans",
        ["pharmacy_insurance_plan_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_sales_customers_tenant_pharmacy_card",
        "sales_customers",
        ["tenant_id", "pharmacy_insurance_card_number"],
    )
    op.create_index(
        "ix_sales_customers_tenant_pharmacy_plan",
        "sales_customers",
        ["tenant_id", "pharmacy_insurance_plan_id"],
    )
    # Pharmacy is employee opt-in. Existing non-owner employees start disabled;
    # the business administrator can explicitly enable it in Team & Access.
    op.execute(sa.text("""
        UPDATE users
        SET disabled_modules = CASE
            WHEN disabled_modules IS NULL THEN '["pharmacy"]'::jsonb
            WHEN NOT (disabled_modules ? 'pharmacy') THEN disabled_modules || '["pharmacy"]'::jsonb
            ELSE disabled_modules
        END
        WHERE tenant_id IS NOT NULL AND is_superuser = false
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        UPDATE users
        SET disabled_modules = disabled_modules - 'pharmacy'
        WHERE tenant_id IS NOT NULL AND is_superuser = false AND disabled_modules ? 'pharmacy'
    """))
    op.drop_index("ix_sales_customers_tenant_pharmacy_plan", table_name="sales_customers")
    op.drop_index("ix_sales_customers_tenant_pharmacy_card", table_name="sales_customers")
    op.drop_constraint("fk_sales_customers_pharmacy_insurance_plan", "sales_customers", type_="foreignkey")
    op.drop_column("sales_customers", "pharmacy_insurance_plan_id")
    op.drop_column("sales_customers", "pharmacy_insurance_type")
    op.drop_column("sales_customers", "pharmacy_insurance_card_number")
