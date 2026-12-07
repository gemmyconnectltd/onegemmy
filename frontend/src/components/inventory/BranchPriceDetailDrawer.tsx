"use client";

import Link from "next/link";
import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { buttonVariants } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { BranchPriceHistory } from "./BranchPriceHistory";
import { ProductAvatar } from "./ProductAvatar";
import { ProductBranchPrices } from "./ProductBranchPrices";
import { VariantBranchMatrix } from "./VariantBranchMatrix";
import type { ApiBranchPriceRow } from "@/lib/api";
import { useCanSeeCost } from "@/lib/costVisibility";
import { cn } from "@/lib/utils";

const TABS = ["Overview", "Details", "Variants", "Branch pricing", "Price history"] as const;
type Tab = (typeof TABS)[number];

/** One product from the price list, without leaving it: what it is, its variants, its price and availability per branch
 *  (changed right here) and every price change made to it. */
export function BranchPriceDetailDrawer({ row, onClose, fmt }: { row: ApiBranchPriceRow | null; onClose: () => void; fmt: (n: number) => string }) {
  const [tab, setTab] = useState<Tab>("Overview");
  const seeCost = useCanSeeCost();
  if (!row) return null;
  const tabs = TABS.filter((t) => t !== "Variants" || row.has_variants);
  const cells = row.has_variants ? row.variants.flatMap((v) => v.branches) : row.branches;
  const custom = cells.filter((c) => c.is_available && c.price != null).length;
  const off = cells.filter((c) => !c.is_available).length + (row.has_variants ? row.branches.filter((b) => !b.is_available).length : 0);
  const dl = (items: [string, React.ReactNode][]) => (
    <dl className="divide-y divide-border rounded-xl border border-border">
      {items.map(([k, v]) => <div key={k} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm"><dt className="text-muted">{k}</dt><dd className="min-w-0 truncate text-right text-foreground">{v}</dd></div>)}
    </dl>
  );

  return (
    <Drawer open={!!row} onClose={onClose} size="wide" title={row.name} description={row.sku ? `SKU ${row.sku}` : "No SKU"}>
      <div role="tablist" aria-label="Product" className="no-scrollbar flex gap-1 overflow-x-auto border-b border-border px-4">
        {tabs.map((t) => <button key={t} type="button" role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
          className={cn("-mb-px min-h-11 shrink-0 border-b-2 px-3 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-accent",
            tab === t ? "border-(--primary) text-accent" : "border-transparent text-muted hover:text-foreground")}>{t}</button>)}
      </div>
      <div role="tabpanel" aria-label={tab} className="space-y-4 p-4 sm:p-5">
        {tab === "Overview" && <>
          <div className="flex items-center gap-3"><ProductAvatar name={row.name} imageUrl={row.image_url} size={56} />
            <div className="min-w-0"><p className="truncate font-semibold text-foreground">{row.name}</p><p className="text-sm text-muted">{row.category ?? "No category"}</p></div></div>
          {dl([
            ["Default price", row.has_variants ? "Set per variant" : <span key="p" className="font-semibold tabular-nums">{fmt(row.default_price)}</span>],
            ...(row.has_variants ? [["Active variants", `${row.variants.filter((v) => v.is_active).length} of ${row.variants.length}`] as [string, string]] : []),
            ["Custom branch prices", custom.toLocaleString()],
            ["Not sold somewhere", off ? <span key="o" className="font-semibold text-(--warning)">{off}</span> : "0"],
          ])}
          <button type="button" onClick={() => setTab("Branch pricing")} className={cn(buttonVariants({ variant: "default" }), "w-full")}>Change prices and availability</button>
        </>}
        {tab === "Details" && <>
          {dl([
            ["Name", row.name], ["SKU", row.sku ?? "—"], ["Category", row.category ?? "—"],
            ["Type", row.has_variants ? `With variants (${row.variants.length})` : "Simple product"],
            ["Default price", row.has_variants ? "Set per variant" : fmt(row.default_price)],
            ...(seeCost && !row.has_variants ? [["Cost price", fmt(row.cost)] as [string, string]] : []),
          ])}
          <Link href={`/inventory/products/${row.id}`} className={cn(buttonVariants({ variant: "secondary" }), "w-full")}>Open the product <ArrowRight size={15} aria-hidden /></Link>
        </>}
        {tab === "Variants" && <ul className="divide-y divide-border rounded-xl border border-border">
          {row.variants.map((v) => (
            <li key={v.id} className={cn("flex items-start justify-between gap-3 px-4 py-3", !v.is_active && "opacity-60")}>
              <div className="min-w-0">
                <p className="font-semibold text-foreground">{v.label}{!v.is_active && <span className="ml-2 pesaa-badge pesaa-badge-neutral">Inactive</span>}</p>
                <p className="mt-0.5 flex flex-wrap gap-1">{Object.entries(v.attributes).filter(([, x]) => x).map(([k, x]) => <span key={k} className="pesaa-badge pesaa-badge-neutral">{k}: {x}</span>)}</p>
                <p className="mt-1 font-mono text-xs text-muted">{v.sku ?? "No SKU"}{v.barcode ? ` · ${v.barcode}` : ""}</p>
              </div>
              <div className="shrink-0 text-right"><p className="font-semibold tabular-nums">{fmt(v.price)}</p>
                <p className="text-xs text-muted">{v.branches.filter((c) => c.price != null && c.is_available).length} custom · {v.branches.filter((c) => !c.is_available).length} off</p></div>
            </li>))}
        </ul>}
        {tab === "Branch pricing" && (row.has_variants ? <VariantBranchMatrix productId={row.id} fmt={fmt} /> : <ProductBranchPrices productId={row.id} fmt={fmt} />)}
        {tab === "Price history" && <BranchPriceHistory productId={row.id} fmt={fmt} />}
      </div>
    </Drawer>
  );
}
