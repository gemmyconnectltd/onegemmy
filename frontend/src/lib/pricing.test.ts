import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { currencyPlaces, linesTotal, priceLines, resolveUnitPrice, type PriceSource, type SaleMode } from "./pricing";

type Case = { name: string; rule: string; currency: string; mode: string; qty: number; base_retail: number; base_wholesale: number | null;
  base_wholesale_min: number | null; packaging: { units_per_package: number; retail_price: number | null; wholesale_price: number | null; wholesale_min_qty: number | null } | null;
  expected: number };
// The same cases the backend runs (backend/tests/fixtures/unit_price_cases.json), read at test time.
const fixture = JSON.parse(readFileSync(new URL("../../../backend/tests/fixtures/unit_price_cases.json", import.meta.url), "utf8")) as { cases: Case[] };

const resolve = (c: Case) => resolveUnitPrice({
  baseRetail: c.base_retail, baseWholesale: c.base_wholesale, baseWholesaleMin: c.base_wholesale_min,
  packaging: c.packaging, mode: c.mode as SaleMode, qty: c.qty, places: currencyPlaces(c.currency),
});

describe("resolveUnitPrice: the cases shared with the backend", () => {
  it.each(fixture.cases.map(c => [c.name, c] as const))("%s", (_, c) => {
    expect(resolve(c)).toBe(c.expected);
  });
  it("covers every rule", () => {
    expect(new Set(fixture.cases.map(c => c.rule))).toEqual(new Set(["a", "b", "c", "d", "e"]));
  });
  it("gives whole francs for RWF", () => {
    for (const c of fixture.cases.filter(c => c.currency === "RWF")) expect(Number.isInteger(resolve(c))).toBe(true);
  });
});

// The production test items (Depot Technologies, 13 Dec 2026). The foil carton has a 10,000 wholesale price here.
const catalogue: Record<string, PriceSource> = {
  paper: { id: "paper", price: 1000, wholesale_price: null, wholesale_min_qty: null,
    packages: [{ id: "bundle", units_per_package: 30, retail_price: null, wholesale_price: 27000, wholesale_min_qty: 1 }] },
  foil: { id: "foil", price: 2000, wholesale_price: null, wholesale_min_qty: null,
    packages: [{ id: "carton", units_per_package: 6, retail_price: 11000, wholesale_price: 10000, wholesale_min_qty: 1 }] },
  cups: { id: "cups", price: 100, wholesale_price: null, wholesale_min_qty: null,
    packages: [{ id: "pack", units_per_package: 50, retail_price: 4500, wholesale_price: null, wholesale_min_qty: null }] },
};

describe("the cart reprices on every mode switch", () => {
  it("goes 42,100 → 38,100 → 42,100 and never prices a package as one unit", () => {
    // Started in Wholesale, as on production: 1 Bundle, 1 Carton and 11 loose cups (50+ cups in stock).
    let cart = [
      { product_id: "paper", packaging_id: "bundle", qty: 1, price: 0 },
      { product_id: "foil", packaging_id: "carton", qty: 1, price: 0 },
      { product_id: "cups", packaging_id: null, qty: 11, price: 0 },
    ];
    cart = priceLines(cart, catalogue, "retail", 0);
    expect(linesTotal(cart, 0)).toBe(42100);
    cart = priceLines(cart, catalogue, "wholesale", 0);
    expect(linesTotal(cart, 0)).toBe(38100);
    cart = priceLines(cart, catalogue, "retail", 0);
    expect(linesTotal(cart, 0)).toBe(42100);  // the bug showed 4,100: the bundle at 1,000 and the carton at 2,000
    expect(cart.map(l => l.price)).toEqual([30000, 11000, 100]);
  });

  it("keeps a manual price through a switch", () => {
    const cart = priceLines([{ product_id: "cups", qty: 2, price: 120, manual_price: 120 }], catalogue, "wholesale", 0);
    expect(cart[0].price).toBe(120);
  });

  it("prices a loose kg at retail when there is no loose wholesale price (never 27,000 / 30 = 900)", () => {
    const [line] = priceLines([{ product_id: "paper", qty: 1, price: 900 }], catalogue, "wholesale", 0);
    expect(line.price).toBe(1000);
  });
});
