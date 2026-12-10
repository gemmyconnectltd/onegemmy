"""Item types for existing manufacturing products

Revision ID: a4c8e2f6b1d3
Revises: f2b8d4c6e9a1
Create Date: 2026-12-10

Every product defaulted to finished_good when item types arrived, so caps, seals, labels and empty containers were still sold at the
POS. For businesses that manufacture (they have SKU profiles):
  * a product with a SKU profile is a finished good;
  * a product named as a SKU profile's container (its container asset type or model) is a returnable asset;
  * a BOM component that has never been sold is packaging when its name says so (cap, seal, label, bottle, jerrican…), else a raw
    material.
Only products still at the finished_good default are touched, so a type someone chose by hand is kept. The stock value of a moved
item is booked to its new account by the data repair that runs after migrations (scripts/backfill_manufacturing_round2.py).
"""
from alembic import op

revision = "a4c8e2f6b1d3"
down_revision = "f2b8d4c6e9a1"
branch_labels = None
depends_on = None

PACKAGING = r"(cap|closure|seal|label|bottle|jerrican|jerry ?can|preform|sleeve|shrink|carton|film|lid|pouch|sachet|bag|packag|crate|tape|wrap)"


def upgrade() -> None:
    op.execute("""
        UPDATE inventory_products p SET item_type = 'finished_good'
        WHERE p.id IN (SELECT product_id FROM manufacturing_sku_profiles) AND p.item_type IS NULL
    """)
    op.execute("""
        UPDATE inventory_products p SET item_type = 'returnable_asset'
        WHERE COALESCE(p.item_type, 'finished_good') = 'finished_good'
          AND p.id NOT IN (SELECT product_id FROM manufacturing_sku_profiles)
          AND EXISTS (SELECT 1 FROM manufacturing_sku_profiles s
                      WHERE s.tenant_id = p.tenant_id
                        AND lower(trim(p.name)) IN (lower(trim(COALESCE(s.container_asset_type, ''))), lower(trim(COALESCE(s.container_model, '')))))
    """)
    op.execute(f"""
        UPDATE inventory_products p
        SET item_type = CASE WHEN lower(p.name) ~ '{PACKAGING}' THEN 'packaging' ELSE 'raw_material' END
        WHERE COALESCE(p.item_type, 'finished_good') = 'finished_good'
          AND p.tenant_id IN (SELECT tenant_id FROM manufacturing_sku_profiles)
          AND p.id NOT IN (SELECT product_id FROM manufacturing_sku_profiles)
          AND p.id IN (SELECT component_product_id FROM manufacturing_bom_items WHERE component_product_id IS NOT NULL)
          AND NOT EXISTS (SELECT 1 FROM sales_order_items oi WHERE oi.product_id = p.id)
    """)


def downgrade() -> None:
    # The types set here are indistinguishable from ones set by hand afterwards; nothing is reverted.
    pass
