"use client";
import { Suspense, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, ArrowLeftRight, Boxes, Coins, History, PackageX, Scale, Truck } from "lucide-react";
import { buttonVariants } from "@/components/ui/Button";
import { ExportButton } from "@/components/ui/ExportButton";
import { Input, Select } from "@/components/ui/Form";
import { PageLoader } from "@/components/ui/PageLoader";
import { Pagination } from "@/components/ui/Pagination";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useWarehousePlaces } from "@/components/inventory/WarehousePlace";
import { useAppConfig } from "@/lib/appConfig";
import { fmtMoney } from "@/lib/config";
import { useCanSeeCost } from "@/lib/costVisibility";
import { fmtDate } from "@/lib/date";
import { periodRange, type PeriodValue } from "@/lib/period";
import { useValuationReport } from "@/lib/api/hooks";
import { useAbc, useAgeing, useStockAlerts, useValueByCategory, useValueByWarehouse } from "@/lib/api/inventoryManagement";

const TABS = [
  { key: "valuation", label: "Valuation by product", cost: true },
  { key: "category", label: "By category", cost: true },
  { key: "warehouse", label: "By warehouse", cost: true },
  { key: "alerts", label: "Low and out of stock", cost: false },
  { key: "abc", label: "ABC analysis", cost: false },
  { key: "ageing", label: "Stock ageing", cost: false },
] as const;
type Tab = (typeof TABS)[number]["key"];
const th = "px-4 py-2.5 font-medium";
const thr = "px-4 py-2.5 text-right font-medium";
const td = "px-4 py-3";
const tdr = "px-4 py-3 text-right tabular-nums";

/** Inventory Reports: valuation (product, category, warehouse), stock alerts, ABC and ageing. ?tab=alerts&status=low opens alerts. */
function InventoryReports() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const seeCost = useCanSeeCost();
  const tabs = TABS.filter((t) => seeCost || !t.cost);
  const asked = params.get("tab") as Tab | null;
  const tab: Tab = tabs.some((t) => t.key === asked) ? asked! : tabs[0].key;
  const go = (key: Tab) => router.replace(`${pathname}?tab=${key}`, { scroll: false });
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div><h1 className="pesaa-page-title">Inventory reports</h1><p className="text-sm text-muted">What your stock is worth, what needs reordering, what sells and what sits. Figures come from the stock ledger and posted sales.</p></div>
        <div className="flex flex-wrap gap-2">
          <Link href="/inventory/movements" className={buttonVariants({ variant: "outline", size: "sm" })}><History size={14} aria-hidden /> Movement history</Link>
          <Link href="/inventory/adjustments" className={buttonVariants({ variant: "outline", size: "sm" })}><Scale size={14} aria-hidden /> Adjustments</Link>
          <Link href="/inventory/transfers" className={buttonVariants({ variant: "outline", size: "sm" })}><Truck size={14} aria-hidden /> Transfers</Link>
        </div>
      </header>
      <div role="tablist" aria-label="Report" className="flex flex-wrap gap-1">{tabs.map((t) => <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => go(t.key)} className={`h-8 rounded-md px-3 text-xs font-medium ${tab === t.key ? "bg-accent text-white" : "bg-surface text-muted hover:text-foreground"}`}>{t.label}</button>)}</div>
      {tab === "valuation" && <ByProduct />}
      {tab === "category" && <ByCategory />}
      {tab === "warehouse" && <ByWarehouse />}
      {tab === "alerts" && <Alerts initial={params.get("status") === "low" || params.get("status") === "out" ? (params.get("status") as "low" | "out") : ""} />}
      {tab === "abc" && <Abc />}
      {tab === "ageing" && <Ageing />}
    </div>
  );
}

function useMoney() {
  const { currencySymbol } = useAppConfig();
  return (n: number | null | undefined) => (n == null ? "—" : fmtMoney(n, currencySymbol));
}

function ByProduct() {
  const money = useMoney();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("all");
  const [search, setSearch] = useState("");
  const q = useValuationReport(page, status, undefined, search.trim() || undefined, 25);
  const s = q.data?.summary;
  const rows = q.data?.lines ?? [];
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Stock value at cost" value={money(s?.cost_value)} icon={Coins} loading={q.isLoading} hint={q.data ? `${q.data.costing_method} costing` : undefined} />
        <StatCard label="Retail value" value={money(s?.retail_value)} icon={Coins} loading={q.isLoading} />
        <StatCard label="Units on hand" value={(s?.total_units ?? 0).toLocaleString()} icon={Boxes} loading={q.isLoading} hint={`${s?.product_count ?? 0} products`} />
        <StatCard label="Low or out of stock" value={(s?.low_stock_count ?? 0) + (s?.out_of_stock_count ?? 0)} icon={AlertTriangle} tone={(s?.out_of_stock_count ?? 0) > 0 ? "danger" : "default"} loading={q.isLoading} href="/inventory/reports?tab=alerts" />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Input aria-label="Search products" className="w-56" placeholder="Name or SKU" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        <Select aria-label="Stock status" className="w-auto" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="all">All stock</option><option value="low">Low stock</option><option value="out">Out of stock</option></Select>
        <ExportButton build={async () => ({ filename: "inventory-valuation", headers: ["Product", "SKU", "Category", "Unit", "On hand", "Cost", "Price", "Cost value", "Retail value", "Margin"], rows: rows.map((l) => [l.name, l.sku ?? "", l.category ?? "", l.unit ?? "", l.stock, l.cost, l.price, l.cost_value, l.retail_value, l.margin]) })} />
      </div>
      {q.isLoading || q.error || rows.length === 0 ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={rows.length === 0} filtered={!!search || status !== "all"} onClearFilters={() => { setSearch(""); setStatus("all"); }} title="No stock to value" />
        : (
          <div className="rounded-xl border border-border bg-card">
            <TableScroll mobileLayout="cards" label="Valuation by product">
              <table className="w-full min-w-[860px] text-left text-sm">
                <thead className="text-xs text-muted"><tr><th className={th}>Product</th><th className={th}>Category</th><th className={thr}>On hand</th><th className={thr}>Unit cost</th><th className={thr}>Cost value</th><th className={thr}>Retail value</th><th className={thr}>Margin</th></tr></thead>
                <tbody className="divide-y divide-border">{rows.map((l) => (
                  <tr key={l.id}><td className={`${td} font-medium`}>{l.name}{l.sku && <span className="block font-mono text-xs font-normal text-muted">{l.sku}</span>}</td><td className={td}>{l.category ?? "—"}</td>
                    <td className={`${tdr} ${l.status === "out" ? "text-red-600" : l.status === "low" ? "text-amber-700" : ""}`}>{l.stock.toLocaleString()} {l.unit ?? ""}</td><td className={tdr}>{money(l.cost)}</td><td className={`${tdr} font-semibold`}>{money(l.cost_value)}</td><td className={tdr}>{money(l.retail_value)}</td><td className={tdr}>{money(l.margin)}{l.margin_pct != null && <span className="block text-xs text-muted">{l.margin_pct.toFixed(1)}%</span>}</td></tr>))}</tbody>
              </table>
            </TableScroll>
            <Pagination page={page} pageSize={25} total={q.data?.total ?? 0} onPageChange={setPage} />
          </div>
        )}
    </div>
  );
}

function ByCategory() {
  const money = useMoney();
  const q = useValueByCategory();
  const rows = q.data ?? [];
  const total = rows.reduce((s, r) => s + (r.cost_value ?? 0), 0);
  return (
    <div className="space-y-3">
      <div className="flex justify-end"><ExportButton build={async () => ({ filename: "stock-value-by-category", headers: ["Category", "Products", "Units", "Cost value", "Retail value"], rows: rows.map((r) => [r.category, r.products, r.units, r.cost_value ?? "", r.retail_value]) })} /></div>
      {q.isLoading || q.error || rows.length === 0 ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={rows.length === 0} title="No stock to value" />
        : (
          <div className="rounded-xl border border-border bg-card">
            <TableScroll mobileLayout="cards" label="Stock value by category">
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead className="text-xs text-muted"><tr><th className={th}>Category</th><th className={thr}>Products</th><th className={thr}>Units</th><th className={thr}>Cost value</th><th className={thr}>Share</th><th className={thr}>Retail value</th></tr></thead>
                <tbody className="divide-y divide-border">{rows.map((r) => (
                  <tr key={r.category_id ?? "none"}><td className={`${td} font-medium`}>{r.category}</td><td className={tdr}>{r.products}</td><td className={tdr}>{r.units.toLocaleString()}</td><td className={`${tdr} font-semibold`}>{money(r.cost_value)}</td><td className={tdr}>{total > 0 ? `${(((r.cost_value ?? 0) / total) * 100).toFixed(1)}%` : "—"}</td><td className={tdr}>{money(r.retail_value)}</td></tr>))}</tbody>
              </table>
            </TableScroll>
          </div>
        )}
    </div>
  );
}

function ByWarehouse() {
  const money = useMoney();
  const q = useValueByWarehouse();
  const rows = q.data ?? [];
  return (
    <div className="space-y-3">
      <div className="flex justify-end"><ExportButton build={async () => ({ filename: "stock-value-by-warehouse", headers: ["Warehouse", "Code", "Branch", "Products", "Units", "Cost value"], rows: rows.map((r) => [r.warehouse, r.code, r.branch ?? "Shared", r.products, r.units, r.cost_value ?? ""]) })} /></div>
      {q.isLoading || q.error || rows.length === 0 ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={rows.length === 0} title="No warehouses yet" hint="Stock by warehouse appears once warehouses are switched on." />
        : (
          <div className="rounded-xl border border-border bg-card">
            <TableScroll mobileLayout="cards" label="Stock value by warehouse">
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead className="text-xs text-muted"><tr><th className={th}>Warehouse</th><th className={th}>Branch</th><th className={thr}>Products</th><th className={thr}>Units</th><th className={thr}>Cost value</th><th className="px-4 py-2.5" /></tr></thead>
                <tbody className="divide-y divide-border">{rows.map((r) => (
                  <tr key={r.warehouse_id}><td className={`${td} font-medium`}>{r.warehouse}<span className="block font-mono text-xs font-normal text-muted">{r.code}</span></td><td className={td}>{r.branch ?? "Shared"}</td><td className={tdr}>{r.products}</td><td className={tdr}>{r.units.toLocaleString()}</td><td className={`${tdr} font-semibold`}>{money(r.cost_value)}</td>
                    <td className={`${td} text-right`}><Link href={`/inventory/stock-by-warehouse?warehouse=${r.warehouse_id}`} className="text-xs font-medium text-accent hover:underline">View stock</Link></td></tr>))}</tbody>
              </table>
            </TableScroll>
          </div>
        )}
    </div>
  );
}

function Alerts({ initial }: { initial: "low" | "out" | "" }) {
  const places = useWarehousePlaces();
  const [status, setStatus] = useState<"low" | "out" | "">(initial);
  const [warehouse, setWarehouse] = useState("");
  const q = useStockAlerts(status || undefined, warehouse || undefined);
  const rows = q.data?.rows ?? [];
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <StatCard label="Out of stock" value={q.data?.out ?? 0} icon={PackageX} tone={(q.data?.out ?? 0) > 0 ? "danger" : "default"} loading={q.isLoading} />
        <StatCard label="Low stock" value={q.data?.low ?? 0} icon={AlertTriangle} tone={(q.data?.low ?? 0) > 0 ? "warning" : "default"} loading={q.isLoading} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Alert" className="w-auto" value={status} onChange={(e) => setStatus(e.target.value as "low" | "out" | "")}><option value="">Low and out of stock</option><option value="out">Out of stock</option><option value="low">Low stock</option></Select>
        {places.options.length > 0 && <Select aria-label="Warehouse" className="w-auto" value={warehouse} onChange={(e) => setWarehouse(e.target.value)}><option value="">Whole business</option>{places.options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</Select>}
        <ExportButton build={async () => ({ filename: "stock-alerts", headers: ["Product", "SKU", "Category", "Warehouse", "On hand", "Reorder level", "Status", "Suggested order"], rows: rows.map((r) => [r.name, r.sku ?? "", r.category ?? "", r.warehouse ?? "", r.stock, r.reorder_level, r.status === "out" ? "Out of stock" : "Low", r.suggested_display]) })} />
      </div>
      {q.isLoading || q.error || rows.length === 0 ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={rows.length === 0} filtered={!!status || !!warehouse} onClearFilters={() => { setStatus(""); setWarehouse(""); }} title="Nothing needs reordering" hint="Products appear here when they fall to their reorder level." />
        : (
          <div className="rounded-xl border border-border bg-card">
            <TableScroll mobileLayout="cards" label="Stock alerts">
              <table className="w-full min-w-[820px] text-left text-sm">
                <thead className="text-xs text-muted"><tr><th className={th}>Product</th><th className={th}>Warehouse</th><th className={thr}>On hand</th><th className={thr}>Reorder level</th><th className={th}>Status</th><th className={thr} title="Enough to reach twice the reorder level, in whole buying packages">Suggested order</th><th className="px-4 py-2.5" /></tr></thead>
                <tbody className="divide-y divide-border">{rows.map((r) => (
                  <tr key={`${r.product_id}:${r.variant_id ?? ""}:${r.warehouse_id ?? ""}`}><td className={`${td} font-medium`}>{r.name}{r.sku && <span className="block font-mono text-xs font-normal text-muted">{r.sku}</span>}</td><td className={`${td} text-xs`}>{r.warehouse ? places.label(r.warehouse_id, r.warehouse) : "Whole business"}</td>
                    <td className={tdr}>{r.stock.toLocaleString()} {r.unit ?? ""}{r.stock_display && r.stock > 0 && <span className="block text-xs text-muted">{r.stock_display}</span>}</td><td className={tdr}>{r.reorder_level.toLocaleString()}</td>
                    <td className={td}><span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${r.status === "out" ? "bg-red-100 text-red-700" : "bg-amber-100 text-amber-700"}`}>{r.status === "out" ? "Out of stock" : "Low"}</span></td>
                    <td className={`${tdr} font-semibold`}>{r.suggested_display}</td>
                    <td className={`${td} text-right`}><Link href={`/procurement/orders/new?product=${r.product_id}`} className="text-xs font-medium text-accent hover:underline">Reorder</Link></td></tr>))}</tbody>
              </table>
            </TableScroll>
          </div>
        )}
    </div>
  );
}

function Abc() {
  const money = useMoney();
  const seeCost = useCanSeeCost();
  const [period, setPeriod] = useState<PeriodValue>({ key: "last_quarter" });
  const { from, to } = periodRange(period);
  const today = new Date().toISOString().slice(0, 10);
  const q = useAbc(from ?? "2000-01-01", to ?? today);
  const rows = q.data?.rows ?? [];
  const totals = q.data?.totals;
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">Products ranked by sales revenue: A makes the first 80% of revenue, B the next 15%, C the rest. Keep A items in stock first.</p>
      <div className="grid gap-3 sm:grid-cols-3">
        {(["A", "B", "C"] as const).map((k) => <StatCard key={k} label={`Class ${k}`} value={totals?.[k]?.products ?? 0} icon={Coins} loading={q.isLoading} hint={`${money(totals?.[k]?.revenue ?? 0)} revenue`} />)}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <PeriodFilter value={period} onChange={setPeriod} label="Sales period" />
        <ExportButton build={async () => ({ filename: "abc-analysis", headers: ["Class", "Product", "SKU", "Category", "Quantity sold", "Revenue", "Share %", "Cumulative %", "In stock", ...(seeCost ? ["Stock value"] : [])], rows: rows.map((r) => [r.class, r.name, r.sku ?? "", r.category ?? "", r.quantity_sold, r.revenue, r.share, r.cumulative, r.stock, ...(seeCost ? [r.cost_value ?? ""] : [])]) })} />
      </div>
      {q.isLoading || q.error || rows.length === 0 ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={rows.length === 0} title="No sales in this period" hint="Choose a longer period." />
        : (
          <div className="rounded-xl border border-border bg-card">
            <TableScroll mobileLayout="cards" label="ABC analysis">
              <table className="w-full min-w-[820px] text-left text-sm">
                <thead className="text-xs text-muted"><tr><th className={th}>Class</th><th className={th}>Product</th><th className={thr}>Sold</th><th className={thr}>Revenue</th><th className={thr}>Share</th><th className={thr}>Cumulative</th><th className={thr}>In stock</th>{seeCost && <th className={thr}>Stock value</th>}</tr></thead>
                <tbody className="divide-y divide-border">{rows.map((r) => (
                  <tr key={r.product_id}><td className={td}><span className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${r.class === "A" ? "bg-emerald-100 text-emerald-700" : r.class === "B" ? "bg-amber-100 text-amber-700" : "bg-surface text-muted ring-1 ring-border"}`}>{r.class}</span></td>
                    <td className={`${td} font-medium`}>{r.name}{r.category && <span className="block text-xs font-normal text-muted">{r.category}</span>}</td><td className={tdr}>{r.quantity_sold.toLocaleString()}</td><td className={`${tdr} font-semibold`}>{money(r.revenue)}</td><td className={tdr}>{r.share.toFixed(1)}%</td><td className={tdr}>{r.cumulative.toFixed(1)}%</td><td className={tdr}>{r.stock.toLocaleString()}</td>{seeCost && <td className={tdr}>{money(r.cost_value)}</td>}</tr>))}</tbody>
              </table>
            </TableScroll>
          </div>
        )}
    </div>
  );
}

function Ageing() {
  const money = useMoney();
  const seeCost = useCanSeeCost();
  const q = useAgeing();
  const [bucket, setBucket] = useState("");
  const [page, setPage] = useState(1);
  const all = q.data?.rows ?? [];
  const rows = bucket ? all.filter((r) => r.bucket === bucket) : all;
  const shown = rows.slice((page - 1) * 25, page * 25);
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">How long stock has sat since it last sold. Old stock ties up cash: discount it, move it or stop buying it.</p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {(q.data?.buckets ?? []).map((b) => <StatCard key={b.bucket} label={b.bucket} value={b.products} icon={ArrowLeftRight} loading={q.isLoading} hint={seeCost ? `${money(b.cost_value)} at cost` : undefined} />)}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Age" className="w-auto" value={bucket} onChange={(e) => { setBucket(e.target.value); setPage(1); }}><option value="">All ages</option>{(q.data?.buckets ?? []).map((b) => <option key={b.bucket} value={b.bucket}>{b.bucket}</option>)}</Select>
        <ExportButton build={async () => ({ filename: "stock-ageing", headers: ["Product", "SKU", "Category", "In stock", ...(seeCost ? ["Stock value"] : []), "Last received", "Last sold", "Days since sold", "Age"], rows: rows.map((r) => [r.name, r.sku ?? "", r.category ?? "", r.stock, ...(seeCost ? [r.cost_value ?? ""] : []), r.last_in ? fmtDate(r.last_in) : "", r.last_out ? fmtDate(r.last_out) : "", r.days_since_out ?? "", r.bucket]) })} />
      </div>
      {q.isLoading || q.error || rows.length === 0 ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={rows.length === 0} filtered={!!bucket} onClearFilters={() => setBucket("")} title="No stock on hand" />
        : (
          <div className="rounded-xl border border-border bg-card">
            <TableScroll mobileLayout="cards" label="Stock ageing">
              <table className="w-full min-w-[820px] text-left text-sm">
                <thead className="text-xs text-muted"><tr><th className={th}>Product</th><th className={thr}>In stock</th>{seeCost && <th className={thr}>Stock value</th>}<th className={th}>Last received</th><th className={th}>Last sold</th><th className={thr}>Days since sold</th><th className={th}>Age</th></tr></thead>
                <tbody className="divide-y divide-border">{shown.map((r) => (
                  <tr key={r.product_id}><td className={`${td} font-medium`}>{r.name}{r.category && <span className="block text-xs font-normal text-muted">{r.category}</span>}</td><td className={tdr}>{r.stock.toLocaleString()}<span className="block text-xs text-muted">{r.stock_display}</span></td>{seeCost && <td className={tdr}>{money(r.cost_value)}</td>}
                    <td className={`${td} text-xs`}>{r.last_in ? fmtDate(r.last_in) : "—"}</td><td className={`${td} text-xs`}>{r.last_out ? fmtDate(r.last_out) : "Never"}</td><td className={tdr}>{r.days_since_out ?? "—"}</td><td className={td}>{r.bucket}</td></tr>))}</tbody>
              </table>
            </TableScroll>
            <Pagination page={page} pageSize={25} total={rows.length} onPageChange={setPage} />
          </div>
        )}
    </div>
  );
}

export default function InventoryReportsPage() {
  return <Suspense fallback={<PageLoader variant="page" />}><InventoryReports /></Suspense>;
}
