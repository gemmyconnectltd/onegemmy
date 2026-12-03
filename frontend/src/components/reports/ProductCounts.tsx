"use client";
import { AlertTriangle, Boxes, PackageCheck, PackageX } from "lucide-react";
import { StatCard } from "@/components/ui/StatCard";

/** How many products: all, in stock, low and out, each its own large figure (the shared stat style). Used by every stock report so
 *  the four counts read the same everywhere. `branchQ` keeps the products list on the same branch ("&branch=…"). */
export function ProductCounts({ products, inStock, low, out, branchQ = "", note }: {
  products: number; inStock: number; low: number; out: number; branchQ?: string; note?: string;
}) {
  return (
    <section aria-label="Products" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <StatCard label="All products" value={products.toLocaleString()} icon={Boxes} href="/inventory/products" hint={note ?? "Active in the catalogue"} />
      <StatCard label="In stock" value={inStock.toLocaleString()} icon={PackageCheck} href={`/inventory/products?stock=in${branchQ}`} hint="Above zero" />
      <StatCard label="Low stock" value={low.toLocaleString()} icon={AlertTriangle} tone={low ? "warning" : "default"} href={`/inventory/products?stock=low${branchQ}`} hint="At or below the reorder level" />
      <StatCard label="Out of stock" value={out.toLocaleString()} icon={PackageX} tone={out ? "danger" : "default"} href={`/inventory/products?stock=out${branchQ}`} hint="None left" />
    </section>
  );
}
