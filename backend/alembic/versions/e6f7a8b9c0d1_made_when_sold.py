"""Made when sold: a product (a refill) may have no stock of its own; selling it takes its approved recipe's materials at the sale.
Also a daily water check per branch (and tank), which can be required before refill sales.

Existing refills linked through "Also sold as a refill" switch to made when sold only when they have an approved recipe; the rest
stay made ahead and Bottle details shows "Needs a recipe".

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "e6f7a8b9c0d1"
down_revision = "d5e6f7a8b9c0"
branch_labels = None
depends_on = None
MARK = "Made when sold: created for a linked refill"


def upgrade() -> None:
    op.add_column("manufacturing_sku_profiles", sa.Column("make_mode", sa.String(10), nullable=False, server_default="ahead"))
    op.execute("""
    UPDATE manufacturing_sku_profiles refill SET make_mode = 'at_sale'
    WHERE EXISTS (SELECT 1 FROM manufacturing_sku_profiles full_p
                  WHERE full_p.tenant_id = refill.tenant_id AND full_p.refill_product_id = refill.product_id)
      AND EXISTS (SELECT 1 FROM manufacturing_boms b
                  WHERE b.tenant_id = refill.tenant_id AND b.product_id = refill.product_id AND b.status = 'Approved')
    """)
    # A linked refill with an approved recipe but no product details of its own gets them, made when sold (the customer's container).
    op.execute(f"""
    INSERT INTO manufacturing_sku_profiles (id, tenant_id, product_id, container_model, is_returnable, batch_tracking, make_mode, is_active, notes,
                                            created_at, updated_at)
    SELECT gen_random_uuid(), p.tenant_id, p.id, 'customer_owned', false, false, 'at_sale', true, '{MARK}', now(), now()
    FROM inventory_products p
    WHERE EXISTS (SELECT 1 FROM manufacturing_sku_profiles full_p WHERE full_p.tenant_id = p.tenant_id AND full_p.refill_product_id = p.id)
      AND EXISTS (SELECT 1 FROM manufacturing_boms b WHERE b.tenant_id = p.tenant_id AND b.product_id = p.id AND b.status = 'Approved')
      AND NOT EXISTS (SELECT 1 FROM manufacturing_sku_profiles own WHERE own.tenant_id = p.tenant_id AND own.product_id = p.id)
    """)
    op.create_table(
        "manufacturing_daily_checks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("branch_id", UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("check_date", sa.Date(), nullable=False),
        sa.Column("tank", sa.String(80), nullable=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("value", sa.String(60), nullable=True),
        sa.Column("result", sa.String(10), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("recorded_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mfg_daily_checks_day", "manufacturing_daily_checks", ["tenant_id", "check_date", "branch_id"])


def downgrade() -> None:
    op.execute(f"DELETE FROM manufacturing_sku_profiles WHERE notes = '{MARK}'")
    op.drop_index("ix_mfg_daily_checks_day", table_name="manufacturing_daily_checks")
    op.drop_table("manufacturing_daily_checks")
    op.drop_column("manufacturing_sku_profiles", "make_mode")
