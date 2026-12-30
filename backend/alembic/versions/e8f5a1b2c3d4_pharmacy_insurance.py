"""Add pharmacy insurance configuration and claim tables."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e8f5a1b2c3d4"
down_revision: str | None = "d7e4f1a2b3c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pharmacy_insurance_providers",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("contact_name", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_pharmacy_insurance_providers_tenant_code", "pharmacy_insurance_providers", ["tenant_id", "code"], unique=True)
    op.create_index("ix_pharmacy_insurance_providers_tenant_name", "pharmacy_insurance_providers", ["tenant_id", "name"])
    op.create_index("ix_pharmacy_insurance_providers_tenant_active", "pharmacy_insurance_providers", ["tenant_id", "is_active"])

    op.create_table(
        "pharmacy_insurance_plans",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("provider_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("default_insurer_percent", sa.Numeric(precision=7, scale=4), nullable=False),
        sa.Column("maximum_insurer_amount", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("default_insurer_percent >= 0 AND default_insurer_percent <= 100", name="ck_pharmacy_insurance_plans_insurer_percent"),
        sa.CheckConstraint("maximum_insurer_amount IS NULL OR maximum_insurer_amount >= 0", name="ck_pharmacy_insurance_plans_maximum_amount"),
        sa.ForeignKeyConstraint(["provider_id"], ["pharmacy_insurance_providers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_pharmacy_insurance_plans_tenant_code", "pharmacy_insurance_plans", ["tenant_id", "code"], unique=True)
    op.create_index("ix_pharmacy_insurance_plans_tenant_provider", "pharmacy_insurance_plans", ["tenant_id", "provider_id"])
    op.create_index("ix_pharmacy_insurance_plans_tenant_active", "pharmacy_insurance_plans", ["tenant_id", "is_active"])

    op.create_table(
        "pharmacy_insurance_patient_coverages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("plan_id", sa.UUID(), nullable=False),
        sa.Column("member_number", sa.String(length=100), nullable=False),
        sa.Column("policy_number", sa.String(length=100), nullable=True),
        sa.Column("relationship_to_member", sa.String(length=30), server_default="self", nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["sales_customers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["plan_id"], ["pharmacy_insurance_plans.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_pharmacy_insurance_patient_coverages_tenant_member", "pharmacy_insurance_patient_coverages", ["tenant_id", "plan_id", "member_number"], unique=True)
    op.create_index("ix_pharmacy_insurance_patient_coverages_tenant_customer", "pharmacy_insurance_patient_coverages", ["tenant_id", "customer_id"])
    op.create_index("ix_pharmacy_insurance_patient_coverages_tenant_active", "pharmacy_insurance_patient_coverages", ["tenant_id", "is_active"])

    op.create_table(
        "pharmacy_insurance_coverage_rules",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("plan_id", sa.UUID(), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=True),
        sa.Column("category_id", sa.UUID(), nullable=True),
        sa.Column("insurer_percent", sa.Numeric(precision=7, scale=4), nullable=False),
        sa.Column("maximum_insurer_amount", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("(product_id IS NULL) OR (category_id IS NULL)", name="ck_pharmacy_insurance_rules_one_scope"),
        sa.CheckConstraint("insurer_percent >= 0 AND insurer_percent <= 100", name="ck_pharmacy_insurance_rules_insurer_percent"),
        sa.CheckConstraint("maximum_insurer_amount IS NULL OR maximum_insurer_amount >= 0", name="ck_pharmacy_insurance_rules_maximum_amount"),
        sa.ForeignKeyConstraint(["category_id"], ["inventory_categories.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["pharmacy_insurance_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["inventory_products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pharmacy_insurance_rules_tenant_plan", "pharmacy_insurance_coverage_rules", ["tenant_id", "plan_id"])
    op.create_index("ix_pharmacy_insurance_rules_tenant_product", "pharmacy_insurance_coverage_rules", ["tenant_id", "product_id"])
    op.create_index("ix_pharmacy_insurance_rules_tenant_category", "pharmacy_insurance_coverage_rules", ["tenant_id", "category_id"])
    op.create_index("ix_pharmacy_insurance_rules_tenant_active", "pharmacy_insurance_coverage_rules", ["tenant_id", "is_active"])

    op.create_table(
        "pharmacy_insurance_claims",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=False),
        sa.Column("patient_coverage_id", sa.UUID(), nullable=False),
        sa.Column("claim_number", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=25), server_default="draft", nullable=False),
        sa.Column("gross_amount", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False),
        sa.Column("eligible_amount", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False),
        sa.Column("insurer_amount", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False),
        sa.Column("patient_amount", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["sales_orders.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["patient_coverage_id"], ["pharmacy_insurance_patient_coverages.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_pharmacy_insurance_claims_tenant_number", "pharmacy_insurance_claims", ["tenant_id", "claim_number"], unique=True)
    op.create_index("uq_pharmacy_insurance_claims_tenant_order", "pharmacy_insurance_claims", ["tenant_id", "order_id"], unique=True)
    op.create_index("ix_pharmacy_insurance_claims_tenant_status", "pharmacy_insurance_claims", ["tenant_id", "status"])
    op.create_index("ix_pharmacy_insurance_claims_tenant_created", "pharmacy_insurance_claims", ["tenant_id", "created_at"])

    op.create_table(
        "pharmacy_insurance_claim_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("claim_id", sa.UUID(), nullable=False),
        sa.Column("order_item_id", sa.UUID(), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=True),
        sa.Column("product_name_snapshot", sa.String(length=255), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("eligible_amount", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False),
        sa.Column("insurer_percent", sa.Numeric(precision=7, scale=4), nullable=False),
        sa.Column("insurer_amount", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False),
        sa.Column("patient_amount", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=25), server_default="draft", nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["claim_id"], ["pharmacy_insurance_claims.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_item_id"], ["sales_order_items.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["product_id"], ["inventory_products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pharmacy_insurance_claim_items_claim", "pharmacy_insurance_claim_items", ["claim_id"])
    op.create_index("ix_pharmacy_insurance_claim_items_order_item", "pharmacy_insurance_claim_items", ["order_item_id"])


def downgrade() -> None:
    op.drop_index("ix_pharmacy_insurance_claim_items_order_item", table_name="pharmacy_insurance_claim_items")
    op.drop_index("ix_pharmacy_insurance_claim_items_claim", table_name="pharmacy_insurance_claim_items")
    op.drop_table("pharmacy_insurance_claim_items")
    op.drop_index("ix_pharmacy_insurance_claims_tenant_created", table_name="pharmacy_insurance_claims")
    op.drop_index("ix_pharmacy_insurance_claims_tenant_status", table_name="pharmacy_insurance_claims")
    op.drop_index("uq_pharmacy_insurance_claims_tenant_order", table_name="pharmacy_insurance_claims")
    op.drop_index("uq_pharmacy_insurance_claims_tenant_number", table_name="pharmacy_insurance_claims")
    op.drop_table("pharmacy_insurance_claims")
    op.drop_index("ix_pharmacy_insurance_rules_tenant_active", table_name="pharmacy_insurance_coverage_rules")
    op.drop_index("ix_pharmacy_insurance_rules_tenant_category", table_name="pharmacy_insurance_coverage_rules")
    op.drop_index("ix_pharmacy_insurance_rules_tenant_product", table_name="pharmacy_insurance_coverage_rules")
    op.drop_index("ix_pharmacy_insurance_rules_tenant_plan", table_name="pharmacy_insurance_coverage_rules")
    op.drop_table("pharmacy_insurance_coverage_rules")
    op.drop_index("ix_pharmacy_insurance_patient_coverages_tenant_active", table_name="pharmacy_insurance_patient_coverages")
    op.drop_index("ix_pharmacy_insurance_patient_coverages_tenant_customer", table_name="pharmacy_insurance_patient_coverages")
    op.drop_index("uq_pharmacy_insurance_patient_coverages_tenant_member", table_name="pharmacy_insurance_patient_coverages")
    op.drop_table("pharmacy_insurance_patient_coverages")
    op.drop_index("ix_pharmacy_insurance_plans_tenant_active", table_name="pharmacy_insurance_plans")
    op.drop_index("ix_pharmacy_insurance_plans_tenant_provider", table_name="pharmacy_insurance_plans")
    op.drop_index("uq_pharmacy_insurance_plans_tenant_code", table_name="pharmacy_insurance_plans")
    op.drop_table("pharmacy_insurance_plans")
    op.drop_index("ix_pharmacy_insurance_providers_tenant_active", table_name="pharmacy_insurance_providers")
    op.drop_index("ix_pharmacy_insurance_providers_tenant_name", table_name="pharmacy_insurance_providers")
    op.drop_index("uq_pharmacy_insurance_providers_tenant_code", table_name="pharmacy_insurance_providers")
    op.drop_table("pharmacy_insurance_providers")
