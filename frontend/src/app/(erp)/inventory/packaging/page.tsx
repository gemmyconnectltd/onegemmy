"use client";
import { Suspense, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Boxes, Package, Ruler } from "lucide-react";
import { buttonVariants } from "@/components/ui/Button";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Input } from "@/components/ui/Form";
import { PageLoader } from "@/components/ui/PageLoader";
import { Pagination } from "@/components/ui/Pagination";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { BranchPriceGrid } from "@/components/inventory/BranchPriceGrid";
import { PackagingEditor } from "@/components/inventory/PackagingEditor";
import { useAppConfig } from "@/lib/appConfig";
import { fmtMoney } from "@/lib/config";
import { usePackagingList } from "@/lib/api/inventoryManagement";
import { useUnits } from "@/lib/api/hooks";

/** Packaging & Units: each product's base unit and the packages it is bought and sold in. ?product= opens that product. */
function Packaging() {
  const params = useSearchParams();
  const { currencySymbol } = useAppConfig();
  const [search, setSearch] = useState("");
  const [onlyPackaged, setOnlyPackaged] = useState(false);
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<{ id: string; name: string } | null>(() => (params.get("product") ? { id: params.get("product")!, name: "" } : null));
  const [manageTab, setManageTab] = useState<"packages" | "prices">("packages");
  const q = usePackagingList(page, search.trim(), onlyPackaged);
  const all = usePackagingList(1, "", true);
  const units = useUnits();
  const rows = q.data?.items ?? [];
  const filtered = !!search.trim() || onlyPackaged;
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div><h1 className="pesaa-page-title">Packaging &amp; Units</h1><p className="text-sm text-muted">Stock is always kept in each product&apos;s base unit. Packages convert: buying 3 Cartons of 6 adds 18 Pieces; selling 1 Carton takes 6.</p></div>
        <Link href="/inventory/products/settings?tab=units" className={buttonVariants({ variant: "outline" })}><Ruler size={15} aria-hidden /> Units of measure</Link>
      </header>
      <div className="grid gap-3 sm:grid-cols-3">
        <StatCard label="Products with packages" value={all.data?.total ?? 0} icon={Boxes} loading={all.isLoading} />
        <StatCard label="Products listed" value={q.data?.total ?? 0} icon={Package} loading={q.isLoading} hint={filtered ? "Matching the filters" : "All active products"} />
        <StatCard label="Units of measure" value={units.data?.items?.length ?? 0} icon={Ruler} loading={units.isLoading} href="/inventory/products/settings?tab=units" />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Input aria-label="Search products" className="w-64" placeholder="Search by name or SKU" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-(--primary)" checked={onlyPackaged} onChange={(e) => { setOnlyPackaged(e.target.checked); setPage(1); }} /> Only products with packages</label>
      </div>
      {q.isLoading || q.error || rows.length === 0 ? (
        <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={rows.length === 0} filtered={filtered} onClearFilters={() => { setSearch(""); setOnlyPackaged(false); }} title="No products yet" hint="Add products first, then the packages they come in." />
      ) : (
        <div className="rounded-xl border border-border bg-card">
          <TableScroll mobileLayout="cards" label="Products and packages">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead className="text-xs text-muted"><tr><th className="px-4 py-2.5 font-medium">Product</th><th className="px-4 py-2.5 font-medium">Base unit</th><th className="px-4 py-2.5 font-medium">Packages</th><th className="px-4 py-2.5 text-right font-medium">Unit price</th><th className="px-4 py-2.5 text-right font-medium">In stock</th><th className="px-4 py-2.5" /></tr></thead>
              <tbody className="divide-y divide-border">{rows.map((r) => (
                <tr key={r.product_id} className="align-top">
                  <td className="px-4 py-3 font-medium">{r.name}{r.sku && <span className="block font-mono text-xs font-normal text-muted">{r.sku}</span>}</td>
                  <td className="px-4 py-3">{r.base_unit ?? <span className="text-muted">Not set</span>}</td>
                  <td className="px-4 py-3">{r.packages.length === 0 ? <span className="text-muted">Loose only</span> : <div className="flex flex-wrap gap-1">{r.packages.map((p) => <span key={p.id} className="rounded-md bg-surface px-1.5 py-0.5 text-xs ring-1 ring-border">{p.name} = {p.units_per_package} {r.base_unit ?? ""}</span>)}</div>}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{fmtMoney(r.price, currencySymbol)}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{r.stock.toLocaleString()} {r.base_unit ?? ""}{r.packages.length > 0 && <span className="block text-xs text-muted">{r.stock_display}</span>}</td>
                  <td className="px-4 py-3 text-right"><Button size="sm" variant="outline" onClick={() => { setManageTab("packages"); setOpen({ id: r.product_id, name: r.name }); }}>Manage</Button></td>
                </tr>))}</tbody>
            </table>
          </TableScroll>
          <Pagination page={page} pageSize={25} total={q.data?.total ?? 0} onPageChange={setPage} />
        </div>
      )}
      <Drawer open={!!open} onClose={() => setOpen(null)} side="center" size="wide" title={open?.name ? `Packaging · ${open.name}` : "Packaging"} description="The base unit, the packages and their prices." trackChanges={false}>
        {open && <>
          <div role="tablist" aria-label="Packaging sections" className="mb-4 flex gap-1 border-b border-border">
            {([["packages", "Packages"], ["prices", "Branch prices"]] as const).map(([value, label]) => (
              <button key={value} role="tab" type="button" aria-selected={manageTab === value} onClick={() => setManageTab(value)}
                className={`-mb-px border-b-2 px-3 py-2 text-sm font-semibold ${manageTab === value ? "border-accent text-accent" : "border-transparent text-muted hover:text-foreground"}`}>{label}</button>
            ))}
          </div>
          {manageTab === "packages" ? <PackagingEditor productId={open.id} /> : <BranchPriceGrid productId={open.id} />}
        </>}
      </Drawer>
    </div>
  );
}

export default function PackagingPage() {
  return <Suspense fallback={<PageLoader variant="page" />}><Packaging /></Suspense>;
}
