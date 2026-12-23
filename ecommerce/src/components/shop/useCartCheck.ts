"use client";

import { useEffect, useState } from "react";
import { ApiError, clientFetch, type ProductDetail } from "@/lib/api";
import { useShop, type CartLine } from "./ShopContext";

export type LineIssue = "gone" | "out" | "reduced" | "price";

/** Checks the cart against the shop now: current prices and stock. Lines are updated in place (price, what can be ordered)
 *  and each change is reported, so the customer sees it before placing the order. The server checks again on submit. */
export function useCartCheck() {
  const { shop, lines, ready, replace } = useShop();
  const [issues, setIssues] = useState<Record<string, LineIssue>>({});
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const ids = [...new Set(lines.map((l) => l.product_id))].sort().join(",");

  useEffect(() => {
    if (!ready) return;
    let stale = false;
    (async () => {
      setChecking(true);
      setError(null);
      const found = new Map<string, ProductDetail | null>();
      try {
        await Promise.all(ids.split(",").filter(Boolean).map(async (id) => {
          try { found.set(id, await clientFetch<ProductDetail>(`${encodeURIComponent(shop.slug)}/products/${id}`)); }
          catch (e) { if (e instanceof ApiError && e.status === 404) found.set(id, null); else throw e; }
        }));
      } catch (e) {
        if (!stale) { setError(e instanceof Error ? e.message : "The cart couldn't be checked."); setChecking(false); }
        return;
      }
      if (stale) return;
      const next: Record<string, LineIssue> = {};
      const updated = lines.map((line): CartLine => {
        const p = found.get(line.product_id);
        if (!p) { next[line.key] = "gone"; return { ...line, max: 0 }; }
        let price: number | null; let max: number | null;
        if (line.variant_id) {
          const v = p.variants.find((x) => x.id === line.variant_id);
          price = v?.price ?? null; max = v ? v.available : 0;
        } else if (line.packaging_id) {
          const pack = p.packages_detail.find((x) => x.id === line.packaging_id);
          price = pack?.price ?? null; max = !pack ? 0 : p.available == null ? null : Math.floor(p.available / pack.units_per_package);
        } else { price = p.has_variants ? null : p.price; max = p.available; }
        if (price == null) { next[line.key] = "gone"; return { ...line, max: 0 }; }
        if (max === 0) { next[line.key] = "out"; return { ...line, price, max }; }
        let quantity = line.quantity;
        if (max != null && quantity > max) { quantity = max; next[line.key] = "reduced"; }
        if (Math.abs(price - line.price) > 1e-9) next[line.key] ??= "price";
        return { ...line, price, max, quantity };
      });
      setIssues(next);
      if (JSON.stringify(updated) !== JSON.stringify(lines)) replace(updated);
      setChecking(false);
    })();
    return () => { stale = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- re-check when the products in the cart change, not on every quantity change
  }, [ready, ids, shop.slug]);

  const blocked = lines.some((l) => issues[l.key] === "gone" || issues[l.key] === "out");
  return { issues, checking: !ready || checking, error, blocked };
}

export const ISSUE_TEXT: Record<LineIssue, string> = {
  gone: "No longer sold online. Remove it to continue.",
  out: "Out of stock. Remove it to continue.",
  reduced: "Fewer left than you chose: quantity reduced.",
  price: "The price has changed since you added it.",
};
