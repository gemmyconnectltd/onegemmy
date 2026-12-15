"""manufacturing: exact quantities and richer recipes

Revision ID: f0a1b2c3d4e5
Revises: b8c9d0e1f2a3
Create Date: 2026-12-15

Additive only; every existing BOM, work order and line keeps its values and its behaviour:
- BOM and work-order line quantities become exact decimals (whole numbers cast unchanged), so a recipe can ask for 0.25 kg a unit.
- BOM: output quantity (a recipe for 50 loaves; 1 = per unit, as today), expected yield, and per component: wastage %, optional,
  alternatives (a group of substitutes), the package it is measured in (converted to the base unit), notes.
- Work-order lines: what was issued, consumed and returned, the package and unit shown.
Downgrade casts quantities back to whole numbers (fractions would be lost) and drops the new columns.
"""
import sqlalchemy as sa
from alembic import op

revision = "f0a1b2c3d4e5"
down_revision = "b8c9d0e1f2a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("manufacturing_boms", sa.Column("output_quantity", sa.Numeric(14, 4), nullable=False, server_default="1"))
    op.add_column("manufacturing_boms", sa.Column("yield_percent", sa.Numeric(7, 4), nullable=True))

    op.alter_column("manufacturing_bom_items", "quantity_required", existing_type=sa.Integer(), type_=sa.Numeric(14, 4),
                    postgresql_using="quantity_required::numeric(14,4)")
    op.add_column("manufacturing_bom_items", sa.Column("wastage_percent", sa.Numeric(7, 4), nullable=True))
    op.add_column("manufacturing_bom_items", sa.Column("is_optional", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("manufacturing_bom_items", sa.Column("is_alternative", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("manufacturing_bom_items", sa.Column("alternative_group", sa.String(40), nullable=True))
    op.add_column("manufacturing_bom_items", sa.Column("packaging_id", sa.UUID(), sa.ForeignKey("inventory_product_packaging.id", ondelete="SET NULL"),
                                                       nullable=True))
    op.add_column("manufacturing_bom_items", sa.Column("notes", sa.Text(), nullable=True))

    for column in ("quantity_required", "wastage_quantity", "damaged_qty", "bom_qty_per_unit"):
        op.alter_column("manufacturing_production_items", column, existing_type=sa.Integer(), type_=sa.Numeric(14, 4),
                        postgresql_using=f"{column}::numeric(14,4)")
    op.add_column("manufacturing_production_items", sa.Column("issued_qty", sa.Numeric(14, 4), nullable=False, server_default="0"))
    op.add_column("manufacturing_production_items", sa.Column("actual_quantity", sa.Numeric(14, 4), nullable=True))
    op.add_column("manufacturing_production_items", sa.Column("returned_quantity", sa.Numeric(14, 4), nullable=False, server_default="0"))
    op.add_column("manufacturing_production_items", sa.Column("unit_of_measure", sa.String(20), nullable=True))
    op.add_column("manufacturing_production_items", sa.Column("is_optional", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("manufacturing_production_items", sa.Column("expected_wastage", sa.Numeric(14, 4), nullable=False, server_default="0"))


def downgrade() -> None:
    for column in ("expected_wastage", "is_optional", "unit_of_measure", "returned_quantity", "actual_quantity", "issued_qty"):
        op.drop_column("manufacturing_production_items", column)
    for column in ("quantity_required", "wastage_quantity", "damaged_qty", "bom_qty_per_unit"):
        op.alter_column("manufacturing_production_items", column, existing_type=sa.Numeric(14, 4), type_=sa.Integer(),
                        postgresql_using=f"round({column})::integer")
    for column in ("notes", "packaging_id", "alternative_group", "is_alternative", "is_optional", "wastage_percent"):
        op.drop_column("manufacturing_bom_items", column)
    op.alter_column("manufacturing_bom_items", "quantity_required", existing_type=sa.Numeric(14, 4), type_=sa.Integer(),
                    postgresql_using="round(quantity_required)::integer")
    op.drop_column("manufacturing_boms", "yield_percent")
    op.drop_column("manufacturing_boms", "output_quantity")
