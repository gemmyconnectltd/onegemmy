import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.inventory.schemas.batch import LotInput
from app.modules.inventory.schemas.brand import BrandRead
from app.modules.inventory.schemas.category import CategoryRead
from app.modules.inventory.schemas.supplier import SupplierRead
from app.modules.inventory.schemas.unit import UnitRead

VatTreatment = Literal["standard", "zero_rated", "exempt", "out_of_scope"]
NON_STANDARD = ("zero_rated", "exempt", "out_of_scope")


def _check_vat(model):
    """Zero-rated, exempt and out-of-scope need a stated reason (the legal basis), so nothing is reclassified silently."""
    if getattr(model, "vat_treatment", None) in NON_STANDARD and not (getattr(model, "vat_reason", None) or "").strip():
        raise ValueError("Give the reason (legal basis) for a zero-rated, exempt or out-of-scope product")
    return model


# What an item is for. Only finished goods and services are sold (POS, sales orders, invoices); the rest are used or lent out.
ItemType = Literal["finished_good", "raw_material", "packaging", "returnable_asset", "service"]
SALEABLE_ITEM_TYPES = frozenset({"finished_good", "service"})


class VariantCreate(BaseModel):
    sku: str | None = None
    barcode: str | None = None
    attributes: dict = {}
    price: float = 0
    cost: float = 0
    wholesale_price: float | None = None  # None = not sold at wholesale
    wholesale_min_qty: float | None = None  # least quantity at the wholesale price
    stock: float = 0
    min_stock: float = 0
    is_active: bool = True
    promo_price: float | None = None
    promo_ends_at: datetime | None = None
    vat_treatment: VatTreatment | None = None  # None = same as the product


class VariantUpdate(BaseModel):
    sku: str | None = None
    barcode: str | None = None
    attributes: dict | None = None
    price: float | None = None
    cost: float | None = None
    wholesale_price: float | None = None  # None = not sold at wholesale
    wholesale_min_qty: float | None = None  # least quantity at the wholesale price
    stock: float | None = None
    min_stock: float | None = None
    is_active: bool | None = None
    promo_price: float | None = None
    promo_ends_at: datetime | None = None
    vat_treatment: VatTreatment | None = None  # None = same as the product


class VariantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    sku: str | None
    barcode: str | None = None
    attributes: dict
    price: float
    cost: float
    wholesale_price: float | None = None  # None = not sold at wholesale
    wholesale_min_qty: float | None = None  # least quantity at the wholesale price
    stock: float
    min_stock: float
    image_url: str | None = None
    is_active: bool
    promo_price: float | None = None
    promo_ends_at: datetime | None = None
    vat_treatment: VatTreatment | None = None  # None = same as the product
    created_at: datetime | None = None
    updated_at: datetime | None = None


class VariantListRead(VariantRead):
    product_name: str | None = None
    product_sku: str | None = None


class ProductCreate(BaseModel):
    name: str
    sku: str | None = Field(default=None, max_length=100)
    barcode: str | None = Field(default=None, max_length=100)
    subcategory: str | None = Field(default=None, max_length=255)
    description: str | None = None
    image_url: str | None = None
    price: float = 0
    cost: float = 0
    wholesale_price: float | None = None  # None = not sold at wholesale
    wholesale_min_qty: float | None = None  # least quantity at the wholesale price
    stock: float = 0
    min_stock: float = 0
    is_active: bool = True
    item_type: ItemType = "finished_good"
    has_variants: bool = False
    tracks_serials: bool = False
    tracks_expiry: bool | None = None  # pharmacies: stock needs a batch and expiry date; None = on for their finished goods
    batches: list[LotInput] = Field(default=[], max_length=50)  # pharmacies: the batches of the opening stock
    sale_by_weight: bool = False
    conversion_factor: float = 1
    promo_price: float | None = None
    promo_ends_at: datetime | None = None
    vat_treatment: VatTreatment | None = None  # None = not reviewed yet (priced as standard)
    tax_code: str | None = Field(default=None, max_length=30)
    vat_reason: str | None = Field(default=None, max_length=255)

    _vat = model_validator(mode="after")(_check_vat)
    category_id: uuid.UUID | None = None
    brand_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = None
    sale_unit_id: uuid.UUID | None = None
    purchase_unit_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None


    @field_validator("sku", "barcode", "subcategory", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: object) -> object:
        return value.strip() or None if isinstance(value, str) else value


class ProductBulkLine(ProductCreate):
    """One row of a product import. `batch_number` is optional — when given,
    an InventoryBatch is created alongside the product (quantity = this row's
    stock, unit_cost = this row's cost), so pharmacy/cosmetics imports can
    carry expiry/lot tracking from the same spreadsheet instead of a second
    manual step."""
    batch_number: str | None = None
    expiry_date: date | None = None
    manufactured_date: date | None = None

    @field_validator("image_url")
    @classmethod
    def _safe_image_link(cls, value: str | None) -> str | None:
        """A picture link in an import must be a web link (https) or one of our own paths: never javascript:, data: or a file path."""
        value = (value or "").strip() or None
        if value is not None and not (value.lower().startswith("https://") or value.startswith(("/uploads/", "/static/"))):
            raise ValueError("The picture link must start with https://")
        return value


class ProductBulkCreate(BaseModel):
    items: list[ProductBulkLine]


class ProductBulkResult(BaseModel):
    created: int
    failed: int
    errors: list[str] = []
    # The new product's id for each submitted row, in order (None where that row failed), so pictures can follow their row.
    ids: list[uuid.UUID | None] = []


class ProductUpdate(BaseModel):
    name: str | None = None
    sku: str | None = Field(default=None, max_length=100)
    barcode: str | None = Field(default=None, max_length=100)
    subcategory: str | None = Field(default=None, max_length=255)
    description: str | None = None
    image_url: str | None = None
    price: float | None = None
    cost: float | None = None
    wholesale_price: float | None = None  # None = not sold at wholesale
    wholesale_min_qty: float | None = None  # least quantity at the wholesale price
    stock: float | None = None
    min_stock: float | None = None
    is_active: bool | None = None
    item_type: ItemType | None = None
    has_variants: bool | None = None
    tracks_serials: bool | None = None
    tracks_expiry: bool | None = None
    sale_by_weight: bool | None = None
    conversion_factor: float | None = None
    promo_price: float | None = None
    promo_ends_at: datetime | None = None
    vat_treatment: VatTreatment | None = None  # None = not reviewed yet (priced as standard)
    tax_code: str | None = Field(default=None, max_length=30)
    vat_reason: str | None = Field(default=None, max_length=255)

    _vat = model_validator(mode="after")(_check_vat)
    category_id: uuid.UUID | None = None
    brand_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = None
    sale_unit_id: uuid.UUID | None = None
    purchase_unit_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None


    @field_validator("sku", "barcode", "subcategory", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: object) -> object:
        return value.strip() or None if isinstance(value, str) else value


class RestockRequest(BaseModel):
    qty: float = Field(ge=0, allow_inf_nan=False)
    mode: Literal["restock", "adjust"] = "restock"  # "restock" | "adjust"
    warehouse_id: uuid.UUID | None = None  # with warehouses: which of the branch's warehouses the count or delivery is for
    reason: str | None = None
    notes: str | None = None
    batches: list[LotInput] = Field(default=[], max_length=50)  # pharmacies: the batches of this delivery


class OpeningStockEntry(BaseModel):
    branch_id: uuid.UUID
    packaging_id: uuid.UUID | None = None  # counted in this package (3 Carton); blank = the base unit
    quantity: float = Field(gt=0, allow_inf_nan=False)
    batches: list[LotInput] = Field(default=[], max_length=50)  # in the same unit as the quantity


class OpeningStockRequest(BaseModel):
    entries: list[OpeningStockEntry] = Field(min_length=1, max_length=200)


class PackageRead(BaseModel):
    """One package of the product (Carton = 6 pieces), with its exact prices; stock is always in the base unit."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    unit_id: uuid.UUID | None = None
    units_per_package: float
    barcode: str | None = None
    retail_price: float | None = None
    wholesale_price: float | None = None
    wholesale_min_qty: float | None = None
    is_purchase_default: bool = False
    can_sell: bool = True
    can_purchase: bool = True


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    # The till (for_sale): a product made when sold has no stock of its own; `stock` is then how many its materials make, the material
    # that runs out first, and why it can't be sold at all (no approved recipe…).
    made_at_sale: bool = False
    limiting_material: str | None = None
    unavailable_reason: str | None = None
    all_expired: bool = False  # a pharmacy's till: there is stock, but every batch of it is past its expiry date
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    sku: str | None
    barcode: str | None = None
    subcategory: str | None = None
    description: str | None
    image_url: str | None
    price: float
    cost: float
    wholesale_price: float | None = None  # None = not sold at wholesale
    wholesale_min_qty: float | None = None  # least quantity at the wholesale price
    stock: float
    min_stock: float
    is_active: bool
    item_type: str = "finished_good"
    has_variants: bool
    tracks_serials: bool = False
    tracks_expiry: bool = False
    sale_by_weight: bool = False
    conversion_factor: float = 1
    promo_price: float | None = None
    promo_ends_at: datetime | None = None
    vat_treatment: str | None = None
    tax_code: str | None = None
    vat_reason: str | None = None
    vat_reviewed_at: datetime | None = None
    category_id: uuid.UUID | None
    brand_id: uuid.UUID | None
    unit_id: uuid.UUID | None
    sale_unit_id: uuid.UUID | None
    purchase_unit_id: uuid.UUID | None
    supplier_id: uuid.UUID | None
    category: CategoryRead | None = None
    brand: BrandRead | None = None
    unit: UnitRead | None = None
    sale_unit: UnitRead | None = None
    purchase_unit: UnitRead | None = None
    supplier: SupplierRead | None = None
    variants: list[VariantRead] = []
    packages: list[PackageRead] = []  # active packages, largest first
    # Set by a barcode scan that matched one of the packages (the till adds that package).
    scanned_package_id: uuid.UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    # Set only on the till's list for a business with branch prices: price is then this branch's price.
    default_price: float | None = None
    branch_price: bool = False
    # Set only on the till's list: the price rows (defaults and this branch's, amounts in minor units) the till prices with.
    prices: list[dict] = []
    # Set only with ?per_branch=true: quantity and status per branch ({branch_id, quantity, status}), how many branches hold it,
    # the branches where it is out, and whether it is low or out anywhere.
    branch_stock: list[dict] | None = None
    held_in: int | None = None
    out_in: list[str] | None = None
    low_in_any: bool | None = None


class VatClassification(BaseModel):
    """Classify many products at once (Product Management bulk action)."""
    product_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    vat_treatment: VatTreatment
    tax_code: str | None = Field(default=None, max_length=30)
    vat_reason: str | None = Field(default=None, max_length=255)

    _vat = model_validator(mode="after")(_check_vat)
