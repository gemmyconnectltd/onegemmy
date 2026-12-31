"""Insurance module: insurers, patients' insurance cards, claims made at the till and insurers' payments

Revision ID: a9c3e5f7b1d2
Revises: e7b2c4d9f1a3

Adds five tables (insurance_providers, insurance_cards, insurance_claims, insurance_remittances, insurance_remittance_lines),
the "insurance" feature flag (off by default: plans and the industry module rules turn it on) and the insurance:create/read/
update/delete/approve permissions, granted to the built-in Admin, Owner/CEO and Operations Manager roles. Account 1110 Insurance
Receivable is created the first time a business posts to it (DEFAULT_ACCOUNTS). No existing record is changed.
Rollback: `alembic downgrade e7b2c4d9f1a3` drops the tables, the flag and the permissions.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a9c3e5f7b1d2"
down_revision: str | None = "e7b2c4d9f1a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
ACTIONS = ("create", "read", "update", "delete", "approve")
ROLES = ("Admin", "Owner/CEO", "Operations Manager")


def _base() -> list:
    return [
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table(
        "insurance_providers", *_base(),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("code", sa.String(30)),
        sa.Column("coverage_percent", sa.Numeric(5, 2), nullable=False, server_default="100"),
        sa.Column("payment_terms_days", sa.Integer, nullable=False, server_default="30"),
        sa.Column("phone", sa.String(50)),
        sa.Column("email", sa.String(150)),
        sa.Column("notes", sa.Text),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("tenant_id", "name", name="uq_insurance_providers_name"),
    )
    op.create_table(
        "insurance_cards", *_base(),
        sa.Column("customer_id", UUID, sa.ForeignKey("sales_customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_id", UUID, sa.ForeignKey("insurance_providers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("member_number", sa.String(80), nullable=False),
        sa.Column("holder_name", sa.String(150)),
        sa.Column("relationship_to_holder", sa.String(20), nullable=False, server_default="self"),
        sa.Column("coverage_percent", sa.Numeric(5, 2)),
        sa.Column("expires_on", sa.Date),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("tenant_id", "provider_id", "member_number", name="uq_insurance_cards_member"),
    )
    op.create_index("ix_insurance_cards_customer", "insurance_cards", ["tenant_id", "customer_id"])
    op.create_table(
        "insurance_claims", *_base(),
        sa.Column("reference", sa.String(30), nullable=False),
        sa.Column("status", sa.String(15), nullable=False, server_default="Pending"),
        sa.Column("provider_id", UUID, sa.ForeignKey("insurance_providers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("card_id", UUID, sa.ForeignKey("insurance_cards.id", ondelete="SET NULL")),
        sa.Column("customer_id", UUID, sa.ForeignKey("sales_customers.id", ondelete="SET NULL")),
        sa.Column("order_id", UUID, sa.ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("order_payment_id", UUID, sa.ForeignKey("sales_order_payments.id", ondelete="SET NULL")),
        sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL")),
        sa.Column("member_number", sa.String(80), nullable=False),
        sa.Column("coverage_percent", sa.Numeric(5, 2), nullable=False),
        sa.Column("sale_total", sa.Numeric(14, 2), nullable=False),
        sa.Column("claimed_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("copay_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("approved_amount", sa.Numeric(14, 2)),
        sa.Column("rejected_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("paid_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("claim_date", sa.Date, nullable=False),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.Column("insurer_reference", sa.String(100)),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("rejection_reason", sa.Text),
        sa.Column("notes", sa.Text),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.UniqueConstraint("tenant_id", "reference", name="uq_insurance_claims_reference"),
        sa.UniqueConstraint("order_id", name="uq_insurance_claims_order"),
    )
    op.create_index("ix_insurance_claims_provider_status", "insurance_claims", ["tenant_id", "provider_id", "status"])
    op.create_table(
        "insurance_remittances", *_base(),
        sa.Column("reference", sa.String(30), nullable=False),
        sa.Column("provider_id", UUID, sa.ForeignKey("insurance_providers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("payment_method", sa.String(20), nullable=False),
        sa.Column("payment_reference", sa.String(100)),
        sa.Column("paid_on", sa.Date, nullable=False),
        sa.Column("notes", sa.Text),
        sa.Column("received_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("accounting_transaction_id", UUID, sa.ForeignKey("accounting_transactions.id", ondelete="SET NULL")),
    )
    op.create_table(
        "insurance_remittance_lines",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("remittance_id", UUID, sa.ForeignKey("insurance_remittances.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("claim_id", UUID, sa.ForeignKey("insurance_claims.id", ondelete="RESTRICT"), nullable=False, index=True),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
    )

    op.execute(sa.text("""
        INSERT INTO feature_flags (id, key, name, module, description, default_enabled, is_active)
        SELECT gen_random_uuid(), 'insurance', 'Insurance', 'insurance',
               'Bill insurers for patients: the patient pays only the co-pay, and you track claims until the insurer pays', false, true
        WHERE NOT EXISTS (SELECT 1 FROM feature_flags WHERE key = 'insurance')
    """))
    for action in ACTIONS:
        op.execute(sa.text("""
            INSERT INTO permissions (id, name, resource, action, description, created_at, updated_at)
            SELECT gen_random_uuid(), CAST(:n AS varchar), 'insurance', CAST(:a AS varchar), CAST(:d AS varchar), now(), now()
            WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE name = CAST(:n AS varchar))
        """).bindparams(n=f"insurance:{action}", a=action, d=f"Can {action} insurance"))
    op.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
        WHERE p.resource = 'insurance' AND r.name = ANY(:roles)
          AND NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id)
    """).bindparams(sa.bindparam("roles", value=list(ROLES), type_=sa.ARRAY(sa.String))))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE resource = 'insurance')"))
    op.execute(sa.text("DELETE FROM permissions WHERE resource = 'insurance'"))
    op.execute(sa.text("DELETE FROM feature_flags WHERE key = 'insurance'"))
    op.drop_table("insurance_remittance_lines")
    op.drop_table("insurance_remittances")
    op.drop_index("ix_insurance_claims_provider_status", table_name="insurance_claims")
    op.drop_table("insurance_claims")
    op.drop_index("ix_insurance_cards_customer", table_name="insurance_cards")
    op.drop_table("insurance_cards")
    op.drop_table("insurance_providers")
