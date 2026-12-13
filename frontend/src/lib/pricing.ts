/**
 * The one rule that prices a sale line, mirrored line for line from backend/app/modules/sales/service/unit_price.py.
 * Both are tested against the same cases (backend/tests/fixtures/unit_price_cases.json). Change one, change the other.
 *
 * Prices are rows: product, optional variant, optional package, optional branch (null = the business default), mode, and an
 * amount in whole minor units. The most specific row wins:
 *   A package line:  branch + package + mode → default + package + mode
 *                    → (at wholesale, when that missed) branch + package + retail → default + package + retail
 *                    → the branch's base retail price × units per package ("derived")
 *   A loose line:    branch + mode → default + mode → branch retail → default retail
 *   A variant looks at its own rows first, then the product's.
 * A wholesale row applies only at or above its minimum. Rows outside their validity are ignored, and branch rows count only
 * where the business switched branch prices on. Nothing is ever divided; a derived price is rounded once, half up.
 * The server prices every sale again with the same rule and refuses a different total (409).
 */

export type SaleMode = "retail" | "wholesale";
export type PriceOrigin = "branch" | "default" | "derived";

export type PriceRow = {
  id: string;
  mode: SaleMode | string;
  /** Whole minor units for ONE selling unit (one package for a package row). */
  amount: number;
  variant_id?: string | null;
  packaging_id?: string | null;
  branch_id?: string | null;
  wholesale_min_qty?: number | null;
  valid_from?: string | null;
  valid_to?: string | null;
};

export type Resolved = { amount: number; source: PriceOrigin; price_id: string };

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

/** Minor units to the amount shown and sent (RWF 11000 → 11000; USD 1250 → 12.5). */
export const toMoney = (minor: number, places: number) => roundMoney(minor / 10 ** places, places);
/** An amount to whole minor units (USD 12.5 → 1250). */
export const toMinor = (amount: number, places: number) => Math.round(roundMoney(amount, places) * 10 ** places);

const time = (value: string | Date | null | undefined) => value == null ? null : (value instanceof Date ? value : new Date(value)).getTime();

export function resolve(rows: PriceRow[], options: {
  mode?: SaleMode | string; qty?: number; branchId?: string | null; variantId?: string | null; packagingId?: string | null;
  unitsPerPackage?: number | null; at?: string | Date | null; branchPrices?: boolean;
}): Resolved | null {
  const { mode = "retail", qty = 1, branchId = null, variantId = null, packagingId = null, unitsPerPackage = null, at = null, branchPrices = true } = options;
  const now = time(at);
  const live = rows.filter(r =>
    (now == null || ((time(r.valid_from) == null || time(r.valid_from)! <= now) && (time(r.valid_to) == null || now < time(r.valid_to)!)))
    && (branchPrices || r.branch_id == null));
  const levels = variantId != null ? [variantId, null] : [null];

  const find = (packaging: string | null, branch: string | null, m: string) => {
    for (const level of levels) {
      for (const r of live) {
        if ((r.packaging_id ?? null) === packaging && (r.branch_id ?? null) === branch && r.mode === m && (r.variant_id ?? null) === level) {
          if (m === "wholesale" && r.wholesale_min_qty != null && qty < r.wholesale_min_qty) continue;
          return r;
        }
      }
    }
    return null;
  };

  const modes = mode === "wholesale" ? [mode, "retail"] : [mode];
  const branches = branchId != null ? [branchId, null] : [null];
  const lookups = modes.flatMap(m => branches.map(b => [m, b] as const));
  if (packagingId != null) {
    for (const [m, b] of lookups) {
      const r = find(packagingId, b, m);
      if (r) return { amount: r.amount, source: b != null ? "branch" : "default", price_id: r.id };
    }
    let base: PriceRow | null = null;
    for (const b of branches) if (!base) base = find(null, b, "retail");
    if (!base || unitsPerPackage == null) return null;
    return { amount: roundMoney(base.amount * unitsPerPackage, 0), source: "derived", price_id: base.id };
  }
  for (const [m, b] of lookups) {
    const r = find(null, b, m);
    if (r) return { amount: r.amount, source: b != null ? "branch" : "default", price_id: r.id };
  }
  return null;
}

// ── cart lines: intent in, prices out ─────────────────────────────────────────────────────────────────────────────────────────

/** What the till knows about a product to price it: its price rows (default and the active branch's) and its packages. */
export type PriceSource = {
  id: string;
  rows: PriceRow[];
  packages?: { id: string; units_per_package: number }[];
};

/** Rows from the older product fields, for a product the server sent without `prices` (default rows only). */
export function legacyRows(p: {
  id: string; price: number | string; wholesale_price?: number | string | null; wholesale_min_qty?: number | string | null;
  packages?: { id: string; retail_price?: number | null; wholesale_price?: number | null; wholesale_min_qty?: number | null }[];
  variants?: { id: string; price: number | string; wholesale_price?: number | string | null; wholesale_min_qty?: number | string | null }[];
}, places: number): PriceRow[] {
  const rows: PriceRow[] = [];
  const add = (id: string, mode: SaleMode, amount: unknown, extra: Partial<PriceRow> = {}) => {
    if (amount == null || amount === "" || Number(amount) <= 0) return;
    rows.push({ id, mode, amount: toMinor(Number(amount), places), ...extra });
  };
  const min = (v: unknown) => v == null || v === "" ? null : Number(v);
  add(`${p.id}:r`, "retail", p.price);
  add(`${p.id}:w`, "wholesale", p.wholesale_price, { wholesale_min_qty: min(p.wholesale_min_qty) });
  for (const v of p.variants ?? []) {
    add(`${v.id}:r`, "retail", v.price, { variant_id: v.id });
    add(`${v.id}:w`, "wholesale", v.wholesale_price, { variant_id: v.id, wholesale_min_qty: min(v.wholesale_min_qty) });
  }
  for (const k of p.packages ?? []) {
    add(`${k.id}:r`, "retail", k.retail_price, { packaging_id: k.id });
    add(`${k.id}:w`, "wholesale", k.wholesale_price, { packaging_id: k.id, wholesale_min_qty: min(k.wholesale_min_qty) });
  }
  return rows;
}

/** A cart line as the cashier meant it. `manual_price` is a price typed by hand; everything else is priced by the rule. */
export type LineIntent = {
  product_id?: string | null;
  variant_id?: string | null;
  packaging_id?: string | null;
  qty: number;
  manual_price?: number | null;
};

export type PriceContext = { mode: SaleMode; places: number; branchId?: string | null; branchPrices?: boolean };

/** The rule's price for one selling unit of a line (in money, not minor units) and where it came from; null when the product
 *  or its package isn't known (a free-text line keeps its own price). */
export function quote(line: LineIntent, product: PriceSource | undefined, ctx: PriceContext): (Resolved & { price: number }) | null {
  if (!product) return null;
  const pack = line.packaging_id ? product.packages?.find(p => p.id === line.packaging_id) : undefined;
  if (line.packaging_id && !pack) return null;
  const got = resolve(product.rows, {
    mode: ctx.mode, qty: line.qty, branchId: ctx.branchId ?? null, variantId: line.variant_id ?? null,
    packagingId: line.packaging_id ?? null, unitsPerPackage: pack?.units_per_package ?? null, branchPrices: ctx.branchPrices ?? true,
  });
  return got && { ...got, price: toMoney(got.amount, ctx.places) };
}

export function rulePrice(line: LineIntent, product: PriceSource | undefined, ctx: PriceContext): number | null {
  return quote(line, product, ctx)?.price ?? null;
}

/** Price every line: a manual price stays, every other line takes the rule's price and its source. */
export function priceLines<T extends LineIntent & { price: number; price_source?: PriceOrigin | null }>(lines: T[],
  products: Map<string, PriceSource> | Record<string, PriceSource>, ctx: PriceContext): T[] {
  const find = (id?: string | null) => !id ? undefined : products instanceof Map ? products.get(id) : products[id];
  return lines.map(line => {
    if (line.manual_price != null) return line.price === line.manual_price ? line : { ...line, price: line.manual_price };
    const got = quote(line, find(line.product_id), ctx);
    if (!got || (got.price === line.price && got.source === line.price_source)) return line;
    return { ...line, price: got.price, price_source: got.source };
  });
}

/** What the lines come to, before discounts and tax: each line's price × quantity, rounded once per line. */
export function linesTotal(lines: { price: number; qty: number }[], places: number): number {
  return roundMoney(lines.reduce((sum, line) => sum + roundMoney(line.price * line.qty, places), 0), places);
}
