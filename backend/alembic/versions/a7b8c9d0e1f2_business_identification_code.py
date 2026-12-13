"""PESAA Business Identification Code (PSA-YYYYMMDD-XXXX) for every business.

Adds the daily counter (business_code_sequences), the permanent registry (business_code_registry) and tenants.business_code.
Existing businesses get their codes oldest first, by their registration time on PESAA's clock (Africa/Kigali), through the same
allocator new registrations use. Fallback policy, recorded in the registry's `note`: a business without a usable registration time
(missing, or later than the migration) takes the earliest sign-up of its users, else the migration day (source
"migration_fallback"). Safe to rerun: only businesses still without a code get one, and the registry refuses a code twice.
Then the code becomes NOT NULL and UNIQUE, and a trigger refuses any change to it.

Revision ID: a7b8c9d0e1f2
Revises: f1c2d3e4a5b6
"""
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op
from app.modules.tenants.business_code import allocate, registration_day

revision = "a7b8c9d0e1f2"
down_revision = "f1c2d3e4a5b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "business_code_sequences" not in tables:
        op.create_table("business_code_sequences", sa.Column("day", sa.Date(), primary_key=True),
                        sa.Column("last_number", sa.Integer(), nullable=False))
    if "business_code_registry" not in tables:
        op.create_table("business_code_registry",
                        sa.Column("code", sa.String(20), primary_key=True),
                        sa.Column("tenant_id", sa.UUID(), nullable=True),
                        sa.Column("business_name", sa.String(255), nullable=True),
                        sa.Column("registration_day", sa.Date(), nullable=False),
                        sa.Column("source", sa.String(30), nullable=False, server_default="registration"),
                        sa.Column("note", sa.String(500), nullable=True),
                        sa.Column("issued_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
        op.create_index("ix_business_code_registry_tenant_id", "business_code_registry", ["tenant_id"])
    if "business_code" not in {c["name"] for c in inspector.get_columns("tenants")}:
        op.add_column("tenants", sa.Column("business_code", sa.String(20), nullable=True))

    now = datetime.now(UTC)
    rows = bind.execute(sa.text(
        "SELECT t.id, t.name, t.created_at, (SELECT min(u.created_at) FROM users u WHERE u.tenant_id = t.id) AS first_user "
        "FROM tenants t WHERE t.business_code IS NULL "
        "ORDER BY t.created_at NULLS LAST, t.id")).all()
    issued = fallbacks = restored = 0
    for tenant_id, name, created_at, first_user in rows:
        known = bind.execute(sa.text("SELECT code FROM business_code_registry WHERE tenant_id = :id ORDER BY issued_at LIMIT 1"), {"id": tenant_id}).scalar()
        if known:  # issued before (e.g. upgrade after a downgrade): the business keeps its code
            bind.execute(sa.text("UPDATE tenants SET business_code = :code WHERE id = :id AND business_code IS NULL"), {"code": known, "id": tenant_id})
            restored += 1
            continue
        source, note, moment = "migration", None, created_at
        if moment is None or moment > now:
            source = "migration_fallback"
            if first_user is not None and first_user <= now:
                moment, note = first_user, "No usable registration time: the business's first user sign-up was used"
            else:
                moment, note = now, "No usable registration time or user sign-up: the migration day was used"
            fallbacks += 1
        code = allocate(bind, tenant_id=tenant_id, name=name, day=registration_day(moment), source=source, note=note)
        bind.execute(sa.text("UPDATE tenants SET business_code = :code WHERE id = :id AND business_code IS NULL"), {"code": code, "id": tenant_id})
        issued += 1
    print(f"business codes: {issued} issued, {fallbacks} by the fallback policy (see business_code_registry.note), {restored} restored")

    op.alter_column("tenants", "business_code", nullable=False)
    if "uq_tenants_business_code" not in {c["name"] for c in inspector.get_unique_constraints("tenants")}:
        op.create_unique_constraint("uq_tenants_business_code", "tenants", ["business_code"])
    op.execute("""
        CREATE OR REPLACE FUNCTION tenants_business_code_immutable() RETURNS trigger AS $$
        BEGIN
            IF OLD.business_code IS NOT NULL AND NEW.business_code IS DISTINCT FROM OLD.business_code THEN
                RAISE EXCEPTION 'A Business Identification Code never changes (%)', OLD.business_code;
            END IF;
            RETURN NEW;
        END $$ LANGUAGE plpgsql;
    """)
    op.execute("DROP TRIGGER IF EXISTS tenants_business_code_immutable ON tenants")
    op.execute("CREATE TRIGGER tenants_business_code_immutable BEFORE UPDATE OF business_code ON tenants "
               "FOR EACH ROW EXECUTE FUNCTION tenants_business_code_immutable()")


def downgrade() -> None:
    # Codes are permanent identity: the column and trigger go, the registry and counter stay so a later upgrade never reissues one.
    op.execute("DROP TRIGGER IF EXISTS tenants_business_code_immutable ON tenants")
    op.execute("DROP FUNCTION IF EXISTS tenants_business_code_immutable()")
    op.drop_constraint("uq_tenants_business_code", "tenants", type_="unique")
    op.drop_column("tenants", "business_code")
