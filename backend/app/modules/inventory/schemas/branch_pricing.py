import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class BranchSettingIn(BaseModel):
    """How one branch sells a product. ``price`` None = the product's default price. Prices are checked by the service
    (above zero, not below cost) so the message can name the branch and the amounts."""
    branch_id: uuid.UUID
    is_available: bool = True
    price: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    # Wholesale in this branch: None = the product's wholesale price. Left out of the request = left as it is.
    wholesale_price: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    keep_price: bool = False  # change only whether it is sold there; its branch price stays as it is


class ProductBranchesUpdate(BaseModel):
    branches: list[BranchSettingIn] = Field(min_length=1, max_length=100)


class BranchPriceChange(BranchSettingIn):
    product_id: uuid.UUID


class BranchPricesUpdate(BaseModel):
    changes: list[BranchPriceChange] = Field(min_length=1, max_length=500)


class BranchVisibilityUpdate(BaseModel):
    """Show or hide several products in one branch (the products list's bulk action)."""
    product_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    branch_id: uuid.UUID
    visible: bool


class BranchPricingSwitch(BaseModel):
    enabled: bool


class VariantBranchChange(BaseModel):
    """How one branch sells one variant. ``price`` None = the variant's own price. Checked by the service (above zero, not below
    the variant's cost) so the message can name the variant, the branch and the amounts."""
    variant_id: uuid.UUID
    branch_id: uuid.UUID
    is_available: bool = True
    price: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    wholesale_price: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)  # left out = left as it is


class VariantBranchesUpdate(BaseModel):
    changes: list[VariantBranchChange] = Field(min_length=1, max_length=1000)


class BulkPriceChange(BaseModel):
    """Many products (and/or chosen variants) × chosen branches. A product with variants means all its variants unless some of
    them are listed in ``variant_ids``. ``preview`` = list what would change without saving."""
    product_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    variant_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    branch_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    # Which price list a price change applies to: retail (the selling price) or wholesale.
    channel: Literal["retail", "wholesale"] = "retail"
    action: Literal["set", "increase_pct", "decrease_pct", "increase_amount", "decrease_amount", "reset", "available", "unavailable"]
    value: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    preview: bool = True
