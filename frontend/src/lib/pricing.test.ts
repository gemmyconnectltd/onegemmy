import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { currencyPlaces, linesTotal, priceLines, resolve, type PriceOrigin, type PriceRow, type PriceSource, type SaleMode } from "./pricing";

type FixtureRow = { id: string; mode: string; amount: number; pkg?: string; branch?: string; variant?: string; min?: number; valid_from?: string; valid_to?: string };
type Case = { name: string; rows: FixtureRow[]; mode: string; qty: number; branch: string | null; packaging: string | null; units_per_package: number | null;
  variant: string | null; at: string | null; branch_prices: boolean; currency: string; expected: { amount: number; source: string; price_id: string } | null };
// The same cases the backend runs (backend/tests/fixtures/unit_price_cases.json), read at test time.
const fixture = JSON.parse(readFileSync(new URL("../../../backend/tests/fixtures/unit_price_cases.json", import.meta.url), "utf8")) as { cases: Case[] };

const row = (r: FixtureRow): PriceRow => ({ id: r.id, mode: r.mode, amount: r.amount, packaging_id: r.pkg ?? null, branch_id: r.branch ?? null,
  variant_id: r.variant ?? null, wholesale_min_qty: r.min ?? null, valid_from: r.valid_from ?? null, valid_to: r.valid_to ?? null });
const run = (c: Case) => resolve(c.rows.map(row), { mode: c.mode, qty: c.qty, branchId: c.branch, variantId: c.variant, packagingId: c.packaging,
  unitsPerPackage: c.units_per_package, at: c.at, branchPrices: c.branch_prices });

describe("resolve: the cases shared with the backend", () => {
  it.each(fixture.cases.map(c => [c.name, c] as const))("%s", (_, c) => {
    expect(run(c)).toEqual(c.expected);
  });
  it("covers every source", () => {
    expect(new Set(fixture.cases.flatMap(c => c.expected ? [c.expected.source] : []))).toEqual(new Set(["branch", "default", "derived"]));
  });
  it("gives whole minor units", () => {
    for (const c of fixture.cases) if (c.expected) expect(Number.isInteger(run(c)!.amount)).toBe(true);
  });
});

// The use case: Paper (kg) 1,000 with Bundle = 30 kg at 27,000 wholesale (min 1); Foil Carton of 6 at 11,000, 11,500 in Kigali;
// Cups Pack of 50 at 4,500.
const catalogue: Record<string, PriceSource> = {
  paper: { id: "paper", packages: [{ id: "bundle", units_per_package: 30 }], rows: [
    { id: "p-kg", mode: "retail", amount: 1000 },
    { id: "p-bundle-w", mode: "wholesale", amount: 27000, packaging_id: "bundle", wholesale_min_qty: 1 },
  ] },
  foil: { id: "foil", packages: [{ id: "carton", units_per_package: 6 }], rows: [
    { id: "f-pc", mode: "retail", amount: 2000 },
    { id: "f-carton", mode: "retail", amount: 11000, packaging_id: "carton" },
    { id: "f-carton-kgl", mode: "retail", amount: 11500, packaging_id: "carton", branch_id: "kigali" },
  ] },
  cups: { id: "cups", packages: [{ id: "pack", units_per_package: 50 }], rows: [
    { id: "c-pc", mode: "retail", amount: 100 },
    { id: "c-pack", mode: "retail", amount: 4500, packaging_id: "pack" },
  ] },
};
const at = (mode: SaleMode, branchId = "main") => ({ mode, places: 0, branchId });

describe("the cart reprices on every mode and branch switch", () => {
  it("1 Bundle, 1 Carton, 1 Pack, 1 kg at Main: 46,500 → 43,500 → 46,500; Kigali adds 500", () => {
    type Line = { product_id: string; packaging_id: string | null; qty: number; price: number; price_source?: PriceOrigin | null };
    let cart: Line[] = [
      { product_id: "paper", packaging_id: "bundle", qty: 1, price: 0 },
      { product_id: "foil", packaging_id: "carton", qty: 1, price: 0 },
      { product_id: "cups", packaging_id: "pack", qty: 1, price: 0 },
      { product_id: "paper", packaging_id: null, qty: 1, price: 0 },
    ];
    cart = priceLines(cart, catalogue, at("retail"));
    expect(linesTotal(cart, 0)).toBe(46500);
    cart = priceLines(cart, catalogue, at("wholesale"));
    expect(linesTotal(cart, 0)).toBe(43500);
    cart = priceLines(cart, catalogue, at("retail"));
    expect(linesTotal(cart, 0)).toBe(46500);
    expect(cart.map(l => l.price)).toEqual([30000, 11000, 4500, 1000]);
    const kigali = priceLines(cart, catalogue, at("retail", "kigali"));
    expect(linesTotal(kigali, 0)).toBe(47000);
    expect(kigali[1]).toMatchObject({ price: 11500, price_source: "branch" });
    expect(kigali[0].price_source).toBe("derived");
  });

  it("keeps a manual price through a switch", () => {
    const cart = priceLines([{ product_id: "cups", qty: 2, price: 120, manual_price: 120 }], catalogue, at("wholesale"));
    expect(cart[0].price).toBe(120);
  });

  it("prices a loose kg at retail when there is no loose wholesale price (never 27,000 / 30 = 900)", () => {
    const [line] = priceLines([{ product_id: "paper", qty: 1, price: 900 }], catalogue, at("wholesale"));
    expect(line.price).toBe(1000);
  });

  it("converts minor units for a currency with cents", () => {
    const usd: PriceSource = { id: "x", rows: [{ id: "x", mode: "retail", amount: 1250 }] };
    const [line] = priceLines([{ product_id: "x", qty: 1, price: 0 }], { x: usd }, { mode: "retail", places: currencyPlaces("USD") });
    expect(line.price).toBe(12.5);
  });
});
