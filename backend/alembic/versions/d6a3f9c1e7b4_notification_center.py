"""Notification center: categories and severity on notifications, business settings and per-event rules, named recipients
and an email delivery queue

Revision ID: d6a3f9c1e7b4
Revises: c4f8a2d6e9b1

Existing notifications keep working: they get category "system" (cash ones "finance") and severity "info". No business
data changes. Rollback: `alembic downgrade c4f8a2d6e9b1` drops the new tables and columns (queued emails are lost).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "d6a3f9c1e7b4"
down_revision: str | None = "c4f8a2d6e9b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def _base(name: str, *cols: sa.Column, ts: bool = True) -> None:
    op.create_table(name, sa.Column("id", UUID, primary_key=True),
                    sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False), *cols,
                    *([sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
                       sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)] if ts else []))
    op.create_index(f"ix_{name}_tenant_id", name, ["tenant_id"])


def upgrade() -> None:
    op.add_column("user_notifications", sa.Column("category", sa.String(20), nullable=False, server_default="system"))
    op.add_column("user_notifications", sa.Column("severity", sa.String(10), nullable=False, server_default="info"))
    op.add_column("user_notifications", sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True))
    op.add_column("user_notifications", sa.Column("reference", sa.String(80), nullable=True))
    op.execute("UPDATE user_notifications SET category = 'finance' WHERE kind LIKE 'cash%'")
    op.create_index("ix_user_notifications_user_category", "user_notifications", ["user_id", "category", "created_at"])

    _base("notification_settings",
          sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
          sa.Column("in_app", sa.Boolean(), nullable=False, server_default=sa.true()),
          sa.Column("email", sa.Boolean(), nullable=False, server_default=sa.true()),
          sa.Column("email_from_hour", sa.SmallInteger(), nullable=True),
          sa.Column("email_to_hour", sa.SmallInteger(), nullable=True),
          sa.UniqueConstraint("tenant_id", name="uq_notification_settings_tenant"))
    _base("notification_rules",
          sa.Column("event", sa.String(60), nullable=False),
          sa.Column("in_app", sa.Boolean(), nullable=False),
          sa.Column("email", sa.Boolean(), nullable=False),
          sa.Column("roles", postgresql.JSONB(), nullable=False, server_default="[]"),
          sa.Column("branch_scope", sa.String(12), nullable=False, server_default="branch"),
          sa.Column("severity", sa.String(10), nullable=True),
          sa.UniqueConstraint("tenant_id", "event", name="uq_notification_rule_event"))
    _base("notification_recipients",
          sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
          sa.Column("event", sa.String(60), nullable=True),
          sa.Column("branch_id", UUID, sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_notification_recipients_tenant_event", "notification_recipients", ["tenant_id", "event"])
    _base("notification_deliveries",
          sa.Column("event", sa.String(60), nullable=False),
          sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
          sa.Column("email", sa.String(255), nullable=False),
          sa.Column("subject", sa.String(255), nullable=False),
          sa.Column("html", sa.Text(), nullable=False),
          sa.Column("status", sa.String(10), nullable=False, server_default="queued"),
          sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
          sa.Column("last_error", sa.String(500), nullable=True),
          sa.Column("next_attempt_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
          sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
          sa.Column("dedupe_key", sa.String(220), nullable=False),
          sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
          sa.UniqueConstraint("tenant_id", "dedupe_key", name="uq_notification_delivery_dedupe"), ts=False)
    op.create_index("ix_notification_deliveries_due", "notification_deliveries", ["status", "next_attempt_at"])
    op.create_index("ix_notification_deliveries_tenant_created", "notification_deliveries", ["tenant_id", "created_at"])


def downgrade() -> None:
    for t in ("notification_deliveries", "notification_recipients", "notification_rules", "notification_settings"):
        op.drop_table(t)
    op.drop_index("ix_user_notifications_user_category", "user_notifications")
    for c in ("reference", "branch_id", "severity", "category"):
        op.drop_column("user_notifications", c)
