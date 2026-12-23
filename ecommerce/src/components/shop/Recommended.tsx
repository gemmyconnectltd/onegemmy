"use client";

import { useEffect, useState } from "react";
import { clientFetch, type ProductCard } from "@/lib/api";
import { ProductSection } from "./ProductGrid";
import { useShop } from "./ShopContext";

/** "You may also like": other products from the categories of what is in the cart. Nothing is shown when there is nothing to suggest. */
export function Recommended() {
  const { shop, lines } = useShop();
  const [items, setItems] = useState<ProductCard[]>([]);
  const ids = [...new Set(lines.map((l) => l.product_id))].sort().join(",");
  useEffect(() => {
    if (!ids) return;
    const q = new URLSearchParams(ids.split(",").map((id) => ["ids", id]));
    let stale = false;
    clientFetch<ProductCard[]>(`${encodeURIComponent(shop.slug)}/recommended?${q}`)
      .then((r) => { if (!stale) setItems(r.filter((p) => !ids.includes(p.id)).slice(0, 4)); })
      .catch(() => { if (!stale) setItems([]); });
    return () => { stale = true; };
  }, [ids, shop.slug]);
  return <ProductSection title="You may also like" products={ids ? items : []} />;
}
