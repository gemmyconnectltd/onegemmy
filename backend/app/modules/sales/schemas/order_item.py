import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator


class OrderItemCreate(BaseModel):
    product_id: uuid.UUID | None = None
    variant_id: uuid.UUID | None = None
    product_name: str
    sku: str | None = None
    variant_attributes: dict | None = None
    unit_price: float = Field(ge=0, allow_inf_nan=False)
    quantity: float = Field(default=1, gt=0, allow_inf_nan=False)
    discount: float = Field(default=0, ge=0, allow_inf_nan=False)
    serial_ids: list[uuid.UUID] | None = None
    # A batch picked by hand; otherwise released batches are used first-expiry-first-out.
    batch_id: uuid.UUID | None = None
    # Selling by the package (e.g. 1 Carton of 6). The server sets the base quantity (package_quantity × its size), the exact package
    # price and the snapshot below; `quantity` is then the base quantity. Without it the line is in the product's base unit.
    packaging_id: uuid.UUID | None = None
    package_quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    # Set by the server only (any value sent is replaced).
    unit_name: str | None = None
    units_per_package: float | None = None
    package_price: float | None = None
    # A price typed by the cashier (POS). Every other POS line is priced by the server (unit_price.resolve_unit_price) and the
    # unit_price sent is ignored; a manual price still meets the cost floor and the price-override rule.
    manual_price: bool = False
    # Set by the server only: the price row used, where the price came from (branch, default, derived, manual) and, for a line
    # priced by hand, the price the rule gives (for the override checks).
    price_id: uuid.UUID | None = None
    price_source: str | None = None
    list_price: float | None = None
    # Manufacturers: the sale option this unit is sold with (Refill / New container). The server sets its price, name and type.
    sale_option_id: uuid.UUID | None = None
    # Set by the server only (any value sent is replaced).
    sale_option_name: str | None = None
    sale_option_kind: str | None = None
    sale_option_price: float | None = None
    sale_option_cost: float | None = None

    @model_validator(mode="after")
    def compute_line_total(self):
        self.line_total = round((self.unit_price * self.quantity) - self.discount, 2)
        if self.line_total < 0:
            raise ValueError("The line discount cannot exceed its value")
        return self

    line_total: float = 0


class OrderItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    product_id: uuid.UUID | None
    variant_id: uuid.UUID | None
    product_name: str
    sku: str | None
    variant_attributes: dict | None
    unit_price: float
    quantity: float
    discount: float
    requested_batch_id: uuid.UUID | None = None
    unit: str | None = None  # the product's unit ("Pcs"), filled in for single-order reads (printed documents)
    line_total: float
    cost_at_sale: float | None = None
    # VAT snapshot frozen when the line was priced (None on documents from before line-level VAT).
    tax_treatment: str | None = None
    tax_code: str | None = None
    tax_rate: float | None = None
    taxable_base: float | None = None
    tax_amount: float | None = None
    # Sold by the package: what was sold, as sold (quantity above is in base units).
    packaging_id: uuid.UUID | None = None
    unit_name: str | None = None
    units_per_package: float | None = None
    package_quantity: float | None = None
    package_price: float | None = None
    # Where the price came from: branch, default, derived (a package priced from its base units) or manual.
    price_id: uuid.UUID | None = None
    price_source: str | None = None
    # Sold with a manufacturing sale option: which one, as it was at the sale.
    sale_option_id: uuid.UUID | None = None
    sale_option_name: str | None = None
    sale_option_kind: str | None = None
    sale_option_materials: dict | None = None
    materials_cost_at_sale: float | None = None
    created_at: datetime | None = None

    @computed_field
    @property
    def base_qty(self) -> float:
        """The quantity in the product's base unit (stock, cost, returns). Same as quantity; named for readers of package lines."""
        return self.quantity
