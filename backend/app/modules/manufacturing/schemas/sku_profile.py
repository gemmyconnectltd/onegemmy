import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MakeMode = Literal["ahead", "at_sale"]
ContainerModel = Literal[
    "non_returnable", "returnable", "company_owned", "franchise_owned", "customer_owned"
]


class SkuProfileCreate(BaseModel):
    product_id: uuid.UUID
    nominal_volume_ml: Decimal | None = Field(default=None, ge=0)
    packaging_type: str | None = None
    container_model: ContainerModel = "non_returnable"
    is_returnable: bool = False
    container_asset_type: str | None = None
    batch_tracking: bool = True
    expiry_policy_days: int | None = Field(default=None, ge=0)
    quality_spec_ref: str | None = None
    default_bom_id: uuid.UUID | None = None
    refill_product_id: uuid.UUID | None = None
    make_mode: MakeMode = "ahead"
    notes: str | None = None
    is_active: bool = True


class SkuProfileUpdate(BaseModel):
    nominal_volume_ml: Decimal | None = Field(default=None, ge=0)
    packaging_type: str | None = None
    container_model: ContainerModel | None = None
    is_returnable: bool | None = None
    container_asset_type: str | None = None
    batch_tracking: bool | None = None
    expiry_policy_days: int | None = Field(default=None, ge=0)
    quality_spec_ref: str | None = None
    default_bom_id: uuid.UUID | None = None
    refill_product_id: uuid.UUID | None = None
    make_mode: MakeMode | None = None
    notes: str | None = None
    is_active: bool | None = None


class SkuProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    product_id: uuid.UUID
    product_name: str | None = None
    sku: str | None = None
    nominal_volume_ml: Decimal | None = None
    packaging_type: str | None = None
    container_model: str
    is_returnable: bool
    container_asset_type: str | None = None
    batch_tracking: bool
    expiry_policy_days: int | None = None
    quality_spec_ref: str | None = None
    default_bom_id: uuid.UUID | None = None
    refill_product_id: uuid.UUID | None = None
    refill_product_name: str | None = None
    make_mode: str = "ahead"
    # Linked as a refill (another product's "Also sold as a refill") but still made ahead and without an approved recipe.
    needs_recipe: bool = False
    has_approved_recipe: bool = False
    notes: str | None = None
    is_active: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None
