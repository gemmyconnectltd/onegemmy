"""The one rule that prices a sale line, mirrored line for line in frontend/src/lib/pricing.ts.

Both are tested against the same cases (backend/tests/fixtures/unit_price_cases.json). Change one, change the other.

Prices are rows (inventory_prices): product, optional variant, optional package, optional branch (None = the business default),
mode, amount in whole minor units. A row's wholesale minimum counts the row's own selling unit (packages for a package row).
The most specific row wins:

  A package line:   branch + package + mode → default + package + mode
                    → (at wholesale, when that missed) branch + package + retail → default + package + retail
                    → the branch's base retail price × units per package (source "derived")
  A loose line:     branch + mode → default + mode → branch retail → default retail
  A variant looks at its own rows first, then the product's.

A wholesale row applies only at or above its minimum; below it the line falls through to retail. Rows outside their valid_from /
valid_to are ignored, and branch rows only count where the business switched branch prices on. Nothing is ever divided; a
derived package price is rounded once, half up, to whole minor units.

Incident (13 Dec 2026, production): switching Wholesale → Retail priced a Bundle of 30 kg as one kg. Every price on the till and
at checkout comes from this function.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class PriceRow:
    id: object
    mode: str
    amount: int
    variant_id: object = None
    packaging_id: object = None
    branch_id: object = None
    wholesale_min_qty: Decimal | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None

    @classmethod
    def of(cls, row) -> PriceRow:
        return cls(id=row.id, mode=row.mode, amount=int(row.amount), variant_id=row.variant_id, packaging_id=row.packaging_id,
                   branch_id=row.branch_id, wholesale_min_qty=None if row.wholesale_min_qty is None else Decimal(str(row.wholesale_min_qty)),
                   valid_from=row.valid_from, valid_to=row.valid_to)


@dataclass(frozen=True)
class Resolved:
    amount: int          # whole minor units for ONE selling unit (one package for a package line)
    source: str          # branch | default | derived
    price_id: object     # the row used (for "derived", the base row multiplied)


def _d(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def resolve(rows, *, mode: str = "retail", qty=1, branch_id=None, variant_id=None, packaging_id=None, units_per_package=None,
            at: datetime | None = None, branch_prices: bool = True) -> Resolved | None:
    """The price of one selling unit of one product. `rows` are that product's rows (default and this branch's); `qty` counts
    the selling unit. None when the product has no price at all."""
    live = [r for r in rows
            if (at is None or ((r.valid_from is None or r.valid_from <= at) and (r.valid_to is None or at < r.valid_to)))
            and (branch_prices or r.branch_id is None)]
    quantity = _d(qty)
    levels = [variant_id, None] if variant_id is not None else [None]

    def find(packaging, branch, m):
        for level in levels:
            for r in live:
                if r.packaging_id == packaging and r.branch_id == branch and r.mode == m and r.variant_id == level:
                    if m == "wholesale" and r.wholesale_min_qty is not None and quantity < r.wholesale_min_qty:
                        continue
                    return r
        return None

    modes = [mode] + (["retail"] if mode == "wholesale" else [])
    branches = [branch_id, None] if branch_id is not None else [None]
    lookups = [(m, b) for m in modes for b in branches]
    if packaging_id is not None:
        for m, b in lookups:
            r = find(packaging_id, b, m)
            if r is not None:
                return Resolved(r.amount, "branch" if b is not None else "default", r.id)
        base = next((r for b in branches if (r := find(None, b, "retail")) is not None), None)
        if base is None or units_per_package is None:
            return None
        amount = int((_d(base.amount) * _d(units_per_package)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        return Resolved(amount, "derived", base.id)
    for m, b in lookups:
        r = find(None, b, m)
        if r is not None:
            return Resolved(r.amount, "branch" if b is not None else "default", r.id)
    return None


def to_money(amount_minor: int, places: int) -> Decimal:
    """Minor units to the currency amount stored on documents (RWF 11000 → 11000; USD 1250 → 12.50)."""
    return (Decimal(amount_minor) / (Decimal(10) ** places)).quantize(Decimal(1).scaleb(-places))
