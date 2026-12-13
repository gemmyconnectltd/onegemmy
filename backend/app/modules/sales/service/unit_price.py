"""The one rule that prices a sale line, mirrored line for line in frontend/src/lib/pricing.ts.

Both sides are tested against the same cases (backend/tests/fixtures/unit_price_cases.json). Change one, change the other.

Price of ONE selling unit (a loose base unit, or one whole package), in order:
  a. a package, at wholesale, with its own wholesale price, and the quantity at least its minimum → that price
  b. a package with its own retail price → that price
  c. a package → the base retail price × units per package
  d. loose, at wholesale, with a wholesale price, and the quantity at least its minimum → that price
  e. loose → the base retail price
Nothing is ever divided: a package price never becomes a per-unit price. The result is rounded once, to the currency's minor
units (RWF has none, so RWF prices are whole numbers).

Incident (13 Dec 2026, production): switching a cart from Wholesale to Retail priced a Bundle of 30 kg as one kg, so a sale of
RWF 42,100 showed RWF 4,100. Every price on the till and at checkout now comes from this function.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.core.currency import decimal_places


@dataclass(frozen=True)
class PackPrices:
    units_per_package: Decimal
    retail_price: Decimal | None = None
    wholesale_price: Decimal | None = None
    wholesale_min_qty: Decimal | None = None


def _d(value) -> Decimal | None:
    return None if value is None else value if isinstance(value, Decimal) else Decimal(str(value))


def round_money(amount, currency: str | None = None, places: int | None = None) -> Decimal:
    """Round once, half up, to the currency's minor units (RWF 0, USD 2, KWD 3)."""
    exp = places if places is not None else decimal_places(currency or "RWF")
    return _d(amount).quantize(Decimal(1).scaleb(-exp), rounding=ROUND_HALF_UP)


def _meets(qty, minimum) -> bool:
    return minimum is None or _d(qty) >= _d(minimum)


def resolve_unit_price(*, base_retail, base_wholesale=None, base_wholesale_min=None, packaging: PackPrices | None = None,
                       mode: str = "retail", qty=1, currency: str | None = None, places: int | None = None) -> Decimal:
    """The price of one selling unit (`qty` is counted in that unit: packages for a package line). See the module notes."""
    wholesale = mode == "wholesale"
    if packaging is not None:
        if wholesale and packaging.wholesale_price is not None and _meets(qty, packaging.wholesale_min_qty):
            price = _d(packaging.wholesale_price)                                    # a
        elif packaging.retail_price is not None:
            price = _d(packaging.retail_price)                                       # b
        else:
            price = _d(base_retail) * _d(packaging.units_per_package)                # c
    elif wholesale and base_wholesale is not None and _meets(qty, base_wholesale_min):
        price = _d(base_wholesale)                                                   # d
    else:
        price = _d(base_retail)                                                      # e
    return round_money(price, currency, places)


def pack_prices(pack) -> PackPrices:
    """The resolver's view of a ProductPackaging row."""
    return PackPrices(units_per_package=_d(pack.units_per_package), retail_price=_d(pack.retail_price),
                      wholesale_price=_d(pack.wholesale_price), wholesale_min_qty=_d(pack.wholesale_min_qty))
