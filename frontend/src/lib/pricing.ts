/**
 * The one rule that prices a sale line, mirrored line for line from backend/app/modules/sales/service/unit_price.py.
 * Both are tested against the same cases (backend/tests/fixtures/unit_price_cases.json). Change one, change the other.
 *
 * Price of ONE selling unit (a loose base unit, or one whole package), in order:
 *   a. a package, at wholesale, with its own wholesale price, and the quantity at least its minimum → that price
 *   b. a package with its own retail price → that price
 *   c. a package → the base retail price × units per package
 *   d. loose, at wholesale, with a wholesale price, and the quantity at least its minimum → that price
 *   e. loose → the base retail price
 * Nothing is ever divided: a package price never becomes a per-unit price. Rounded once, to the currency's minor units
 * (RWF has none). The server prices every sale again with the same rule and refuses a different total (409).
 */

export type SaleMode = "retail" | "wholesale";

export type PackPrices = {
  units_per_package: number;
  retail_price: number | null;
  wholesale_price: number | null;
  wholesale_min_qty: number | null;
};

/** Decimal places of a currency (ISO 4217 minor units): RWF 0, USD 2, KWD 3. */
export function currencyPlaces(code: string): number {
  try {
    return new Intl.NumberFormat("en-US", { style: "currency", currency: code }).resolvedOptions().maximumFractionDigits ?? 2;
  } catch {
    return 2;
  }
}

/** Round half up to `places` decimals, without binary drift (1.005 → 1.01). */
export function roundMoney(amount: number, places: number): number {
  const sign = amount < 0 ? -1 : 1;
  const shifted = Number(`${Math.abs(amount)}e${places}`);
  // 2.5099999999999998 × 100 is 250.99999999999997: treat anything within a millionth of the next step as that step.
  const rounded = Math.round(shifted + 1e-6);
  return sign * Number(`${rounded}e-${places}`);
}

const meets = (qty: number, minimum: number | null | undefined) => minimum == null || qty >= minimum;

export function resolveUnitPrice(input: {
  baseRetail: number;
  baseWholesale?: number | null;
  baseWholesaleMin?: number | null;
  packaging?: PackPrices | null;
  mode: SaleMode;
  qty: number;
  places: number;
}): number {
  const { baseRetail, baseWholesale = null, baseWholesaleMin = null, packaging = null, mode, qty, places } = input;
  const wholesale = mode === "wholesale";
  let price: number;
  if (packaging) {
    if (wholesale && packaging.wholesale_price != null && meets(qty, packaging.wholesale_min_qty)) price = packaging.wholesale_price;   // a
    else if (packaging.retail_price != null) price = packaging.retail_price;                                                            // b
    else price = baseRetail * packaging.units_per_package;                                                                             // c
  } else if (wholesale && baseWholesale != null && meets(qty, baseWholesaleMin)) {
    price = baseWholesale;                                                                                                             // d
  } else {
    price = baseRetail;                                                                                                                // e
  }
  return roundMoney(price, places);
}

// ── cart lines: intent in, prices out ─────────────────────────────────────────────────────────────────────────────────────────

/** What the till knows about a product to price it (base unit prices and its packages). */
export type PriceSource = {
  id: string;
  price: number;
  /** The loose (base unit) wholesale price; null when there is none. */
  wholesale_price: number | null;
  wholesale_min_qty: number | null;
  packages?: (PackPrices & { id: string })[];
  variants?: { id: string; price: number; wholesale_price: number | null; wholesale_min_qty: number | null }[];
};

/** A cart line as the cashier meant it. `manual_price` is a price typed by hand; everything else is priced by the rule. */
export type LineIntent = {
  product_id?: string | null;
  variant_id?: string | null;
  packaging_id?: string | null;
  qty: number;
  manual_price?: number | null;
};

/** The rule's price for a line, or null when the product isn't known (a free-text line keeps its own price). */
export function rulePrice(line: LineIntent, product: PriceSource | undefined, mode: SaleMode, places: number): number | null {
  if (!product) return null;
  if (line.packaging_id) {
    const pack = product.packages?.find(p => p.id === line.packaging_id);
    if (!pack) return null;
    return resolveUnitPrice({ baseRetail: product.price, packaging: pack, mode, qty: line.qty, places });
  }
  const variant = line.variant_id ? product.variants?.find(v => v.id === line.variant_id) : undefined;
  if (line.variant_id && !variant) return null;
  return resolveUnitPrice({
    baseRetail: variant ? variant.price : product.price,
    baseWholesale: variant ? (variant.wholesale_price ?? product.wholesale_price) : product.wholesale_price,
    baseWholesaleMin: variant ? (variant.wholesale_min_qty ?? product.wholesale_min_qty) : product.wholesale_min_qty,
    mode, qty: line.qty, places,
  });
}

/** Price every line for a mode: a manual price stays, every other line takes the rule's price. */
export function priceLines<T extends LineIntent & { price: number }>(lines: T[], products: Map<string, PriceSource> | Record<string, PriceSource>,
  mode: SaleMode, places: number): T[] {
  const find = (id?: string | null) => !id ? undefined : products instanceof Map ? products.get(id) : products[id];
  return lines.map(line => {
    if (line.manual_price != null) return line.price === line.manual_price ? line : { ...line, price: line.manual_price };
    const price = rulePrice(line, find(line.product_id), mode, places);
    return price == null || price === line.price ? line : { ...line, price };
  });
}

/** What the lines come to, before discounts and tax: each line's price × quantity, rounded once per line. */
export function linesTotal(lines: { price: number; qty: number }[], places: number): number {
  return roundMoney(lines.reduce((sum, line) => sum + roundMoney(line.price * line.qty, places), 0), places);
}
