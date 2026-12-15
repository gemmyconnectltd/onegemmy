"""Reset Business Data may delete one business's batch events, the same way it may delete its stock ledger.

The batch event history stays append-only for everything else: an update or a delete is refused unless Reset Business Data set
app.allow_ledger_reset to this row's business for its own transaction.

Revision ID: c4d5e6f7a8b9
Revises: a9c8e7f6d5b4
"""
from alembic import op

revision = "c4d5e6f7a8b9"
down_revision = "a9c8e7f6d5b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE OR REPLACE FUNCTION inventory_batch_events_no_change() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        -- Reset Business Data sets this for the length of its own transaction, naming the one business it is resetting.
        IF TG_OP = 'DELETE' AND current_setting('app.allow_ledger_reset', true) = OLD.tenant_id::text THEN RETURN OLD; END IF;
        RAISE EXCEPTION 'inventory_batch_events is append-only';
    END; $$;
    """)


def downgrade() -> None:
    op.execute("""
    CREATE OR REPLACE FUNCTION inventory_batch_events_no_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'inventory_batch_events is append-only'; END;
    $$;
    """)
