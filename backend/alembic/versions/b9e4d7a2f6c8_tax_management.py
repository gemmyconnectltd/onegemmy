"""Tax Management: tax profile, registrations, codes with effective-dated rule versions, account mappings, the tax ledger,
obligations (periods), payments with allocations, adjustments, returns and reconciliation; tax fields on expenses, payroll and
sale lines; Pesaa's Rwanda jurisdiction with rule templates; the tax_* permissions.

Revision ID: b9e4d7a2f6c8
Revises: a8c2e6f4b1d9

- Nothing about how sales are priced changes: each business's VAT rate is carried over as an approved VAT version when Tax
  Management is first opened (scripts/backfill_tax_ledger.py does it for every business on deploy).
- The Rwanda templates are the figures Pesaa's old tax screen used, marked pending review: they calculate nothing until a
  qualified reviewer's reference is recorded and the business approves its own copy.
- Existing payroll entries keep their deductions as the business's own deductions (other_deductions); no PAYE or RSSB is added
  to them.
- Rollback drops the new tables and columns and the tax_* permissions. The old accounting_tax_* tables are untouched.
"""
import json
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b9e4d7a2f6c8"
down_revision: str | None = "a8c2e6f4b1d9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TAX_ACTIONS = {
    "tax_rules": ("read", "create", "update", "approve"),
    "tax_returns": ("read", "create", "update", "approve", "file"),
    "tax_payments": ("read", "create", "approve", "reverse"),
    "tax_reconciliation": ("read", "create", "update"),
    "tax_adjustments": ("read", "create", "approve"),
    "tax_settings": ("read", "update"),
    "tax_ledger": ("read", "export"),
}
ALL = [f"{r}:{a}" for r, acts in TAX_ACTIONS.items() for a in acts]
READ = [f"{r}:read" for r in TAX_ACTIONS]
PREPARE = READ + ["tax_ledger:export", "tax_rules:create", "tax_rules:update", "tax_returns:create", "tax_returns:update", "tax_payments:create",
                  "tax_reconciliation:create", "tax_reconciliation:update", "tax_adjustments:create"]
# The same grants as the role templates in tenants/service/role.py, for the roles businesses already have.
GRANTS = {
    "Admin": ALL, "Owner/CEO": ALL, "General Manager": ALL, "Finance Manager": ALL,
    "Accountant": PREPARE,
    "Tax Officer": PREPARE + ["tax_returns:file"],
    "Financial Controller": READ + ["tax_rules:approve", "tax_returns:approve", "tax_payments:approve", "tax_payments:reverse",
                                    "tax_adjustments:approve", "tax_reconciliation:update", "tax_ledger:export"],
    "Auditor": READ, "Compliance Officer": READ,
    "Branch Manager": ["tax_ledger:read"],
}

# Rwanda templates: the figures Pesaa's old tax screen hard-coded. NOT verified: pending review until a professional confirms them.
SOURCE = "Carried over from the rates Pesaa's old tax screen used. Not verified against current law: have a qualified tax professional review it."
RW_TEMPLATES = [
    ("vat", "VAT-S", "VAT standard rate", "standard", "percentage", "18", None, True),
    ("withholding", "WHT-15", "Withholding tax on services (resident)", None, "percentage", "15", None, None),
    ("withholding", "WHT-3", "Withholding tax on supplies to public institutions", None, "percentage", "3", None, None),
    ("withholding", "WHT-5", "Withholding tax on imports", None, "percentage", "5", None, None),
    ("paye", "PAYE", "PAYE (progressive bands)", None, "brackets", None,
     [{"upto": "30000", "rate": "0"}, {"upto": "100000", "rate": "10"}, {"upto": "200000", "rate": "20"}, {"upto": "300000", "rate": "30"},
      {"upto": None, "rate": "40"}], None),
    ("rssb_employee", "RSSB-PEN-EE", "RSSB pension (employee share)", None, "percentage", "6", None, None),
    ("rssb_employer", "RSSB-PEN-ER", "RSSB pension (employer share)", None, "percentage", "3", None, None),
    ("corporate_income", "CIT", "Corporate income tax", None, "percentage", "30", None, None),
]


def upgrade() -> None:
    op.create_table("tax_jurisdictions",
    sa.Column("code", sa.String(length=10), nullable=False),
    sa.Column("name", sa.String(length=120), nullable=False),
    sa.Column("currency", sa.String(length=3), nullable=False),
    sa.Column("authority", sa.String(length=160), nullable=True),
    sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
    sa.Column("notes", sa.Text(), nullable=True),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("code")
    )
    op.create_table("tax_ledger_sources",
    sa.Column("journal_id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("entries", sa.Integer(), nullable=False),
    sa.Column("voided", sa.Boolean(), server_default="false", nullable=False),
    sa.Column("synced_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["journal_id"], ["accounting_transactions.id"], ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("journal_id")
    )
    op.create_index(op.f("ix_tax_ledger_sources_tenant_id"), "tax_ledger_sources", ["tenant_id"], unique=False)
    op.create_table("tax_profiles",
    sa.Column("legal_name", sa.String(length=255), nullable=True),
    sa.Column("tin", sa.String(length=50), nullable=True),
    sa.Column("jurisdiction_code", sa.String(length=10), server_default="RW", nullable=False),
    sa.Column("contact_name", sa.String(length=160), nullable=True),
    sa.Column("contact_email", sa.String(length=255), nullable=True),
    sa.Column("contact_phone", sa.String(length=50), nullable=True),
    sa.Column("settings", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("tenant_id", name="uq_tax_profiles_tenant")
    )
    op.create_index(op.f("ix_tax_profiles_tenant_id"), "tax_profiles", ["tenant_id"], unique=False)
    op.create_table("tax_registrations",
    sa.Column("tax_type", sa.String(length=30), nullable=False),
    sa.Column("registration_number", sa.String(length=60), nullable=True),
    sa.Column("status", sa.String(length=16), nullable=False),
    sa.Column("effective_from", sa.Date(), nullable=False),
    sa.Column("effective_to", sa.Date(), nullable=True),
    sa.Column("filing_frequency", sa.String(length=12), nullable=True),
    sa.Column("filing_due_days", sa.Integer(), nullable=True),
    sa.Column("payment_due_days", sa.Integer(), nullable=True),
    sa.Column("authority", sa.String(length=160), nullable=True),
    sa.Column("notes", sa.Text(), nullable=True),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id")
    )
    op.create_index(op.f("ix_tax_registrations_tenant_id"), "tax_registrations", ["tenant_id"], unique=False)
    op.create_table("tax_rule_templates",
    sa.Column("jurisdiction_id", sa.UUID(), nullable=False),
    sa.Column("tax_type", sa.String(length=30), nullable=False),
    sa.Column("code", sa.String(length=30), nullable=False),
    sa.Column("name", sa.String(length=160), nullable=False),
    sa.Column("treatment", sa.String(length=20), nullable=True),
    sa.Column("method", sa.String(length=12), nullable=False),
    sa.Column("rate", sa.Numeric(precision=9, scale=4), nullable=True),
    sa.Column("brackets", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column("recoverable", sa.Boolean(), nullable=True),
    sa.Column("effective_from", sa.Date(), nullable=False),
    sa.Column("effective_to", sa.Date(), nullable=True),
    sa.Column("status", sa.String(length=16), nullable=False),
    sa.Column("review_reference", sa.Text(), nullable=True),
    sa.Column("source", sa.Text(), nullable=True),
    sa.Column("notes", sa.Text(), nullable=True),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["jurisdiction_id"], ["tax_jurisdictions.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("jurisdiction_id", "code", "effective_from", name="uq_tax_rule_templates_code_from")
    )
    op.create_index(op.f("ix_tax_rule_templates_jurisdiction_id"), "tax_rule_templates", ["jurisdiction_id"], unique=False)
    op.create_table("tax_account_mappings",
    sa.Column("purpose", sa.String(length=30), nullable=False),
    sa.Column("account_id", sa.UUID(), nullable=False),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["account_id"], ["accounting_accounts.id"], ondelete="RESTRICT"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("tenant_id", "purpose", name="uq_tax_account_mappings_purpose")
    )
    op.create_index(op.f("ix_tax_account_mappings_tenant_id"), "tax_account_mappings", ["tenant_id"], unique=False)
    op.create_table("tax_codes",
    sa.Column("tax_type", sa.String(length=30), nullable=False),
    sa.Column("code", sa.String(length=30), nullable=False),
    sa.Column("name", sa.String(length=160), nullable=False),
    sa.Column("treatment", sa.String(length=20), nullable=True),
    sa.Column("recoverable", sa.Boolean(), nullable=True),
    sa.Column("applies_to", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
    sa.Column("jurisdiction_code", sa.String(length=10), server_default="RW", nullable=False),
    sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
    sa.Column("description", sa.Text(), nullable=True),
    sa.Column("template_id", sa.UUID(), nullable=True),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["template_id"], ["tax_rule_templates.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("tenant_id", "code", name="uq_tax_codes_tenant_code")
    )
    op.create_index(op.f("ix_tax_codes_tenant_id"), "tax_codes", ["tenant_id"], unique=False)
    op.create_table("tax_payments",
    sa.Column("reference", sa.String(length=30), nullable=False),
    sa.Column("client_reference", sa.String(length=60), nullable=False),
    sa.Column("tax_type", sa.String(length=30), nullable=False),
    sa.Column("authority", sa.String(length=160), nullable=True),
    sa.Column("amount", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("payment_date", sa.Date(), nullable=False),
    sa.Column("payment_method", sa.String(length=30), nullable=False),
    sa.Column("account_id", sa.UUID(), nullable=True),
    sa.Column("payment_reference", sa.String(length=80), nullable=True),
    sa.Column("document_url", sa.String(length=500), nullable=True),
    sa.Column("status", sa.String(length=12), nullable=False),
    sa.Column("journal_id", sa.UUID(), nullable=True),
    sa.Column("reversal_journal_id", sa.UUID(), nullable=True),
    sa.Column("reversal_reason", sa.Text(), nullable=True),
    sa.Column("notes", sa.Text(), nullable=True),
    sa.Column("legacy_id", sa.UUID(), nullable=True),
    sa.Column("created_by", sa.UUID(), nullable=True),
    sa.Column("approved_by", sa.UUID(), nullable=True),
    sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["account_id"], ["accounting_accounts.id"], ondelete="RESTRICT"),
    sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["journal_id"], ["accounting_transactions.id"], ondelete="RESTRICT"),
    sa.ForeignKeyConstraint(["reversal_journal_id"], ["accounting_transactions.id"], ondelete="RESTRICT"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("legacy_id"),
    sa.UniqueConstraint("tenant_id", "client_reference", name="uq_tax_payments_client_ref")
    )
    op.create_index("ix_tax_payments_tenant_date", "tax_payments", ["tenant_id", "payment_date"], unique=False)
    op.create_index(op.f("ix_tax_payments_tenant_id"), "tax_payments", ["tenant_id"], unique=False)
    op.create_table("tax_periods",
    sa.Column("tax_type", sa.String(length=30), nullable=False),
    sa.Column("frequency", sa.String(length=12), nullable=False),
    sa.Column("start_date", sa.Date(), nullable=False),
    sa.Column("end_date", sa.Date(), nullable=False),
    sa.Column("filing_due", sa.Date(), nullable=True),
    sa.Column("payment_due", sa.Date(), nullable=True),
    sa.Column("opening_balance", sa.Numeric(precision=16, scale=2), server_default="0", nullable=False),
    sa.Column("status", sa.String(length=16), nullable=False),
    sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("closed_by", sa.UUID(), nullable=True),
    sa.Column("notes", sa.Text(), nullable=True),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["closed_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("tenant_id", "tax_type", "start_date", name="uq_tax_periods_type_start")
    )
    op.create_index(op.f("ix_tax_periods_tenant_id"), "tax_periods", ["tenant_id"], unique=False)
    op.create_table("tax_reconciliations",
    sa.Column("start_date", sa.Date(), nullable=False),
    sa.Column("end_date", sa.Date(), nullable=False),
    sa.Column("status", sa.String(length=12), nullable=False),
    sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column("findings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column("run_by", sa.UUID(), nullable=True),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["run_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id")
    )
    op.create_index(op.f("ix_tax_reconciliations_tenant_id"), "tax_reconciliations", ["tenant_id"], unique=False)
    op.create_table("tax_rule_versions",
    sa.Column("tax_code_id", sa.UUID(), nullable=False),
    sa.Column("version", sa.Integer(), nullable=False),
    sa.Column("method", sa.String(length=12), nullable=False),
    sa.Column("rate", sa.Numeric(precision=9, scale=4), nullable=True),
    sa.Column("brackets", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column("pricing", sa.String(length=10), nullable=True),
    sa.Column("compound", sa.Boolean(), server_default="false", nullable=False),
    sa.Column("effective_from", sa.Date(), nullable=False),
    sa.Column("effective_to", sa.Date(), nullable=True),
    sa.Column("status", sa.String(length=16), nullable=False),
    sa.Column("review_reference", sa.Text(), nullable=True),
    sa.Column("notes", sa.Text(), nullable=True),
    sa.Column("created_by", sa.UUID(), nullable=True),
    sa.Column("approved_by", sa.UUID(), nullable=True),
    sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["tax_code_id"], ["tax_codes.id"], ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("tax_code_id", "version", name="uq_tax_rule_versions_code_version")
    )
    op.create_index("ix_tax_rule_versions_lookup", "tax_rule_versions", ["tenant_id", "tax_code_id", "status", "effective_from"], unique=False)
    op.create_index(op.f("ix_tax_rule_versions_tenant_id"), "tax_rule_versions", ["tenant_id"], unique=False)
    op.create_table("tax_ledger_entries",
    sa.Column("entry_no", sa.Integer(), nullable=False),
    sa.Column("branch_id", sa.UUID(), nullable=True),
    sa.Column("event_type", sa.String(length=20), nullable=False),
    sa.Column("source_module", sa.String(length=20), nullable=False),
    sa.Column("source_type", sa.String(length=20), nullable=True),
    sa.Column("source_id", sa.UUID(), nullable=True),
    sa.Column("source_line_id", sa.UUID(), nullable=True),
    sa.Column("source_reference", sa.String(length=80), nullable=True),
    sa.Column("line_key", sa.String(length=80), nullable=False),
    sa.Column("tax_type", sa.String(length=30), nullable=False),
    sa.Column("direction", sa.String(length=8), nullable=False),
    sa.Column("treatment", sa.String(length=20), nullable=True),
    sa.Column("tax_code", sa.String(length=30), nullable=True),
    sa.Column("tax_rate", sa.Numeric(precision=9, scale=4), nullable=True),
    sa.Column("rule_version_id", sa.UUID(), nullable=True),
    sa.Column("taxable_amount", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("tax_amount", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("recoverable", sa.Boolean(), nullable=True),
    sa.Column("journal_id", sa.UUID(), nullable=False),
    sa.Column("journal_reference", sa.String(length=50), nullable=True),
    sa.Column("transaction_date", sa.Date(), nullable=False),
    sa.Column("period", sa.String(length=7), nullable=False),
    sa.Column("reversal_of_id", sa.UUID(), nullable=True),
    sa.Column("description", sa.String(length=255), nullable=True),
    sa.Column("status", sa.String(length=12), server_default="posted", nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["journal_id"], ["accounting_transactions.id"], ondelete="RESTRICT"),
    sa.ForeignKeyConstraint(["reversal_of_id"], ["tax_ledger_entries.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["rule_version_id"], ["tax_rule_versions.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("tenant_id", "journal_id", "line_key", name="uq_tax_ledger_journal_line")
    )
    op.create_index(op.f("ix_tax_ledger_entries_tenant_id"), "tax_ledger_entries", ["tenant_id"], unique=False)
    op.create_index("ix_tax_ledger_source", "tax_ledger_entries", ["tenant_id", "source_type", "source_id"], unique=False)
    op.create_index("ix_tax_ledger_tenant_branch", "tax_ledger_entries", ["tenant_id", "branch_id", "transaction_date"], unique=False)
    op.create_index("ix_tax_ledger_tenant_date", "tax_ledger_entries", ["tenant_id", "transaction_date"], unique=False)
    op.create_index("ix_tax_ledger_tenant_type_period", "tax_ledger_entries", ["tenant_id", "tax_type", "period"], unique=False)
    op.create_table("tax_payment_allocations",
    sa.Column("payment_id", sa.UUID(), nullable=False),
    sa.Column("period_id", sa.UUID(), nullable=False),
    sa.Column("amount", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(["payment_id"], ["tax_payments.id"], ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["period_id"], ["tax_periods.id"], ondelete="RESTRICT"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("payment_id", "period_id", name="uq_tax_payment_allocations")
    )
    op.create_index(op.f("ix_tax_payment_allocations_payment_id"), "tax_payment_allocations", ["payment_id"], unique=False)
    op.create_index(op.f("ix_tax_payment_allocations_period_id"), "tax_payment_allocations", ["period_id"], unique=False)
    op.create_index(op.f("ix_tax_payment_allocations_tenant_id"), "tax_payment_allocations", ["tenant_id"], unique=False)
    op.create_table("tax_returns",
    sa.Column("reference", sa.String(length=30), nullable=False),
    sa.Column("period_id", sa.UUID(), nullable=False),
    sa.Column("return_type", sa.String(length=30), nullable=False),
    sa.Column("status", sa.String(length=14), nullable=False),
    sa.Column("taxable_sales", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("output_tax", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("input_tax", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("adjustments", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("net_tax", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("submission_reference", sa.String(length=100), nullable=True),
    sa.Column("filed_at", sa.Date(), nullable=True),
    sa.Column("document_url", sa.String(length=500), nullable=True),
    sa.Column("notes", sa.Text(), nullable=True),
    sa.Column("prepared_by", sa.UUID(), nullable=True),
    sa.Column("reviewed_by", sa.UUID(), nullable=True),
    sa.Column("approved_by", sa.UUID(), nullable=True),
    sa.Column("history", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["period_id"], ["tax_periods.id"], ondelete="RESTRICT"),
    sa.ForeignKeyConstraint(["prepared_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("tenant_id", "period_id", name="uq_tax_returns_period")
    )
    op.create_index(op.f("ix_tax_returns_tenant_id"), "tax_returns", ["tenant_id"], unique=False)
    op.create_table("tax_adjustments",
    sa.Column("reference", sa.String(length=30), nullable=False),
    sa.Column("adjustment_type", sa.String(length=30), nullable=False),
    sa.Column("tax_type", sa.String(length=30), nullable=False),
    sa.Column("direction", sa.String(length=8), nullable=False),
    sa.Column("period_id", sa.UUID(), nullable=True),
    sa.Column("adjustment_date", sa.Date(), nullable=False),
    sa.Column("taxable_amount", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("amount", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("contra_account_id", sa.UUID(), nullable=True),
    sa.Column("original_reference", sa.String(length=80), nullable=True),
    sa.Column("ledger_entry_id", sa.UUID(), nullable=True),
    sa.Column("branch_id", sa.UUID(), nullable=True),
    sa.Column("reason", sa.Text(), nullable=False),
    sa.Column("evidence_url", sa.String(length=500), nullable=True),
    sa.Column("status", sa.String(length=12), nullable=False),
    sa.Column("journal_id", sa.UUID(), nullable=True),
    sa.Column("decision_note", sa.Text(), nullable=True),
    sa.Column("created_by", sa.UUID(), nullable=True),
    sa.Column("decided_by", sa.UUID(), nullable=True),
    sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.Column("tenant_id", sa.UUID(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["contra_account_id"], ["accounting_accounts.id"], ondelete="RESTRICT"),
    sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["decided_by"], ["users.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["journal_id"], ["accounting_transactions.id"], ondelete="RESTRICT"),
    sa.ForeignKeyConstraint(["ledger_entry_id"], ["tax_ledger_entries.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["period_id"], ["tax_periods.id"], ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id")
    )
    op.create_index(op.f("ix_tax_adjustments_tenant_id"), "tax_adjustments", ["tenant_id"], unique=False)
    op.create_table("tax_return_lines",
    sa.Column("return_id", sa.UUID(), nullable=False),
    sa.Column("box", sa.String(length=30), nullable=False),
    sa.Column("label", sa.String(length=160), nullable=False),
    sa.Column("amount", sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column("position", sa.Integer(), nullable=False),
    sa.Column("id", sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(["return_id"], ["tax_returns.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("return_id", "box", name="uq_tax_return_lines_box")
    )
    op.create_index(op.f("ix_tax_return_lines_return_id"), "tax_return_lines", ["return_id"], unique=False)
    op.add_column("accounting_expenses", sa.Column("tax_code", sa.String(length=30), nullable=True))
    op.add_column("accounting_expenses", sa.Column("tax_treatment", sa.String(length=20), nullable=True))
    op.add_column("accounting_expenses", sa.Column("tax_rate", sa.Numeric(precision=9, scale=4), nullable=True))
    op.add_column("accounting_expenses", sa.Column("taxable_amount", sa.Numeric(precision=14, scale=2), nullable=True))
    op.add_column("accounting_expenses", sa.Column("tax_amount", sa.Numeric(precision=14, scale=2), nullable=True))
    op.add_column("accounting_expenses", sa.Column("vat_recoverable", sa.Boolean(), nullable=True))
    op.add_column("accounting_expenses", sa.Column("tax_rule_version_id", sa.UUID(), nullable=True))
    op.add_column("accounting_expenses", sa.Column("supplier_invoice_number", sa.String(length=100), nullable=True))
    op.add_column("accounting_expenses", sa.Column("withholding_code", sa.String(length=30), nullable=True))
    op.add_column("accounting_expenses", sa.Column("withholding_rate", sa.Numeric(precision=9, scale=4), nullable=True))
    op.add_column("accounting_expenses", sa.Column("withholding_amount", sa.Numeric(precision=14, scale=2), nullable=True))
    op.add_column("accounting_expenses", sa.Column("withholding_rule_version_id", sa.UUID(), nullable=True))
    op.add_column("accounting_transactions", sa.Column("expense_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_accounting_transactions_expense_id", "accounting_transactions", "accounting_expenses", ["expense_id"], ["id"], ondelete="SET NULL")
    op.add_column("hr_payroll_entries", sa.Column("other_deductions", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False))
    op.add_column("hr_payroll_entries", sa.Column("paye", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False))
    op.add_column("hr_payroll_entries", sa.Column("rssb_employee", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False))
    op.add_column("hr_payroll_entries", sa.Column("rssb_employer", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False))
    op.add_column("hr_payroll_entries", sa.Column("paye_code", sa.String(length=30), nullable=True))
    op.add_column("hr_payroll_entries", sa.Column("paye_rule_version_id", sa.UUID(), nullable=True))
    op.add_column("hr_payroll_entries", sa.Column("rssb_rule_version_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("hr_payroll_entries", sa.Column("statutory_status", sa.String(length=20), server_default="not_configured", nullable=False))
    op.add_column("sales_order_items", sa.Column("tax_rule_version_id", sa.UUID(), nullable=True))

    op.create_index("ix_accounting_transactions_expense_id", "accounting_transactions", ["expense_id"], unique=False)
    # Existing payroll: what was recorded as deductions is the business's own deductions; nothing statutory is added.
    op.execute("UPDATE hr_payroll_entries SET other_deductions = COALESCE(deductions, 0)")

    conn = op.get_bind()
    rw = uuid.uuid4()
    conn.execute(sa.text("INSERT INTO tax_jurisdictions (id, code, name, currency, authority, is_active, notes, created_at, updated_at) "
                         "VALUES (:id, 'RW', 'Rwanda', 'RWF', 'Rwanda Revenue Authority (RRA)', true, :notes, now(), now())"),
                 {"id": rw, "notes": "Rule templates are pending professional review."})
    for tax_type, code, name, treatment, method, rate, brackets, recoverable in RW_TEMPLATES:
        conn.execute(sa.text(
            "INSERT INTO tax_rule_templates (id, jurisdiction_id, tax_type, code, name, treatment, method, rate, brackets, recoverable, "
            "effective_from, status, source, notes, created_at, updated_at) VALUES (:id, :j, :tax_type, :code, :name, :treatment, :method, "
            ":rate, CAST(:brackets AS JSONB), :recoverable, DATE '2000-01-01', 'pending_review', :source, :notes, now(), now())"),
            {"id": uuid.uuid4(), "j": rw, "tax_type": tax_type, "code": code, "name": name, "treatment": treatment, "method": method,
             "rate": rate, "brackets": json.dumps(brackets) if brackets else None, "recoverable": recoverable, "source": SOURCE,
             "notes": "Set the date it applies from and confirm the figures before approving."})

    for name in ALL:
        resource, action = name.split(":")
        conn.execute(sa.text("""
            INSERT INTO permissions (id, name, resource, action, description, created_at, updated_at)
            SELECT md5(random()::text || clock_timestamp()::text || :name)::uuid, :name, :resource, :action, :description, now(), now()
            WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE name = :name)
        """), {"name": name, "resource": resource, "action": action, "description": f"Can {action} {resource.replace('_', ' ')}"})
    for role, names in GRANTS.items():
        conn.execute(sa.text("""
            INSERT INTO role_permissions (role_id, permission_id)
            SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
            WHERE r.name = :role AND p.name = ANY(:names)
              AND NOT EXISTS (SELECT 1 FROM role_permissions x WHERE x.role_id = r.id AND x.permission_id = p.id)
        """), {"role": role, "names": list(names)})


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE name = ANY(:names))"), {"names": ALL})
    conn.execute(sa.text("DELETE FROM permissions WHERE name = ANY(:names)"), {"names": ALL})
    op.drop_index("ix_accounting_transactions_expense_id", table_name="accounting_transactions")
    op.drop_constraint("fk_accounting_transactions_expense_id", "accounting_transactions", type_="foreignkey")
    op.drop_column("accounting_transactions", "expense_id")
    op.drop_column("sales_order_items", "tax_rule_version_id")
    for col in ("other_deductions", "paye", "rssb_employee", "rssb_employer", "paye_code", "paye_rule_version_id", "rssb_rule_version_ids", "statutory_status"):
        op.drop_column("hr_payroll_entries", col)
    for col in ("tax_code", "tax_treatment", "tax_rate", "taxable_amount", "tax_amount", "vat_recoverable", "tax_rule_version_id",
                "supplier_invoice_number", "withholding_code", "withholding_rate", "withholding_amount", "withholding_rule_version_id"):
        op.drop_column("accounting_expenses", col)
    for table in ("tax_return_lines", "tax_adjustments", "tax_returns", "tax_payment_allocations", "tax_ledger_entries", "tax_rule_versions",
                  "tax_reconciliations", "tax_periods", "tax_payments", "tax_codes", "tax_account_mappings", "tax_rule_templates",
                  "tax_registrations", "tax_profiles", "tax_ledger_sources", "tax_jurisdictions"):
        op.drop_table(table)
