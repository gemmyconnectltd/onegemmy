"use client";
import { WarehousePlace, useWarehousePlaces } from "@/components/inventory/WarehousePlace";
import { Suspense, useState } from "react";
import Link from "next/link";
import { ArrowLeftRight } from "lucide-react";
import { buttonVariants } from "@/components/ui/Button";
import { useCan } from "@/lib/can";
import { useSearchParams } from "next/navigation";
import { PageLoader } from "@/components/ui/PageLoader";
import { MOVEMENT_LABEL } from "@/lib/api";
import { useStockMovements } from "@/lib/api/hooks";
import { fmtDateTime } from "@/lib/date";
import { ExportButton } from "@/components/ui/ExportButton";
import { Select } from "@/components/ui/Form";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { warehousesApi } from "@/lib/api";
import { fetchEvery } from "@/lib/exportTable";

/** Filters can come in the link (?type=&from=&to=), e.g. from the Inventory Overview's movement tiles. */
function StockMovements() {
  const places = useWarehousePlaces();
  const can = useCan();
  const params = useSearchParams();
  const date = (k: string) => (/^\d{4}-\d{2}-\d{2}$/.test(params.get(k) ?? "") ? params.get(k)! : "");
  const [warehouse, setWarehouse] = useState("");
  const [type, setType] = useState(() => (params.get("type") && MOVEMENT_LABEL[params.get("type")!] ? params.get("type")! : ""));
  // The same date picker as the Inventory Overview; a link's ?from=&to= opens as a custom range.
  const [period, setPeriod] = useState<PeriodValue>(() => (date("from") || date("to") ? { key: "custom", from: date("from") || undefined, to: date("to") || undefined } : ALL_TIME));
  const { from, to } = periodRange(period);
  const [page, setPage] = useState(1);
  const f = { warehouse_id: warehouse || undefined, movement_type: type || undefined, from_date: from, to_date: to };
  const q = useStockMovements(page, f);
  const rows = q.data?.items ?? [];
  const filtered = !!(warehouse || type || period.key !== "all");
  const clear = () => { setWarehouse(""); setType(""); setPeriod(ALL_TIME); setPage(1); };
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div><h1 className="pesaa-page-title">Stock movements</h1><p className="text-sm text-muted">Every unit that came in or went out: the quantity before and after, who did it, when and why. History is never edited: a mistake is fixed by a new movement.</p></div>
        <div className="flex flex-wrap items-center gap-2">
        {can("stock", "create") && <Link href="/inventory/transfers?create=1" className={buttonVariants({ variant: "default" })}><ArrowLeftRight size={15} aria-hidden /> Move stock between branches</Link>}
        <ExportButton build={async () => {
          const all = await fetchEvery((p, s) => warehousesApi.movements(p, f, s), 200);
          return { filename: "stock-movements", headers: ["Date and time", "Product", "SKU", "Branch · warehouse", "Type", "Before", "Change", "Unit", "Change in packages", "After", "Reference", "By", "Note"], rows: all.map((m) => [fmtDateTime(m.created_at), m.product ?? "", m.sku ?? "", places.label(m.warehouse_id, m.warehouse), MOVEMENT_LABEL[m.movement_type] ?? m.movement_type, m.balance_before ?? "", m.quantity, m.unit ?? "", m.quantity_display ?? "", m.balance_after ?? "", m.reference_number ?? "", m.user ?? "", m.note ?? ""]) };
        }} />
        </div>
      </header>
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Warehouse" className="w-auto" value={warehouse} onChange={(e) => { setWarehouse(e.target.value); setPage(1); }}><option value="">All branches and warehouses</option>{places.options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</Select>
        <Select aria-label="Movement type" className="w-auto" value={type} onChange={(e) => { setType(e.target.value); setPage(1); }}><option value="">All movements</option>{Object.entries(MOVEMENT_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
        <PeriodFilter value={period} onChange={(v) => { setPeriod(v); setPage(1); }} label="Dates" />
      </div>
      {q.isLoading || q.error || rows.length === 0 ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={rows.length === 0} filtered={filtered} onClearFilters={clear} title="No movements yet" hint="Movements are recorded once warehouses are switched on." />
        : (
          <div className="rounded-xl border border-border bg-card">
            <TableScroll mobileLayout="cards" label="Stock movements">
              <table className="w-full min-w-[980px] text-left text-sm">
                <thead className="text-xs text-muted"><tr><th className="px-4 py-2.5 font-medium">Date and time</th><th className="px-4 py-2.5 font-medium">Product</th><th className="px-4 py-2.5 font-medium">Warehouse</th><th className="px-4 py-2.5 font-medium">Type</th><th className="px-4 py-2.5 text-right font-medium" title="What the warehouse held just before">Before</th><th className="px-4 py-2.5 text-right font-medium">Change</th><th className="px-4 py-2.5 text-right font-medium" title="What the warehouse held just after">After</th><th className="px-4 py-2.5 font-medium">Reference</th><th className="px-4 py-2.5 font-medium">By</th></tr></thead>
                <tbody className="divide-y divide-border">{rows.map((m) => (
                  <tr key={m.id} className="align-top">
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-muted">{fmtDateTime(m.created_at)}</td>
                    <td className="px-4 py-3 font-medium">{m.product ?? "—"}{m.sku && <span className="block font-mono text-xs font-normal text-muted">{m.sku}</span>}{m.note && <span className="block text-xs font-normal text-muted">{m.note}</span>}</td>
                    <td className="px-4 py-3"><WarehousePlace place={places.place(m.warehouse_id, m.warehouse)} /></td>
                    <td className="px-4 py-3">{MOVEMENT_LABEL[m.movement_type] ?? m.movement_type}</td>
                    <td className="px-4 py-3 text-right tabular-nums text-muted">{m.balance_before != null ? m.balance_before.toLocaleString() : "—"}</td>
                    <td className={`px-4 py-3 text-right font-semibold tabular-nums ${m.direction === "in" ? "text-emerald-700" : "text-red-600"}`}>{m.quantity > 0 ? "+" : ""}{m.quantity.toLocaleString()}{m.unit ? ` ${m.unit}` : ""}{m.quantity_display && <span className="block text-xs font-normal text-muted">{m.quantity_display}</span>}</td>
                    <td className={`px-4 py-3 text-right font-semibold tabular-nums ${m.balance_after != null && m.balance_after < 0 ? "text-red-600" : "text-foreground"}`}>{m.balance_after != null ? m.balance_after.toLocaleString() : "—"}</td>
                    <td className="px-4 py-3">{m.reference_number ?? <span className="text-muted">—</span>}</td>
                    <td className="px-4 py-3">{m.user ?? <span className="text-muted" title="Recorded by the system, or the person's account was removed">System</span>}</td>
                  </tr>))}</tbody>
              </table>
            </TableScroll>
            <Pagination page={page} pageSize={25} total={q.data?.total ?? 0} onPageChange={setPage} />
          </div>
        )}
    </div>
  );
}

export default function StockMovementsPage() {
  return <Suspense fallback={<PageLoader variant="page" />}><StockMovements /></Suspense>;
}
